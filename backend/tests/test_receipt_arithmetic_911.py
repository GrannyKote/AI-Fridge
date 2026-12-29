from unittest import TestCase

from app.services.recognition import preview


class ReceiptArithmetic(TestCase):
    def check(self, raw, expected):
        row, = preview("receipt", raw)["items"]
        self.assertEqual((row["name"], row["quantity"], row["unit"], row["price"]), expected)
        self.assertEqual(row["raw"], raw)

    def test_inline_pack_keeps_billed_total(self):
        for separator in (" ", "\n"):
            self.check("Йогурт 4 x 125 г"+separator+"2 шт x 89,00 = 178,00",
                       ("Йогурт 4 x 125 г", 2, "шт", 178))
        self.check("Молоко 900 мл 2 шт x 89,90 = 179,80", ("Молоко", 1800, "мл", 179.8))
        self.check("Сок 200 мл 2 шт х 15,00", ("Сок", 400, "мл", 30))
        self.check("Лимонад 0,5 л x 2 шт = 100,00", ("Лимонад", 1, "л", 100))
        self.check("Сыр 125 г 2 шт 75,00 150,00", ("Сыр", 250, "г", 150))
        self.check("Мыло 100 г 2 шт × 60,00 - 15,00 = 105,00", ("Мыло", 200, "г", 105))
        self.check("Сыр 200 г 0,250 кг × 900,00 = 225,00", ("Сыр 200 г", .25, "кг", 225))

    def test_no_invented_price_scale(self):
        self.check("Яблоки 500 г х 200,00", ("Яблоки", 500, "г", None))
        self.check("Сок 300 мл х 80,00", ("Сок", 300, "мл", None))
        self.check("Яблоки 500 г х 200,00 = 100,00", ("Яблоки", 500, "г", 100))
        self.check("Яблоки 0,5 кг х 200,00", ("Яблоки", .5, "кг", 100))
        self.check("Яблоки 500 г 120,00", ("Яблоки", 500, "г", 120))

    def test_grouping_requires_evidence(self):
        self.check("Чай 1 шт = 1 250,00", ("Чай", 1, "шт", 1250))
        self.check("Сыр 1\u202f250,00 ₽", ("Сыр", None, None, 1250))
        row, = preview("receipt","Сыр 1 250,00\nИТОГО 1 250,00")["items"]
        self.assertEqual((row["name"], row["price"]), ("Сыр", 1250))
        rows = preview("receipt","Сыр 1 250,00\nХлеб 50,00\nИТОГО 300,00")["items"]
        self.assertEqual([r["price"] for r in rows], [250, 50])
        self.check("Сыр 2 125,00 250,00", ("Сыр", None, None, 250))
        self.check("Рис 1 кг 120,00", ("Рис", 1, "кг", 120))
