"""Новый план меняет цель только по выбору, а не факт покупки."""
import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    SCHEMA, Meal, Product, ProductCategory, StockReview, StoragePlace,
    UnitOfMeasurement, UserGroup, UserGroupProduct, UserGroupPurchase, UserGroupPurchaseProduct,
)
from app.schemas import PurchaseCheckout
from app.services import plan_check, shopping


class PlanCheckout(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://").execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.db.add_all([
            UserGroup(id=1, name="Семья"),
            UnitOfMeasurement(id=1, name="г"), UnitOfMeasurement(id=2, name="кг"),
            UnitOfMeasurement(id=3, name="мл"), UnitOfMeasurement(id=4, name="л"),
            ProductCategory(id=1, name="Крупы"), Product(id=1, name="Рис", id_product_category=1),
            StoragePlace(id=1, name="Шкаф"),
            UserGroupPurchase(id=1, id_user_group=1, create_date_time=datetime.now()),
        ])
        self.db.commit()

    def line(self, mid=1, qty=180, day=1, unit_id=1, ingredient_unit="кг", amount=0.36):
        base = "г" if unit_id <= 2 else "мл"
        current = dict(name="Обед", portions=2, base_portions=2,
                       ingredients=[dict(name="Рис", unit=ingredient_unit, amount=amount)])
        self.db.add_all([
            Meal(id=mid, group_id=1, planned_at=datetime(2099, 1, day), current=current,
                 original=current, version=2, cancelled=False),
            UserGroupPurchaseProduct(id=mid, id_user_group=1, id_user_group_purchase=1,
                id_product=1, product_name="Рис", id_unit_of_measurement=unit_id,
                id_product_category=1, quantity=Decimal(str(qty)), create_date_time=datetime.now(),
                meal_source=dict(ingredient="рис", unit=base, versions={str(mid): 1})),
        ])
        self.db.commit()

    def review(self, amount):
        self.db.add(StockReview(group_id=1, checked_at=datetime.now(timezone.utc),
            detail=dict(name="Рис", unit="г", amount=amount, state="confirmed",
                        best_before="2099-01-05" if amount else None),
            stock_snapshot=plan_check.stock_index(self.db, 1).get("рис", "")))
        self.db.commit()

    def rows(self):
        self.db.expire_all()
        return shopping.list_purchases(self.db, 1)

    def buy(self, line_id, **kwargs):
        payload = PurchaseCheckout(operation_id=f"checkout_{line_id}", items=[
            dict(id=line_id, storage_place_id=1, best_before=date(2099, 1, 5), **kwargs)])
        shopping.checkout_purchase(self.db, 1, payload)

    def test_larger_target_and_partial_purchases_reconciled_once(self):
        self.line()
        self.assertIsNone(self.rows()[0]["plan_quantity"])
        self.review(100)
        self.assertEqual(self.rows()[0]["plan_quantity"], 260)
        self.buy(1, quantity=200, plan_quantity=260)
        self.buy(1, quantity=200, plan_quantity=260)
        rest, = self.rows()
        self.assertEqual((rest["quantity"], rest["plan_quantity"]), (60, 60))
        self.review(300)
        self.assertEqual(self.rows()[0]["plan_quantity"], 60)
        self.buy(rest["id"], quantity=50)
        rest, = self.rows()
        self.assertEqual((rest["quantity"], rest["plan_quantity"]), (10, 10))
        self.assertEqual(self.db.scalar(select(UserGroupPurchaseProduct.quantity)
                                        .where(UserGroupPurchaseProduct.id == 1)), 180)

    def test_smaller_target_closes_without_phantom_remainder(self):
        self.line(qty=400)
        self.review(100)
        self.buy(1, plan_quantity=260, package=dict(unit="кг", size="0.13", count=2))
        self.assertEqual(self.rows(), [])
        self.assertEqual(shopping.purchase_state(self.db, 1).status, "completed")
        self.assertEqual(self.db.scalar(select(UserGroupProduct.quantity)), 260)

    def test_original_target_still_available(self):
        self.line(qty=400)
        self.review(100)
        self.buy(1, quantity=260)
        rest, = self.rows()
        self.assertEqual((rest["quantity"], rest["plan_quantity"]), (140, 0))

    def test_stale_or_fabricated_target_refused_before_receipt(self):
        self.line()
        self.review(100)
        self.review(20)
        with self.assertRaises(shopping.OperationConflict):
            self.buy(1, quantity=260, plan_quantity=260)
        self.assertIsNone(self.db.scalar(select(UserGroupProduct.id)))
        self.assertEqual(self.rows()[0]["plan_quantity"], 340)

    def test_partial_then_completed_line_keeps_its_allocation(self):
        self.line(qty=260)
        self.line(mid=2, qty=0.36, unit_id=2)
        self.review(100)
        self.buy(1, quantity=100)
        other, rest = self.rows()
        self.assertEqual((other["plan_quantity"], rest["plan_quantity"]), (0.36, 160))
        self.buy(rest["id"], quantity=160)
        self.assertEqual(self.rows()[0]["plan_quantity"], 0.36)

    def test_replacement_covers_only_the_line_for_which_it_was_accepted(self):
        self.line(qty=260)
        self.line(mid=2)
        name = "Рис длиннозёрный"
        self.db.add(Product(id=2, name=name, id_product_category=1))
        other = self.db.get(UserGroupPurchaseProduct, 2)
        other.meal_source = dict(other.meal_source, ingredient=name)
        other.product_name, other.id_product = name, 2
        meal = self.db.get(Meal, 2)
        meal.current = dict(meal.current, ingredients=[dict(name=name, unit="г", amount=180)])
        self.db.commit()
        self.review(100)
        self.buy(1, quantity=160, replacement_id=2)
        alternative, rest = self.rows()
        self.assertEqual((rest["quantity"], rest["plan_quantity"]), (100, 100))
        self.assertIsNone(alternative["plan_quantity"])
        self.assertEqual(self.db.scalar(select(UserGroupProduct.product_name)), name)

    def test_unknown_expiry_does_not_count_as_usable_or_confirmed_zero(self):
        self.line()
        self.review(100)
        shopping.checkout_purchase(self.db, 1, PurchaseCheckout(items=[
            dict(id=1, quantity=100, storage_place_id=1, best_before=None, plan_quantity=260)]))
        rest, = self.rows()
        self.assertEqual(rest["quantity"], 160)
        self.assertIsNone(rest["plan_quantity"])
        self.assertIn("Уточните остаток", rest["plan_check"])
        self.assertIn("Сколько докупить, пока неизвестно", rest["plan_check"])
        self.assertEqual(rest["plan_check"].count("360 г"), 1)

    def test_lots_use_remaining_volume_and_expiry_order(self):
        self.line(unit_id=4, ingredient_unit="мл", amount=500)
        self.line(mid=2, day=2, unit_id=3, ingredient_unit="л", amount=0.5)
        for unit_id, qty, day in [(3, 300, 3), (4, 0.6, 1)]:
            self.db.add(UserGroupProduct(id_user_group=1, product_name="Рис", id_product=1,
                id_product_category=1, id_unit_of_measurement=unit_id, quantity=qty,
                best_before=date(2099, 1, day)))
        self.db.commit()
        self.assertEqual([r["plan_quantity"] for r in self.rows()], [0, 200])
        self.db.get(UserGroupProduct, 1).needs_review = True
        self.db.commit()
        self.assertEqual([r["plan_quantity"] for r in self.rows()], [None, None])

    def test_period_uses_same_stock_once_and_excludes_other_households_and_cooked_meals(self):
        self.line(qty=260)
        self.line(mid=2, day=2)
        self.line(mid=3, day=3)
        first, second = date(2099, 1, 1), date(2099, 1, 2)
        self.assertEqual(plan_check.period_needs(self.db, 2, first, second), [])
        def deficit():
            row, = plan_check.period_needs(self.db, 1, first, second)
            self.assertEqual((row["name"], row["unit"]), ("рис", "г"))
            return row["plan_quantity"]
        self.assertIsNone(deficit())
        self.review(100)
        self.assertEqual(deficit(), 620)
        self.buy(1, quantity=200)
        self.assertEqual(deficit(), 420)
        self.db.get(Meal, 1).consumption = {"records": []}
        self.db.commit()
        self.assertEqual(deficit(), 60)
        self.db.get(Meal, 2).cancelled = True
        self.db.commit()
        self.assertEqual(plan_check.period_needs(self.db, 1, first, second), [])
