import unittest

from app.services.recognition import preview


class ReceiptTable(unittest.TestCase):
    def items(self, text):
        return preview("receipt", text)["items"]

    def test_wrap_with_explicit_volume(self):
        text = "Молоко\nпастеризованное 900 мл 2 89.90 179.80"
        self.assertEqual(self.items(text), [dict(raw=text, name="Молоко пастеризованное",
                                                 quantity=1800, unit="мл", price=179.8)])

    def test_column_numbers_removed_without_guessing_units(self):
        for text in ("Груши 0,325 189,90 61,72", "Груши\n2 50.00 100.00"):
            item, = self.items(text)
            self.assertEqual(item["name"], "Груши")
            self.assertIsNone(item["quantity"])
            self.assertIsNone(item["unit"])

    def test_only_validated_arithmetic_joins_the_title(self):
        for text in ("Чай\nЛистовой 2 80.00 99.00", "Чай\nЛистовой 2 0.00 0.00"):
            item, = self.items(text)
            self.assertNotIn("Чай", item["raw"])
        item, = self.items("Чай\nЛистовой 2 80.00 160.00")
        self.assertEqual(item["name"], "Чай листовой")

    def test_never_join_previous_purchase_or_header(self):
        for previous in ("Рис 500 г", "Рис 90.00", "ИТОГО", "Цена", "КАССОВЫЙ ЧЕК"):
            items = self.items(previous+"\nЧай 1 55.00 55.00")
            self.assertEqual(items[-1]["name"], "Чай")
        item, = self.items("Строка\n2. Чай 1 55.00 55.00")
        self.assertEqual(item["name"], "Чай")

    def test_fractional_counts_or_piece_packs_stay_unresolved(self):
        for text in ("Мука 1 кг 0.5 100.00 50.00", "Чай 20 шт 2 100.00 200.00"):
            item, = self.items(text)
            self.assertIsNone(item["quantity"])
            self.assertIsNone(item["unit"])
