from unittest import TestCase
from tools.audit_receipt_labels import check_indexes, evaluate_native, reference


class LabelAudit(TestCase):
    def test_shifted_and_overlapping_indexes(self):
        doc = dict(groups=[dict(product="Сок", lines=["сок"], indexes=[0])], dropped=[1])
        self.assertEqual(check_indexes(doc, ["Сок", "Чек"]), [True])
        self.assertEqual(check_indexes(doc, ["Чек", "Сок"]), [False])
        doc["dropped"] = [0]
        with self.assertRaises(ValueError):
            check_indexes(doc)

    def test_price_units_and_distinct_comparisons(self):
        text = ("1. [М+] Сок ябл. 250 мл\nЦена х Кол-во: 25,00 х 2 шт = 50,00\n"
                "2. Доставка\nЦена х Кол-во: 10,00 х 1 = 10,00\nИтого 60,00")
        row = dict(name="Сок ябл", quantity=500, unit="мл", price=50)
        counts = evaluate_native(text, [row, row])
        self.assertEqual((counts["expected"], counts["predicted"], counts["deliveries"]), (1, 2, 1))
        self.assertEqual((counts["strict"], counts["folded"], counts["folded_documents"]), (0, 1, 0))
        self.assertEqual(evaluate_native(text, [])["expected"], 1)
        for change in (dict(price=25), dict(unit="г"), dict(quantity=None), dict(name="Сок")):
            self.assertEqual(evaluate_native(text, [{**row, **change}])["folded"], 0)

    def test_totals_and_partial_tables_are_rejected(self):
        text = "1. Груши\nЦена х Кол-во: 80,00 х 0,5 кг = 40,00\nИтого 40,00"
        self.assertEqual(evaluate_native(text, [dict(name="груши", quantity=.5, unit="кг", price=40)])["strict"], 1)
        for bad in ("2. Рис\n"+text, text.replace("80,00", "10,00"), text.replace(" кг", ""),
                    text.replace("Итого 40", "Итого 41"), text.replace("1.", "3.")):
            with self.assertRaises(ValueError):
                reference(bad)
