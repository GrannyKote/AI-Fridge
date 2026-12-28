import unittest
from decimal import Decimal

from app.services.receipt_names import parse_line


class ReceiptNamesTests(unittest.TestCase):
    def test_abbreviations(self):
        key, amount = parse_line("  МОЛ. ПРОСТОКВ ПАСТ. 3.2 % 930МЛ ")
        self.assertEqual(key, "мол простокв паст 3,2%")
        self.assertEqual((amount["quantity"], amount["base_unit"]), (930, "мл"))

    def test_multipliers(self):
        for marker in ["×", "х", "x", "*"]:
            key, amount = parse_line(f"КЕФ 2,5% 2 {marker} 0,5 л")
            self.assertEqual((key, amount["count"], amount["size"]), ("кеф 2,5%", 2, Decimal("0.5")))
            self.assertEqual(amount["quantity"], 1000)

    def test_not_a_quantity(self):
        for line in ["Молоко 2.5%", "Молоко 0 мл", "Творог 5% 140.00", "Рис 2 уп"]:
            self.assertIsNone(parse_line(line)[1])

    def test_mass(self):
        key, amount = parse_line("Рис басмати 0.75 кг")
        self.assertEqual((key, amount["quantity"], amount["base_unit"]), ("рис басмати", 750, "г"))
