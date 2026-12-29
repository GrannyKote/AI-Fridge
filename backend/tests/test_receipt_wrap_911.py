from unittest import TestCase
from app.services.recognition import preview


class WrappedDescriptions(TestCase):
    def test_qualifier_needs_both_fields(self):
        for prefix, qualifier in [("Сыр", "сливочный"), ("Молоко", "пастеризованное"),
                                  ("Хлопья", "быстрого приготовления"), ("Печенье", "с корицей")]:
            raw = prefix + "\n" + qualifier + " 250 г 90,00"
            row, = preview("receipt", raw)["items"]
            self.assertEqual((row["name"], row["quantity"], row["price"], row["raw"]),
                             (prefix+" "+qualifier, 250, 90, raw))

    def test_barriers_and_separate_purchases(self):
        for previous in ("Кассовый чек", "Молоко 900 мл", "Хлеб 50,00", "Чай\n", "Цена", "ИТОГО"):
            row = preview("receipt", previous+"\nподсолнечное 1 л 120,00")["items"][-1]
            self.assertEqual(row["name"], "Подсолнечное")
        for next_line in ("Кефир 1 л 70,00", "сливочное 110,00", "сливочное 200 г", "2. Рис 1 кг 99,00"):
            row = preview("receipt", "Масло\n"+next_line)["items"][-1]
            self.assertNotIn("Масло", row["raw"])
