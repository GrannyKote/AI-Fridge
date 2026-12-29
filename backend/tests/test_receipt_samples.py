from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.check_receipt_samples import evaluate, row, score

ITEM = dict(name="Молоко", quantity=1, unit="л", price=90)


class ReceiptSamples(unittest.TestCase):
    def test_same_product_cannot_match_twice(self):
        stats = Counter()
        draft = {"items": [ITEM, ITEM, dict(ITEM, price=None)], "receipt_total": 90}
        score(draft, (Counter([row(ITEM)]), Decimal(90)), stats)
        self.assertEqual((stats["expected_rows"], stats["predicted_rows"], stats["exact_rows"]), (1, 3, 1))
        self.assertEqual(stats["exact_totals"], 1)

    def test_missing_reference_never_implies_accuracy(self):
        stats = Counter()
        score({"items": [ITEM]}, None, stats)
        self.assertNotIn("exact_rows", stats)
        self.assertEqual(stats["rows"], 1)

    def test_unreadable_is_a_miss_and_output_is_aggregate(self):
        with TemporaryDirectory() as folder, patch("tools.check_receipt_samples.image._decode"), \
                patch("tools.check_receipt_samples.image.prepare_receipt"), \
                patch("tools.check_receipt_samples.image._ocr", side_effect=["", "Молоко 1 л 90,00\nИТОГО 90,00"]):
            photo = Path(folder) / "private.jpg"
            photo.write_bytes(b"fixture")
            photo.with_suffix(".jpg.json").write_text(json.dumps({"items": [ITEM], "total": 90}))
            result = evaluate([photo, photo])
            self.assertEqual(result["duplicates"], 1)
            self.assertEqual(result["original"]["expected_rows"], 1)
            self.assertEqual(result["original"]["exact_rows"], 0)
            self.assertEqual(result["prepared"]["exact_rows"], 1)
            self.assertNotIn("private", str(result))
            self.assertNotIn("Молоко", str(result))
