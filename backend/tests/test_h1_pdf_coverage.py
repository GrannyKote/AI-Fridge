import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools import check_h1_pdf as tool


class PdfCoverage(TestCase):
    def test_no_gold_in_draft_and_no_duplicate_credit(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / "test.pdf").write_bytes(b"%PDF-fixture")
        (directory / "products").mkdir()
        groups = [{"product": name} for name in ("Рис", "Рис", "Чай", "")]
        (directory / "products/test.json").write_text(json.dumps({"groups":groups}))
        result = dict(pages=1, native=1, ocr=0, text="Рис 1 кг 40,00\nЧай")
        with patch.object(tool, "_inspect", return_value=result):
            self.assertNotIn("labels", tool.check(directory))
            scores = tool.check(directory, labelled=True)
        self.assertEqual(scores["groups"], 4)
        self.assertEqual(scores["labels"], 3)
        self.assertEqual(scores["ocr_hits"], 2)
        self.assertEqual(scores["hits"], 1)
        self.assertEqual(scores["exact"], 1)
        self.assertEqual(scores["both"], 1)
        self.assertEqual(scores["all_hit"], 0)
        self.assertNotIn("Рис", str(scores))

    def test_unreadable_kept_in_denominator(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / "test.pdf").write_bytes(b"%PDF-fixture")
        (directory / "products").mkdir()
        (directory / "products/test.json").write_text(json.dumps({"groups":[{"product":"Чай"}]}))
        for native, text in ((0, ""), (1, "Чай")):
            with patch.object(tool, "_inspect", return_value=dict(pages=1, native=native, ocr=0, text=text)):
                scores = tool.check(directory, labelled=True)
                self.assertEqual(scores["labels"], 1)
                self.assertEqual(scores["hits"], 0)
                self.assertEqual(scores["ocr_hits"], native)
                self.assertEqual(scores["drafts"], 0)
