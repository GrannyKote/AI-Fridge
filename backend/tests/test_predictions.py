"""Offline PD-95..101 scenarios. All inputs and dates are synthetic."""

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (SCHEMA, Product, ProductCategory, UnitOfMeasurement, UserGroupProduct,
                        UserGroupProductConsumption, UserGroupProductWaste,
                        UserGroupPurchase, UserGroupPurchaseProduct)
from app.services.predictions import predictions
from app.services.predictions_baseline import forecast


TODAY = date(2028, 2, 28)


def day(n):
    return TODAY + timedelta(days=n)


def lot(amount, unit="г", expires=30, review=False, pid=31):
    return dict(id_product=pid, product_name="рис", unit=unit, remaining=Decimal(str(amount)),
                best_before=day(expires) if expires is not None else None, needs_review=review)


def usage(n, amount, unit="г", pid=31):
    return dict(id_product=pid, product_name="рис", unit=unit, day=day(n), amount=Decimal(str(amount)))


HISTORY = [usage(-6, 200), usage(-3, 200), usage(0, 300)]


def predict(lots=(), history=(), purchases=(), **kwargs):
    catalog = kwargs.pop("catalog", {31: ("Рис", "Крупы")})
    return forecast(group_id=8, today=TODAY, purchases=[day(n) for n in purchases],
                    lots=lots, usage=history, catalog=catalog, **kwargs)


class PredictionsTest(unittest.TestCase):
    def test_cold_start_no_synthetic_products_or_dates(self):
        report = predict()
        self.assertTrue(report["cold_start"])
        self.assertEqual(report["as_of"], TODAY)
        self.assertEqual(report["group_id"], 8)
        self.assertEqual(report["products"], [])
        self.assertEqual(report["recommendations"], [])
        self.assertIsNone(report["next_purchase_date"])
        self.assertIsNone(report["purchase_id"])
        self.assertTrue(report["purchase_reason"])

    def test_completed_dates_deduplicated_in_window_median_resists_outlier(self):
        report = predict(purchases=[-92, -60, -13, -7, -1, -1, 1])
        self.assertEqual(report["next_purchase_date"], day(5))
        self.assertFalse(report["cold_start"])
        self.assertIn("Медиана", report["purchase_reason"])
        for dates in ([-90, -2, -1], [-2, -2, 0, 1], [-90, -10, -7, -6]):
            self.assertIsNone(predict(purchases=dates)["next_purchase_date"])

    def test_usage_window_requires_distinct_days_and_enough_observation(self):
        for rows in ([], [usage(-7, 5)] * 3, [usage(n, 10) for n in [-3, -1, 0]],
                     [usage(n, 10) for n in [-28, -12, -1, 1]],
                     [usage(n, 10) for n in [-27, -20, -14]]):
            with self.subTest(events=rows):
                report = predict([lot(100)], rows)
                product = report["products"][0]
                self.assertTrue(report["cold_start"])
                self.assertIsNone(product["daily_usage"])
                self.assertIsNone(product["runout_date"])
                self.assertEqual(report["recommendations"], [])
                self.assertTrue(product["reasons"])

    def test_amounts_scaled_once_rate_includes_idle_days(self):
        history = [usage(-6, .1, "кг"), usage(-6, 100), usage(-3, 200), usage(0, 300)]
        report = predict([lot(.2, "кг"), lot(100)], history)
        product = report["products"][0]
        self.assertEqual(product["usage_days"], 3)
        self.assertEqual(product["observed_days"], 7)
        self.assertEqual(product["daily_usage"], 100)
        self.assertEqual(product["remaining"], 300)
        self.assertEqual(product["runout_date"], day(3))
        self.assertEqual(product["earliest_expiry"], day(30))
        self.assertEqual(product["reliability"], "ok")
        self.assertIn("700 г", " ".join(product["reasons"]))
        suggestion = report["recommendations"][0]
        self.assertEqual(suggestion["product_id"], 31)
        self.assertEqual((suggestion["name"], suggestion["category"]), ("Рис", "Крупы"))
        self.assertEqual((suggestion["quantity"], suggestion["unit"]), (400, "г"))
        self.assertIn("100 г/день", suggestion["reason"])

    def test_problem_lot_never_becomes_zero_or_valid_subtotal(self):
        for problem in (lot(20, expires=None), lot(20, expires=-1), lot(20, review=True),
                        lot(-1), lot("NaN"), lot(10, unit="мл"), lot(1, unit="пачка")):
            with self.subTest(problem=problem):
                report = predict([lot(100), problem], HISTORY)
                self.assertEqual(len(report["products"]), 1)
                product = report["products"][0]
                self.assertEqual(product["reliability"], "review")
                self.assertIsNone(product["remaining"])
                self.assertIsNone(product["runout_date"])
                self.assertEqual(report["recommendations"], [])

    def test_earliest_expiry_is_not_runout_and_multiple_lots_use_one_rate(self):
        good = predict([lot(100, expires=0), lot(200, expires=5)], HISTORY)
        self.assertEqual(good["products"][0]["runout_date"], day(3))
        risky = predict([lot(100, expires=0), lot(150, expires=1)], HISTORY)
        product = risky["products"][0]
        self.assertEqual(product["earliest_expiry"], TODAY)
        self.assertEqual(product["remaining"], 250)
        self.assertIsNone(product["runout_date"])
        self.assertIn("испортиться", " ".join(product["reasons"]))
        self.assertEqual(risky["recommendations"], [])

    def test_exhausted_lots_keep_history_but_open_purchase_prevents_duplicates(self):
        empty = predict(history=HISTORY)
        self.assertEqual(empty["products"][0]["remaining"], 0)
        self.assertEqual(empty["products"][0]["runout_date"], TODAY)
        self.assertEqual(empty["recommendations"][0]["quantity"], 700)
        pending = predict(history=HISTORY, purchase_id=78, listed={31})
        self.assertEqual(pending["purchase_id"], 78)
        self.assertEqual(pending["recommendations"], [])
        self.assertIn("Уже в списке", " ".join(pending["products"][0]["reasons"]))

    def test_round_only_the_final_shortfall(self):
        for unit in ("шт", "г", "мл"):
            history = [usage(n, 1, unit) for n in [-7, -4, 0]]
            report = predict([lot(1, unit)], history)
            self.assertEqual(report["products"][0]["daily_usage"], 3 / 8)
            self.assertEqual(report["recommendations"][0]["quantity"], 2)
        self.assertEqual(predict([lot(700)], HISTORY)["recommendations"], [])

    def test_identity_not_name_no_fallback_to_another_product(self):
        report = predict([lot(100, pid=32)], HISTORY, catalog={31: ("Рис", "Крупы"), 32: ("Рис", "Другое")})
        self.assertEqual(len(report["products"]), 2)
        self.assertEqual(report["recommendations"][0]["product_id"], 31)
        self.assertEqual(report["recommendations"][0]["quantity"], 700)
        self.assertEqual(predict([lot(100)], HISTORY, catalog={})["recommendations"], [])


class PredictionQueryTest(unittest.TestCase):
    def test_moscow_day_boundary_undo_waste_ownership_and_pending_cart(self):
        engine = create_engine("sqlite://").execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        session = Session(engine)
        self.addCleanup(session.close)

        def stamp(delta):
            # 21:01 UTC on Feb 27 is already Feb 28 in Moscow.
            utc = datetime(2028, 2, 27, 21, 1, tzinfo=timezone.utc) + timedelta(days=delta)
            return utc.astimezone().replace(tzinfo=None)

        session.add_all([UnitOfMeasurement(id=1, name="г"), ProductCategory(id=2, name="Крупы"),
                         Product(id=31, name="Рис", id_product_category=2)])
        for owner, offset in [(8, -13), (8, -7), (8, -1), (99, -4), (8, 1)]:
            session.add(UserGroupPurchase(id_user_group=owner, status="completed",
                                          create_date_time=stamp(offset), actual_date=stamp(offset)))
        for lot_id, owner, deleted in [(1, 8, False), (2, 99, False), (3, 8, True)]:
            session.add(UserGroupProduct(id=lot_id, id_user_group=owner, id_product=31,
                id_product_category=2, product_name="рис", quantity=1100, id_unit_of_measurement=1,
                best_before=day(30), is_deleted=deleted))
            for offset, amount in [(-6, 200), (-3, 200), (0, 300)]:
                session.add(UserGroupProductConsumption(id_user_group_product=lot_id,
                            quantity=amount, date_time=stamp(offset)))
        session.add(UserGroupProductConsumption(id_user_group_product=1, quantity=100,
                    date_time=stamp(-4), undone_at=stamp(0)))
        session.add(UserGroupProductWaste(id_user_group_product=1, quantity=100, date_time=stamp(-2)))
        session.commit()
        report = predictions(session, 8, TODAY)
        self.assertEqual(report["next_purchase_date"], day(5))
        self.assertEqual(report["products"][0]["daily_usage"], 100)
        self.assertEqual(report["products"][0]["remaining"], 300)
        self.assertEqual(report["recommendations"][0]["quantity"], 400)
        self.assertEqual(report["recommendations"][0]["name"], "Рис")
        self.assertTrue(predictions(session, 17, TODAY)["cold_start"])
        session.add(UserGroupPurchase(id=77, id_user_group=8, status="partial", create_date_time=stamp(0)))
        item = UserGroupPurchaseProduct(id_user_group=8, id_product=31, product_name="Рис",
            id_unit_of_measurement=1, quantity=120, id_product_category=2, id_user_group_purchase=77,
            create_date_time=stamp(0))
        session.add(item)
        session.commit()
        current = predictions(session, 8, TODAY)
        self.assertEqual(current["purchase_id"], 77)
        self.assertEqual(current["recommendations"], [])
        item.is_deleted = True
        session.commit()
        self.assertEqual(predictions(session, 8, TODAY)["recommendations"], report["recommendations"])
