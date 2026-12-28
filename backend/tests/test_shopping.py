"""Регрессия частичной покупки. Тесты не подключаются к базе приложения."""

import unittest
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    SCHEMA, Product, ProductCategory, StoragePlace, UnitOfMeasurement, PurchaseEvent,
    UserGroup, UserGroupProduct, UserGroupPurchase, UserGroupPurchaseProduct,
)
from app.schemas import PurchaseCheckout
from app.services import shopping


class CheckoutTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://").execution_options(
            schema_translate_map={SCHEMA: None}
        )
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False, expire_on_commit=False)
        self.addCleanup(self.db.close)
        now = datetime.now()
        self.db.add_all([
            UnitOfMeasurement(id=1, name="г"),
            ProductCategory(id=1, name="Крупы"),
            StoragePlace(id=1, name="Шкаф"),
            UserGroupPurchase(id_user_group=1, plan_date=date.today(), create_date_time=now),
        ])
        for key, name in [(1, "Рис"), (2, "Гречка")]:
            self.db.add(Product(id=key, name=name, id_product_category=1))
            self.db.add(UserGroupPurchaseProduct(
                id_user_group=1, id_user_group_purchase=1, id_product=key,
                product_name=name, id_unit_of_measurement=1, id_product_category=1,
                quantity=Decimal("300"), create_date_time=now,
            ))
        self.db.commit()

    def checkout(self, *items):
        payload = PurchaseCheckout(items=[
            dict(id=key, quantity=amount, storage_place_id=1, best_before=date.today())
            for key, amount in items
        ])
        shopping.checkout_purchase(self.db, 1, payload)
        self.db.expire_all()

    def remaining(self):
        return {r["product_name"]: r["quantity"] for r in shopping.list_purchases(self.db, 1)}

    def stock(self):
        return list(self.db.scalars(select(UserGroupProduct.quantity).order_by(UserGroupProduct.id)))

    def test_replacement_and_extra(self):
        from app.models import StockAction
        self.db.add(Product(id=3, name="Рис длиннозёрный", id_product_category=1))
        self.db.commit()
        common = dict(storage_place_id=1, best_before=date.today())
        shopping.checkout_purchase(self.db, 1, PurchaseCheckout(items=[
            dict(common,id=1,quantity=200,replacement_id=3),
            dict(common,id=2,quantity=300,unplanned=True)]))
        self.assertEqual(self.remaining(), {"Рис":100})
        replaced, extra = self.db.scalars(select(StockAction).order_by(StockAction.id)).all()
        self.assertEqual(replaced.lines[0]["name"], "Рис длиннозёрный")
        self.assertEqual(replaced.lines[0]["replaced"], "Рис")
        self.assertTrue(extra.lines[0]["unplanned"])

    def test_extra_without_plan_and_retry(self):
        from app.models import StockAction
        self.db.add(UserGroup(id=1, name="Семья"))
        self.db.add(Product(id=3, name="Пшено", id_product_category=1))
        self.db.commit()
        before = self.remaining()
        payload = PurchaseCheckout(operation_id="extra_123", items=[dict(
            id=-1, unplanned=True, quantity=150, storage_place_id=1, best_before=date.today(),
            extra=dict(purchase_id=1, name="Пшено", product_id=3, category="Крупы", unit_id=1))])
        for _ in range(2):
            shopping.checkout_purchase(self.db, 1, payload, 1)
        self.assertEqual(self.stock(), [150])
        self.assertEqual(self.remaining(), before)
        action, = self.db.scalars(select(StockAction)).all()
        self.assertTrue(action.lines[0]["unplanned"])
        self.assertIsNone(action.lines[0]["line"])
        payload.operation_id = "extra_456"
        payload.items[0].extra.purchase_id = 2
        with self.assertRaises(shopping.OperationConflict):
            shopping.checkout_purchase(self.db, 1, payload, 1)
        self.assertEqual(self.stock(), [150])

    def test_wrong_replacement_unit(self):
        self.db.add(UnitOfMeasurement(id=2,name="мл"))
        self.db.add(Product(id=3,name="Жидкость",id_product_category=1,id_unit_of_measurement=2))
        self.db.commit()
        with self.assertRaises(ValueError):
            shopping.checkout_purchase(self.db, 1, PurchaseCheckout(items=[
                dict(id=1,quantity=100,replacement_id=3,storage_place_id=1,best_before=date.today())]))
        self.assertEqual(self.stock(),[])

    def test_partial_then_retry_then_finish(self):
        self.assertEqual(shopping.purchase_state(self.db, 1).status, "planned")
        self.checkout((1, 300))
        self.assertEqual(shopping.purchase_state(self.db, 1).status, "partial")
        self.assertEqual(self.remaining(), {"Гречка": 300})
        self.assertEqual(shopping.get_purchase_header(self.db, 1).id, 1)
        with self.assertRaises(ValueError):
            self.checkout((1, 300))
        self.db.rollback()
        self.assertEqual(self.stock(), [300])
        self.checkout((2, 500))
        self.assertEqual(shopping.purchase_state(self.db, 1).status, "completed")
        self.assertIsNone(shopping.cancel_purchase(self.db, 1, 1))
        self.assertEqual(self.stock(), [300, 500])
        self.assertEqual(list(self.db.scalars(select(PurchaseEvent.kind).order_by(PurchaseEvent.id))),
                         ["purchase_recorded", "purchase_recorded", "purchase_closed"])
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))

    def test_short_quantity_keeps_only_difference(self):
        self.checkout((1, 125.5), (2, 300))
        self.assertEqual(shopping.purchase_state(self.db, 1).status, "partial")
        self.assertEqual(self.remaining(), {"Рис": Decimal("174.5")})
        rest = shopping.list_purchases(self.db, 1)[0]
        self.assertNotEqual(rest["id"], 1)
        self.checkout((rest["id"], 174.5))
        self.assertEqual(self.stock(), [Decimal("125.5"), 300, Decimal("174.5")])
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))

    def test_deleted_line_does_not_keep_list_open(self):
        shopping.delete_purchase_product(self.db, 1, 2)
        self.checkout((1, 350))
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))
        self.assertEqual(self.stock(), [350])

    def test_delete_last_pending_after_partial_checkout(self):
        self.checkout((1, 300))
        self.assertTrue(shopping.delete_purchase_product(self.db, 1, 2))
        self.db.expire_all()
        self.assertEqual(self.remaining(), {})
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))
        self.assertEqual(self.stock(), [300])

    def test_delete_without_purchase_does_not_record_checkout(self):
        self.assertTrue(shopping.delete_purchase_product(self.db, 1, 2))
        self.assertEqual(shopping.get_purchase_header(self.db, 1).plan_date, date.today())
        self.assertTrue(shopping.delete_purchase_product(self.db, 1, 1))
        self.db.expire_all()
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))
        self.assertIsNone(self.db.get(UserGroupPurchase, 1).actual_date)
        self.assertEqual(self.stock(), [])

    def test_cancel_partial_keeps_stock_and_blocks_retry(self):
        self.checkout((1, 300))
        self.assertIsNone(shopping.cancel_purchase(self.db, 2, 1))
        self.assertIsNone(shopping.cancel_purchase(self.db, 1, 999))
        self.assertEqual(shopping.cancel_purchase(self.db, 1, 1).status, "cancelled")
        self.db.expire_all()
        self.assertIsNone(shopping.purchase_state(self.db, 1).actual_date)
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))
        self.assertEqual(self.remaining(), {})
        with self.assertRaises(ValueError):
            self.checkout((2, 300))
        self.db.rollback()
        self.assertEqual(self.stock(), [300])

    def test_finish_partial_only_with_matching_pending_lines(self):
        self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, [1, 2]))
        self.checkout((1, 300))
        for ids in ([], [1], [2, 2]):
            self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, ids))
        self.assertEqual(self.remaining(), {"Гречка": 300})
        closed = shopping.finish_purchase(self.db, 1, 1, [2])
        self.assertEqual(closed.status, "completed")
        self.assertIsNotNone(closed.actual_date)
        self.assertFalse(self.db.get(UserGroupPurchaseProduct, 2).is_purchased)
        self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, [2]))
        self.assertIsNone(shopping.get_purchase_header(self.db, 1))
        self.assertEqual(self.remaining(), {})
        self.assertEqual(self.stock(), [300])

    def test_finish_after_deleting_remainder(self):
        self.checkout((1, 300))
        shopping.delete_purchase_product(self.db, 1, 2)
        self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, [2]))
        self.assertEqual(shopping.finish_purchase(self.db, 1, 1, []).status, "completed")
        self.assertEqual(self.stock(), [300])

    def test_top_up_uses_one_cycle(self):
        self.checkout((1, 150), (2, 300))
        rest, = shopping.list_purchases(self.db, 1)
        self.checkout((rest["id"], 150))
        purchases = self.db.scalars(select(UserGroupPurchase)).all()
        self.assertEqual([(p.id, p.status) for p in purchases], [(1, "completed")])
        self.assertEqual(self.stock(), [150, 300, 150])

    def test_new_cycle_keeps_old_remainder_out_of_stock_and_list(self):
        self.db.add(UserGroup(id=1, name="Семья"))
        self.db.commit()
        self.checkout((1, 300))
        self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, [], start_new=True))
        self.assertEqual(self.remaining(), {"Гречка": 300})
        new = shopping.finish_purchase(self.db, 1, 1, [2], start_new=True)
        self.assertNotEqual(new.id, 1)
        self.assertEqual(new.status, "planned")
        self.assertIsNone(new.plan_date)
        self.assertEqual(self.db.get(UserGroupPurchase, 1).status, "completed")
        self.assertFalse(self.db.get(UserGroupPurchaseProduct, 2).is_purchased)
        self.assertIsNone(shopping.finish_purchase(self.db, 1, 1, [2], start_new=True))
        with self.assertRaises(ValueError):
            self.checkout((2, 300))
        self.db.rollback()
        self.assertEqual(self.remaining(), {})
        self.assertEqual(self.stock(), [300])

    def test_invalid_batch_rolls_back(self):
        with self.assertRaises(ValueError):
            self.checkout((1, 100), (999, 300))
        self.db.rollback()
        self.assertEqual(self.stock(), [])
        self.assertEqual(self.remaining(), {"Рис": 300, "Гречка": 300})
