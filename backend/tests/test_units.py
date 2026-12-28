import unittest
from decimal import Decimal

from app.services.units import convert, scale


class UnitTests(unittest.TestCase):
    def test_mass(self):
        self.assertEqual(convert(Decimal("0.125"), " КГ. ", "граммов"), 125)
        self.assertEqual(convert(Decimal("50"), "гр.", "kg"), Decimal("0.05"))

    def test_milk(self):
        self.assertEqual(Decimal(930) - convert(Decimal("0.5"), "литра", "мл"), 430)

    def test_incompatible(self):
        for source, target in [("л", "кг"), ("шт", "г"), ("уп.", "шт"), ("", "мл")]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                convert(Decimal(1), source, target)
        self.assertIsNone(scale(None))
        self.assertEqual(scale("шт."), ("шт", 1))
