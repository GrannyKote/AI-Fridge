from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

from tools.check_h1_receipts import labelled_files, matches, measure, tokens


class H1Receipts(TestCase):
    def test_one_to_one_word_sequences_not_substrings(self):
        names = [tokens(s) for s in ("сыр", "сыр твёрдый", "сыр")]
        texts = [tokens(s) for s in ("СЫР, твердый", "сырник", "сыр 50%")]
        self.assertEqual(matches(names, texts), 2)
        self.assertEqual(matches([tokens("два яйца")], [tokens("два крупных яйца")]), 0)

    def test_use_labelled_copy_ignore_pdf_and_unlabelled_group(self):
        with TemporaryDirectory() as tmp:
            raw = Path(tmp)
            (raw / "products").mkdir()
            for name in ("first.jpg", "second.jpg", "paper.pdf"):
                (raw / name).write_bytes(b"same")
            data = {"groups": [{"product": "Рис", "lines": ["Рис", "круглый"]}, {"product": ""}]}
            (raw / "products" / "second.json").write_text(json.dumps(data))
            stats, jobs = labelled_files(raw)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0][0].stem, "second")
            for key in ("labels", "unique", "duplicates", "blank", "pdf_excluded",
                        "multiline", "with_saved_lines", "name_in_saved_group"):
                self.assertEqual(stats[key], 1)
            (raw / "products" / "first.json").write_text(json.dumps(data))
            self.assertEqual(labelled_files(raw)[1], [])

    def test_unreadable_draft_does_not_remove_ocr_hits(self):
        with patch("tools.check_h1_receipts.image._ocr", return_value="Рис"):
            stats = measure(b"fixture", None, [tokens("рис")])
        self.assertEqual(stats["ocr_matches"], 1)
        self.assertEqual(stats["no_draft"], 1)
        self.assertEqual(stats["labelled_name_in_row"], 0)
        self.assertNotIn("Рис", str(stats))

    def test_incomplete_row_is_not_counted_as_complete(self):
        with patch("tools.check_h1_receipts.image._ocr", return_value="Рис 0,3 кг 42,00\nСыр 90,00"):
            stats = measure(b"fixture", None, [tokens("рис"), tokens("сыр")])
        self.assertEqual(stats["both"], 1)
        self.assertEqual(stats["exact"], 2)
        self.assertEqual(stats["labelled_name_in_row"], 2)
