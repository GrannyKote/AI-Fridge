import unittest
from datetime import date

from pydantic import ValidationError

from app.schemas import CheckoutItem, PantryItemCreate, PantryItemOut


class ExpiryContract(unittest.TestCase):
    def test_unknown_date_must_be_explicit(self):
        for model, fields in [
            (CheckoutItem, dict(id=1, quantity=5, storage_place_id=1)),
            (PantryItemCreate, dict(name="Рис", category="Крупы", quantity=5)),
            (PantryItemOut, dict(id=1, name="Рис", quantity=5, remaining=5,
                                 base_product_id=None, variant_id=None)),
        ]:
            with self.subTest(model=model):
                with self.assertRaises(ValidationError):
                    model(**fields)
                self.assertIsNone(model(**fields, best_before=None).best_before)
                self.assertEqual(model(**fields, best_before="2030-01-01").best_before, date(2030, 1, 1))
