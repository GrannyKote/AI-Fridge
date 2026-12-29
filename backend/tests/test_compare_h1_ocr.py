"""Test aggregate-only comparison with synthetic inputs; no H1 or OCR required."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image

from tools import compare_h1_ocr as compare


class CompareH1(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.jobs = [(self.root / "private.jpg", [("рис",)])]

    def test_same_scoring_as_existing_tool(self):
        for text in ("Рис 300 г 20,00\nРис 200 г 30,00", "Рис", "", "Рисовый 1 кг"):
            labels = [("рис",), ("рис",)]
            with patch.object(compare.h1.image, "_ocr", return_value=text):
                reference = compare.h1.measure(b"test", None, labels)
            result = compare.score(text, labels)
            for key in ("ocr_matches", "rows", "exact", "drafts", "no_draft", "any_hit",
                        "all_hit", "both", "labelled_name_in_row"):
                self.assertEqual(result[key], reference[key])

    def test_archive_needs_complete_matching_paddle_records(self):
        item = dict(name="private.png", lines=1, sample=["Рис"])
        report = {"engines": {"paddle": {"per_frame": [item], "lines": 1}}}
        (self.root / "report.json").write_text(json.dumps(report))
        (self.root / "paddle").mkdir()
        (self.root / "easy").mkdir()
        (self.root / "easy/private.lines.txt").write_text("0.99\tРис")
        with self.assertRaises(ValueError):
            compare.archive_records(self.root, self.jobs)
        file = self.root / "paddle/private.lines.txt"
        file.write_text("0.99\tДругой")
        with self.assertRaises(ValueError):
            compare.archive_records(self.root, self.jobs)
        file.write_text("0.99\tРис")
        self.assertEqual(compare.archive_records(self.root, self.jobs), {"private": "Рис"})
        with self.assertRaises(ValueError):
            compare.archive_records(self.root, self.jobs * 2)

    def test_mixed_or_incomplete_sources_fail(self):
        with self.assertRaises(ValueError):
            compare.evaluate(self.root, self.root, 1, self.root)
        with self.assertRaises(ValueError):
            compare.summarize({"evaluated": 2}, [Counter()], [Counter()], False)
        with patch.object(compare.h1, "labelled_files", return_value=({"unique": 1}, self.jobs)):
            with self.assertRaises(ValueError):
                compare.evaluate(self.root, self.root, 1)

    def test_model_digest_must_match_before_labels_are_read(self):
        for filename in compare.MODELS:
            (self.root / filename).write_bytes(b"invalid weights")
        with patch.object(compare.h1, "labelled_files") as load:
            with self.assertRaises(ValueError):
                compare.evaluate(self.root, None, 1, self.root)
            load.assert_not_called()

    def test_network_audit_blocks_outbound_calls(self):
        for event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            with self.assertRaises(PermissionError):
                compare._offline(event, ())
        self.assertIsNone(compare._offline("open", ()))

    def test_distinct_engines_identical_pixels_no_raw_outputs(self):
        frame = Image.new("L", (24, 30), 128)
        engine = Mock(return_value=SimpleNamespace(txts=["Рис 2 кг 99"],
                      boxes=[[(1, 1), (10, 1), (10, 6), (1, 6)]]))
        with patch.object(compare, "_frame", return_value=frame), \
                patch.object(compare.h1.image, "_ocr", return_value="Чай 1 кг 20") as tess, \
                patch.object(compare, "archive_records", side_effect=AssertionError):
            result = compare._local({"evaluated": 1}, self.jobs, engine)
        tess.assert_called_once_with(frame)
        self.assertEqual(engine.call_args.args[0].convert("L").tobytes(), frame.tobytes())
        self.assertEqual(result["tesseract"]["ocr_matches"], 0)
        self.assertEqual(result["paddle"]["ocr_matches"], 1)
        self.assertEqual(result["paired"]["ocr_matches_paddle"], 1)
        self.assertNotRegex(json.dumps(result, ensure_ascii=False), "private|Чай|Рис")

    def test_geometry_preserves_rows_without_label_hints(self):
        def box(x, y):
            return [(x, y), (x+10, y), (x+10, y+10), (x, y+10)]
        result = SimpleNamespace(txts=["90", "Чай", "Рис"], boxes=[box(30, 2), box(1, 20), box(1, 1)])
        self.assertEqual(compare._lines(result), "Рис 90\nЧай")
        self.assertEqual(compare._lines(SimpleNamespace(txts=None)), "")
