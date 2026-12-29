"""Synthetic receipt drafts only. No images, database, files or live providers."""
import unittest

from app.services.recognition import Unreadable, preview


class ReceiptLines97Test(unittest.TestCase):
    def check_row(self, raw, name, quantity, unit, price):
        draft = preview("receipt", raw)
        self.assertIn("Проверьте", draft["warning"])
        self.assertEqual(draft["items"], [
            dict(raw=raw, name=name, quantity=quantity, unit=unit, price=price)])

    def test_leading_abbreviations_keep_details_and_raw(self):
        self.check_row("  1) КЕФ.  2.5%   900 мл 99,50р. ", "Кефир 2,5%", 900, "мл", 99.5)
        self.check_row("СМЕТ. 15% 200гр. 65,00 рубля", "Сметана 15%", 200, "г", 65)
        self.check_row("ТВОР. 5% 180 г 80,00 ₽", "Творог 5%", 180, "г", 80)
        self.check_row("МОЛ. ПАСТ. Марка 3,2% 1л 89.90", "Молоко паст марка 3,2%", 1, "л", 89.9)
        self.check_row("КАРТОФ. 1,250 кг 99,00", "Картофель", 1.25, "кг", 99)

    def test_no_fuzzy_replacements_or_label_changes(self):
        for raw, name in (("МОЛ. СЕМ", "Мол сем"), ("ТВОР. СЫРОК", "Твор сырок"),
                          ("ГРЕЧ. ХЛОПЬЯ", "Греч хлопья"), ("Кефирный", "Кефирный")):
            self.check_row(raw + " 1 шт 40 р", name, 1, "шт", 40)
        self.assertEqual(preview("product", "КЕФ. 1 л")["items"][0]["name"], "Кеф")

    def test_price_first_with_printed_unit(self):
        self.check_row("Яблоки 189,90 × 0,325 кг = 61,72 руб.", "Яблоки", .325, "кг", 61.72)
        self.check_row("Хлеб 90 р × 2 шт.", "Хлеб", 2, "шт", 180)
        self.check_row("Сыр 99.99x0,5кг", "Сыр", .5, "кг", 50)
        self.check_row("ОГУР.\n  110,00 х 0,500 кг = 45,00", "Огурцы", .5, "кг", 45)

    def test_quantity_first_and_columns(self):
        self.check_row("КЕФ.\n2шт. * 70,00 руб. 130,00р.", "Кефир", 2, "шт", 130)
        self.check_row("Груши 2 шт 45,00 90,00", "Груши", 2, "шт", 90)
        self.check_row("Яблоки 0,325 кг 189.90 61,72 ₽", "Яблоки", .325, "кг", 61.72)
        self.assertIsNone(preview("receipt", "Груши 2 шт 45,00 999,00")["items"][0]["quantity"])

    def test_ambiguous_quantities_require_review(self):
        self.check_row("Хлеб 90 х 2 шт =180", "Хлеб", None, None, 180)
        self.check_row("Хлеб 90 × 2 шт. 180 р.", "Хлеб", None, None, 180)
        self.check_row("Рис 89,90 * 2 = 179,80", "Рис", None, None, 179.8)
        self.check_row("Молоко 2 x 500 мл 89.99", "Молоко", 1000, "мл", 89.99)
        unknown = preview("receipt", "Чай 90,00 × 2 уп = 180,00")["items"][0]
        self.assertIsNone(unknown["quantity"])
        self.assertIsNone(unknown["unit"])

    def test_skip_receipt_metadata_and_keep_photo_identity(self):
        metadata = "В т.ч. НДС 10% 10,00 р.\nПолный расчет 100 руб.\nИТОГО 100 р."
        with self.assertRaises(Unreadable):
            preview("receipt", metadata)
        a = preview("receipt", "КЕФ. 1 л 100 р.\n" + metadata, photo=b"synthetic")
        b = preview("receipt", "Кефир 1 л 100,00", photo=b"synthetic")
        self.assertEqual(len(a["items"]), 1)
        self.assertEqual(a["operation_id"], b["operation_id"])


if __name__ == "__main__":
    unittest.main()
