"""Regression checks for multiline cash register receipts, using synthetic text only."""
import unittest

from app.services.recognition import preview


class ReceiptPackagesTest(unittest.TestCase):
    def row(self, text, name, quantity, unit, price):
        draft = preview("receipt", text)
        self.assertIsNone(draft["receipt"])
        self.assertIn("Проверьте", draft["warning"])
        self.assertEqual(draft["items"], [
            dict(name=name, quantity=quantity, unit=unit, price=price, raw=text)])

    def test_one_or_more_explicit_packs(self):
        self.row("Молоко 900 мл\n1 шт х 89,90 = 89,90", "Молоко", 900, "мл", 89.90)
        self.row("Молоко 900 мл\n2 шт х 89,90 = 179,80", "Молоко", 1800, "мл", 179.80)
        self.row("1) КЕФ. 2.5% 0,9 л\n2 шт. × 89,90", "Кефир 2,5%", 1.8, "л", 179.80)
        self.row("Рис 500 г\n89.90 × 2 шт = 179.80", "Рис", 1000, "г", 179.80)
        self.row("Сахар 1кг\n3,000 шт x 75,00", "Сахар", 3, "кг", 225)

    def test_discounted_total_on_next_line_is_not_a_rate(self):
        self.row("Молоко 900 мл\n2 шт × 89,90\n= 160,00 ₽", "Молоко", 1800, "мл", 160)
        self.row("Рис 500 г\n89,90 × 2 шт\n=160,00", "Рис", 1000, "г", 160)
        self.row("Крупа 400 г\n3 шт 45,00 135,00", "Крупа", 1200, "г", 135)

    def test_weight_sale_does_not_multiply_package_weight(self):
        self.row("Сыр 200 г\n0,300 кг х 900,00 =270,00", "Сыр 200 г", .3, "кг", 270)
        self.row("Бананы\n0,634 кг х 129,99 = 82,41", "Бананы", .634, "кг", 82.41)
        self.row("Хлеб\n2 шт х 40,00 = 80,00", "Хлеб", 2, "шт", 80)

    def test_no_assumed_count_or_invented_pack_size(self):
        self.row("Рис 500 г\n2 х 89,90 = 179,80", "Рис", None, None, 179.80)
        self.row("Чай 100 г\n0,5 шт х 100,00 = 50,00", "Чай 100 г", None, None, 50)
        self.row("Вода\n2 × 500 мл 99,00", "Вода", 1000, "мл", 99)
        self.row("Чай 20 шт\n2 шт × 80,00 = 160,00", "Чай 20 шт", 2, "шт", 160)

    def test_multiple_items_and_receipt_totals_are_independent(self):
        text = ("КАССОВЫЙ ЧЕК\n1. Молоко 900 мл\n1 шт х 89,90 = 89,90\n"
                "2. Рис 500 г\n2 шт х 60,00\n= 110,00\nИТОГО 199,90\nНДС 10% 18,17")
        items = preview("receipt", text)["items"]
        self.assertEqual([(i["name"], i["quantity"], i["unit"], i["price"]) for i in items],
                         [("Молоко", 900, "мл", 89.90), ("Рис", 1000, "г", 110)])


if __name__ == "__main__":
    unittest.main()
