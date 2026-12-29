"""PD-64. Доступ только к временной SQLite в памяти."""
import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import SCHEMA, StockAction, UnitOfMeasurement, UserGroupProduct
from app.services.dish_cost import estimate, price_index


def item(name, amount, unit):
    return dict(name=name, amount=amount, unit=unit)


class DishCost(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://").execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.units = {name: i for i, name in enumerate(["г", "кг", "л", "мл", "шт"], 1)}
        self.db.add_all(UnitOfMeasurement(id=i, name=name) for name, i in self.units.items())

    def lot(self, name, quantity, unit, price, product=1, family=1, day=None, **flags):
        row = UserGroupProduct(id_user_group=family, product_name=name, id_product=product,
            id_unit_of_measurement=self.units[unit], quantity=quantity, price=price,
            id_product_category=1, best_before=None, **flags)
        self.db.add(row)
        self.db.flush()
        if day:
            self.db.add(StockAction(group_id=family, kind="purchase", lines=[dict(lot=row.id)],
                                    created_at=datetime(2026, 8, day, tzinfo=timezone.utc)))

    def test_last_valid_family_price_full_quantity_and_units(self):
        self.lot("Рис", 1, "кг", 200, day=10, is_over=True, is_consumed=True)
        self.lot("Рис", 500, "г", 10, day=2)
        self.lot("Рис", 1, "кг", None, day=11)
        self.lot("Рис", 1, "кг", 999, day=12, is_deleted=True)
        self.lot("Рис", 1, "кг", 999, day=13, needs_review=True)
        self.lot("Рис", 1, "кг", 900, day=14, family=2)
        self.lot("Молоко", 2, "л", 180, product=2, day=9)
        self.lot("Яйца", 10, "шт", 120, product=3, day=15)
        ingredients = [item(" РИС ", 250, "г"), item("Молоко", 500, "мл"), item("Яйца", 2, "шт")]
        result = estimate(price_index(self.db, 1), ingredients, 2)
        self.assertEqual(result["per_portion"], (50 + 45 + 24) / 2)
        self.assertEqual(result["missing"], [])
        self.assertIn("09.08.2026", result["note"])
        other = price_index(self.db, 2)
        self.assertEqual(estimate(other, ingredients[:1], 2)["per_portion"], 112.5)
        self.assertEqual(estimate(other, ingredients, 2)["missing"], ["Молоко", "Яйца"])

    def test_legacy_order_no_invented_date_and_round_once(self):
        self.lot("Соль", 100, "г", 20)
        self.lot("Соль", 100, "г", 1)
        result = estimate(price_index(self.db, 1), [item("Соль", 0.001, "кг")], 2)
        self.assertEqual(result["per_portion"], 0.01)
        self.assertIn("Дата цен неизвестна", result["note"])

    def test_unknown_ambiguous_or_incompatible_no_partial_total(self):
        self.lot("Рис", 500, "г", 80)
        self.lot("Рис", 500, "г", 90, product=2)
        self.lot("Яйца С1", 10, "шт", 120, product=3)
        self.lot("Соль", 100, "г", 10, product=4)
        self.lot("Молоко", 1, "л", None, product=5)
        self.lot("Вода", 1, "л", 0, product=6)
        index = price_index(self.db, 1)
        self.assertEqual(estimate(index, [item("Вода", 1, "л")], 1)["per_portion"], 0)
        result = estimate(index, [item("Соль", 10, "г"), item("Рис", 10, "г"),
            item("Яйца", 2, "шт"), item("Молоко", 1, "л"), item("Соль", 1, "шт"),
            item("Рис", 50, "г")], 2)
        self.assertIsNone(result["per_portion"])
        self.assertEqual(result["missing"], ["Рис", "Яйца", "Молоко", "Соль"])
        for amount, portions in [(None, 2), (0, 2), (1, 0), (1, None)]:
            self.assertIsNone(estimate(index, [item("Соль", amount, "г")], portions)["per_portion"])
        self.assertIsNone(estimate(index, [], 2)["per_portion"])
