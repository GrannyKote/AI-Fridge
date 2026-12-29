from unittest import TestCase

from app.services.recognition import preview, Unreadable


class ReceiptMarkers(TestCase):
    def test_vat_and_till_markers_are_not_prices(self):
        for tail in ("НДС 10% 5,45", "HДC 20%", "без НДС", "VAT 10%: 5.45", "А", "***"):
            raw = "Рис 1 кг 60,00 " + tail
            row, = preview("receipt", raw)["items"]
            self.assertEqual((row["name"], row["quantity"], row["price"], row["raw"]), ("Рис", 1, 60, raw))

    def test_detached_total_no_spill_to_next_purchase(self):
        raw = "Чай зелёный\n= 90,00 Б"
        a, b = preview("receipt", raw + "\nСок 1 л\n= 55,00\nИТОГО\n= 145,00")["items"]
        self.assertEqual(a, dict(name="Чай зелёный", price=90, quantity=None, unit=None, raw=raw))
        self.assertEqual((b["quantity"], b["unit"], b["price"]), (1, "л", 55))
        row, = preview("receipt", "Сок 1 л 90,00 А\n= 55,00")["items"]
        self.assertEqual(row["price"], 90)

    def test_service_and_orphan_units(self):
        for row in ("*** ИТОГО 120,00", "HДC 20% 10,00", "Код авторизации 123456",
                    "Доставка 1 шт 49,00", "кг 99,00", "Всего позиций 7", "ЧЕК\n= 125,00"):
            with self.assertRaises(Unreadable, msg=row):
                preview("receipt", row)

    def test_label_and_ordinary_numbers_unchanged(self):
        row, = preview("product", "Молоко 2,50 л")["items"]
        self.assertEqual(row["unit"], "л")
        row, = preview("receipt", "Йогурт 3,20 г")["items"]
        self.assertEqual(row["quantity"], 3.2)
