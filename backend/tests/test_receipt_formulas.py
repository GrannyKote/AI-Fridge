from unittest import TestCase
from app.services.recognition import preview
from tools.check_receipt_amounts import load, preview_report


class ReceiptFormulas(TestCase):
    def test_strict_amounts(self):
        result = preview_report(load())
        self.assertEqual(result["failures"], {})
        self.assertFalse(result["unavailable"])

    def test_inline_discount_and_multipacks(self):
        raw = "Печенье 250 г\n2 шт × 49,90 − 5,00 = 94,80"
        item, = preview("receipt", raw)["items"]
        self.assertEqual((item["quantity"], item["unit"], item["price"]), (500, "г", 94.8))
        self.assertEqual((item["unit_price"], item["discount"], item["raw"]), (49.9, 5, raw))

    def test_discount_does_not_leak_across_items_or_headings(self):
        for tail in ("Скидка 20,00", "ИТОГО 95,00\nСкидка 5,00", "Скидка 99%", "Скидка -5,50"):
            item, = preview("receipt", "Чай 2 шт × 50 = 95,00\n"+tail)["items"]
            self.assertNotIn("discount", item)
            self.assertNotIn("unit_price", item)
            self.assertEqual(item["price"], 95)
        a,b = preview("receipt","Чай 2 шт × 50 = 95,00\nСкидка 5,00\nКофе 1 кг 80,00")["items"]
        self.assertEqual(a["discount"], 5)
        self.assertNotIn("discount", b)

    def test_only_percent_printed_and_reverse_order(self):
        item, = preview("receipt","Яблоки 120,00 × 0,5 кг = 54,00\nСкидка 10%")["items"]
        self.assertEqual(item["discount_percent"], 10)
        self.assertEqual(item["unit_price"], 120)
        self.assertNotIn("discount", item)
