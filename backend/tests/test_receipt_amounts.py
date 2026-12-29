"""Gold integrity and scorer tests only. Parser quality is measured separately by the CLI."""
import unittest

from tools.check_receipt_amounts import evaluate, load, unique_keys, validate


class GoldIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load()
        cls.by_id = {row["id"]: row for row in cls.rows}

    def test_scope(self):
        self.assertGreaterEqual(len(self.rows), 25)
        self.assertGreaterEqual(sum(not r["item"] for r in self.rows), 5)
        self.assertGreaterEqual(sum(r["discount"] is not None for r in self.rows), 3)
        self.assertEqual({r["unit"] for r in self.rows}, {None, "шт", "г", "кг", "мл", "л"})
        self.assertEqual(self.by_id["round"]["price"], "2.50")
        self.assertEqual(self.by_id["pack-discount"]["quantity"], "500")
        self.assertEqual(self.by_id["pack-discount"]["price"], "94.80")
        self.assertEqual(self.by_id["free"]["price"], "0.00")

    def test_reject_bad_measure_money_and_schema(self):
        for change in (dict(quantity="0"), dict(quantity="1.5"), dict(unit="уп"),
                       dict(unit=None), dict(price="99.801"), dict(price="NaN"),
                       dict(price=99.8), dict(price="-99.80"), dict(item=1),
                       dict(extra="bad"), dict(discount="-1.00"), dict(text=" ")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate([{**self.by_id["pieces"], **change}])

    def test_reject_bad_billing(self):
        for key, change in (
            ("pack", dict(pack_size="125")),
            ("pack", dict(billed_unit="г")),
            ("round", dict(price="2.49")),
            ("discount", dict(price="90.00")),
            ("discount", dict(discount="10.99")),
            ("percent", dict(discount_percent="9")),
            ("percent", dict(discount="10.00")),
            ("free", dict(discount="15.01")),
            ("service-vat", dict(item=True)),
        ):
            with self.subTest(key=key, change=change), self.assertRaises(ValueError):
                validate([{**self.by_id[key], **change}])

    def test_no_duplicates(self):
        row = self.rows[0]
        for other in ({**row, "id": "other"}, {**row, "text": "другой фрагмент"}):
            with self.assertRaises(ValueError):
                validate([row, other])
        with self.assertRaises(ValueError):
            unique_keys([("item", True), ("item", False)])


class ScoringContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = {row["id"]: row for row in load()}

    def score(self, key, items):
        row = self.rows[key]

        def predict(text):
            self.assertEqual(text, row["text"])
            return items

        return evaluate([row], predict)

    def test_abstain_or_invent(self):
        self.assertEqual(self.score("service-total", [])["exact"], 1)
        result = self.score("service-total", [{"price": 123.45}])
        self.assertEqual(result["false_items"], 1)
        self.assertEqual(result["fields"]["price"]["spurious"], 1)
        result = self.score("price", [{"quantity": 1, "unit": "шт", "price": 49}])
        self.assertEqual(result["failures"]["price"], ["quantity", "unit"])
        result = self.score("price", [{"price": 49, "discount": 2}])
        self.assertEqual(result["fields"]["discount"]["spurious"], 1)

    def test_missing_multiple_wrong(self):
        row = dict(quantity=2, unit="шт", price=99.8)
        self.assertEqual(self.score("pieces", [row])["exact"], 1)
        self.assertEqual(self.score("pieces", [])["missed"], 1)
        result = self.score("pieces", [row, row])
        self.assertEqual(result["multiple"], 1)
        self.assertEqual(result["fields"]["price"]["correct"], 0)
        for value in (99.81, float("nan"), "99.80", True):
            result = self.score("pieces", [{**row, "price": value}])
            self.assertEqual(result["fields"]["price"]["wrong"], 1)

    def test_discount_capability(self):
        row = dict(quantity=500, unit="г", price=94.8)
        result = self.score("pack-discount", [row])
        self.assertEqual(result["unavailable"], ["unit_price", "discount"])
        row.update(unit_price=49.9, discount=5)
        self.assertEqual(self.score("pack-discount", [row])["exact"], 1)
        row.update(unit_price=None, discount=4.99)
        result = self.score("pack-discount", [row])
        self.assertEqual(result["fields"]["unit_price"]["missing"], 1)
        self.assertEqual(result["fields"]["discount"]["wrong"], 1)
        self.assertEqual(result["exact"], 0)


if __name__ == "__main__":
    unittest.main()
