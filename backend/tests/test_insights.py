"""Семейные финансы: локальная SQLite в памяти, без подключения к PostgreSQL."""
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    SCHEMA, ListVersion, ProductCategory, StockAction, UnitOfMeasurement, UserGroupProduct,
    UserGroupProductConsumption, UserGroupProductWaste,
)
from app.services.insights import report


class InsightsTest(unittest.TestCase):
    sunday = date(2026, 2, 1)
    monday = date(2026, 2, 2)

    def setUp(self):
        engine = create_engine("sqlite://").execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.db.add(ProductCategory(id=1, name="Крупы"))
        self.db.add_all(UnitOfMeasurement(id=i, name=u)
                        for i, u in enumerate(("г", "кг", "шт", "мл", "л"), 1))

    def add(self, quantity, price, unit=1, day=0, group=1, **options):
        lot = UserGroupProduct(id_product=1, id_product_category=1, product_name="Рис",
            id_user_group=group, id_unit_of_measurement=unit, price=price, quantity=quantity,
            **options)
        self.db.add(lot)
        self.db.flush()
        action = StockAction(group_id=group, kind="manual", lines=[dict(lot=lot.id)],
            created_at=datetime(2026, 1, 31, 21, tzinfo=timezone.utc) + timedelta(days=day))
        self.db.add(action)
        return lot, action

    def read(self):
        self.db.commit()
        return report(self.db, 1, self.sunday, self.monday)

    def test_unknown_not_free_and_partial_weeks(self):
        empty = self.read()
        self.assertEqual(empty["spending"], dict(amount=None, priced=0, missing=0))
        self.assertEqual(empty["previous"]["start"], date(2026, 1, 30))
        self.assertEqual([(w["start"], w["end"]) for w in empty["weeks"]],
                         [(self.sunday, self.sunday), (self.monday, self.monday)])
        self.add(300, 30, day=-1)
        self.add(200, 0)
        self.add(100, None, day=1)
        data = self.read()
        self.assertEqual(data["spending"], dict(amount=0, priced=1, missing=1))
        self.assertEqual(data["categories"], [dict(name="Крупы", **data["spending"])])
        self.assertIsNone(data["change"]["spending"])
        self.assertIsNone(data["weeks"][1]["spending"]["amount"])

    def test_weighted_daily_prices_and_bounds(self):
        self.add(500, 50)
        self.add(1, 250, unit=2)
        self.add(400, 100, day=1)
        self.add(2, 30, unit=3)
        self.add(1, 500, day=-2)
        self.add(1, 999, day=-3)
        self.add(1, 999, day=2)
        self.add(1, 999, is_deleted=True)
        foreign, _ = self.add(1, 999, group=2)
        _, undone = self.add(2, 999)
        undone.undone_at = undone.created_at
        self.db.add(StockAction(group_id=1, kind="purchase", created_at=undone.created_at,
                                lines=[dict(lot=foreign.id)]))
        data = self.read()
        self.assertEqual(data["spending"], dict(amount=430, priced=4, missing=0))
        self.assertEqual(data["previous"]["spending"]["amount"], 500)
        self.assertEqual(data["change"]["spending"], -70)
        self.assertEqual(data["prices"], [
            dict(name="Рис", unit="кг", points=[dict(date=self.sunday, price=200),
                                                dict(date=self.monday, price=250)]),
            dict(name="Рис", unit="шт", points=[dict(date=self.sunday, price=15)])])

    def test_usage_from_earlier_lots_price_proportions_and_undo(self):
        lot, _ = self.add(3, 10, unit=2, day=-5, is_over=True)
        unknown, _ = self.add(500, None)
        stamp = datetime(2026, 1, 31, 21, tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
        for model, row, qty, undo in [
            (UserGroupProductConsumption, lot, 1, False),
            (UserGroupProductConsumption, lot, 1, False),
            (UserGroupProductWaste, lot, 1, False),
            (UserGroupProductWaste, unknown, 125, False),
            (UserGroupProductWaste, unknown, 100, True),
        ]:
            self.db.add(model(id_user_group_product=row.id, date_time=stamp, quantity=Decimal(qty),
                              undone_at=datetime.now(timezone.utc) if undo else None))
        data = self.read()
        self.assertEqual(data["food"], dict(amount=6.67, priced=2, missing=0))
        self.assertEqual(data["waste"], dict(amount=3.33, priced=1, missing=1))
        self.assertEqual(data["wasted"], [dict(name="Рис", unit="кг", quantity=1.125, **data["waste"])])
        self.assertEqual(data["weeks"][0]["food"], data["food"])

    def test_approved_snapshot_partial_purchase_and_unplanned(self):
        for idx, quantity in enumerate((300, 200, 500), start=1):
            lot, action = self.add(quantity, 10)
            action.kind = "purchase"
            action.cycle_id = 12
            action.lines = [dict(lot=lot.id, amount=str(quantity), line=idx, unplanned=idx == 3)]
        for group, minutes, plan in [(1, -30, 999), (1, -15, 600), (2, -1, 888), (1, 10, 300)]:
            self.db.add(ListVersion(group_id=group, purchase_id=12, author="test",
                approved_at=action.created_at + timedelta(minutes=minutes),
                items=[dict(id=1, name="Рис", quantity=str(plan), unit="г"),
                       dict(id=4, name="Киноа", quantity="1", unit="кг")]))
        first, omitted, extra = self.read()["plan"]
        self.assertEqual(first, dict(cycle_id=12, name="Рис", unit="г", planned=600,
                                     actual=500, unplanned=False, replaced=None))
        self.assertEqual((omitted["planned"], omitted["actual"]), (1, 0))
        self.assertTrue(extra["unplanned"])
        self.assertIsNone(extra["planned"])
        self.assertEqual(extra["actual"], 500)

    def test_substitution_uses_fact_not_corrected_stock(self):
        lot, action = self.add(20, 50)
        action.kind = "purchase"
        action.cycle_id = 9
        action.lines = [dict(lot=lot.id, line=10, replaced="Гречка", amount="100")]
        self.db.add(ListVersion(group_id=1, purchase_id=9, author="test",
            approved_at=action.created_at - timedelta(minutes=1),
            items=[dict(id=10, name="Гречка", quantity="120", unit="г")]))
        row, = self.read()["plan"]
        self.assertEqual(row, dict(cycle_id=9, name="Рис", unit="г", planned=120,
                                   actual=100, unplanned=False, replaced="Гречка"))
