"""Synthetic OCR text only. No images, network or database access."""
import unittest

from app.services.recognition import Unreadable, preview


class ReceiptTotalTest(unittest.TestCase):
    def check_total(self, footer, expected):
        result = preview("receipt", "Молоко 1 л 120,05\n" + footer)
        self.assertEqual(result["receipt_total"], expected)
        self.assertIsNone(result["receipt"])
        self.assertEqual([(row["name"], row["price"]) for row in result["items"]], [("Молоко", 120.05)])

    def test_explicit_total_same_line_or_next(self):
        for footer, expected in (
            ("ИТОГО 120,05", 120.05), ("Итого: = 0.01 р.", 0.01),
            ("Итого к оплате = 1\u202f234,56 ₽", 1234.56), ("ИТОГО: 0", 0),
            ("ИТОГО\n=120.50 руб.", 120.5), ("итого:\n120,5", 120.5),
            ("Итого 120,05\nИТОГО=120.05", 120.05),
        ):
            with self.subTest(footer=footer):
                self.check_total(footer, expected)

    def test_payment_discount_subtotal_and_vat_are_not_totals_or_products(self):
        services = (
            "Промежуточный итог 150,00\nПодытог 150,00\nИтого скидка 29,95\nВаша скидка 29,95\n"
            "ИТОГО БЕЗ СКИДКИ 150,00\nИТОГО НДС 15,00\nВ том числе НДС 15,00\n"
            "Всего к оплате 120,05\nПредоплата 20,00\nБез НДС 110,05\n"
            "Оплата 200,00\nК оплате 120,05\nОплачено картой 120,05\nНаличными 200,00\n"
            "Банковской картой 120,05\nЭлектронными 120,05\nСдача 79,95"
        )
        self.check_total(services, None)
        self.check_total("ИТОГО: 120,05\n" + services, 120.05)
        self.check_total(services + "\nИТОГО 119,99", 119.99)
        self.check_total("Предоплата\n120,05\nИТОГО\n120,05", 120.05)
        with self.assertRaises(Unreadable):
            preview("receipt", services + "\nИТОГО 120,05")

    def test_missing_malformed_and_conflicting_values_remain_unknown(self):
        for footer in ("", "ИТОГО", "Итого\nОплата 120,05", "ИТОГО 120,005", "ИТОГО -120",
                       "ИТОГО 100,00 120,05", "ИТОГО 120,05\nИТОГО = 120,06",
                       "ИТОГО 120,05\nИТОГО 1О0,00", "ИТОГО 150,00 СКИДКА 29,95"):
            with self.subTest(footer=footer):
                self.check_total(footer, None)

    def test_line_price_photo_identity_and_other_modes_unchanged(self):
        raw = "Хлеб 2 шт х 40,00\n=70,05"
        draft = preview("receipt", raw + "\nИТОГО\n=71,01", photo=b"image")
        before = preview("receipt", raw, photo=b"image")
        self.assertEqual(draft["operation_id"], before["operation_id"])
        self.assertEqual(draft["items"], before["items"])
        self.assertEqual(draft["items"][0]["price"], 70.05)
        self.assertEqual(draft["receipt_total"], 71.01)
        self.assertNotIn("receipt_total", preview("product", "Хлеб 2 шт"))
        qr = preview("qr", "t=20261229T0700&s=70.05&fn=1234567890123456&i=123&fp=1234567890&n=1")
        self.assertEqual(qr["receipt"]["total"], 70.05)
        self.assertNotIn("receipt_total", qr)
