"""PD-95/106. Отдельный процесс из backend; только временный PostgreSQL."""
import os
import secrets
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select


MOSCOW = ZoneInfo("Europe/Moscow")


@unittest.skipUnless(__name__ == "__main__", "Нужен отдельный процесс с временной БД")
class InsightsTest(unittest.TestCase):
    def account(self):
        result = self.client.post("/api/auth/register", json=dict(
            login="stats" + secrets.token_hex(5), password=secrets.token_urlsafe(18)))
        result.raise_for_status()
        user = result.json()
        return user["groups"][0]["id"], {"Authorization": "Bearer " + user["token"]}

    def setUp(self):
        self.gid, self.auth = self.account()
        self.path = f"/api/groups/{self.gid}"
        self.day = datetime.now(MOSCOW).date()
        self.units = {u["name"]: u["id"] for u in self.client.get("/api/units").json()}
        self.place = self.client.get("/api/places").json()[0]["id"]
        self.report = f"/insights?start={self.day}&end={self.day}"

    def api(self, suffix, **payload):
        response = self.client.request("POST" if payload else "GET", self.path + suffix,
                                       headers=self.auth, json=payload or None)
        self.assertTrue(response.is_success, f"{suffix}: {response.status_code} {response.text[:300]}")
        return response.json() if response.content else None

    def buy(self, name, quantity, price, unit="г", *, planned=None, expiry_days=45):
        item = self.api("/purchases", name=name, category="Крупы и макароны",
                        unit_id=self.units[unit], quantity=planned if planned is not None else quantity)
        if planned is not None:
            pid = self.api("/purchase/status")["id"]
            self.api(f"/purchase/{pid}/approve", pending_ids=[item["id"]])
        checkout = dict(operation_id=secrets.token_hex(16), items=[dict(
            id=item["id"], quantity=quantity, price=price, storage_place_id=self.place,
            best_before=(str(self.day + timedelta(days=expiry_days)) if expiry_days is not None else None))])
        for _ in range(2):
            self.api("/purchase/checkout", **checkout)
        return self.api("/stock-actions")[0]["lines"][0]["lot"]

    def use(self, lot, amount, *, waste=False):
        path = f"/products/{lot}"
        if waste:
            self.api(path + "/waste", quantity=amount, reason="spoiled")
        else:
            self.api(path + "/consumption", quantity=amount)
        return self.api("/stock-actions")[0]["id"]

    def undo(self, action):
        result = self.client.post(self.path + f"/stock-actions/{action}/undo", headers=self.auth)
        result.raise_for_status()

    def move_action(self, action_id, days_ago):
        """Все факты проводит API. Сдвигаем только время на тестовой БД."""
        from app.database import SessionLocal
        from app.models import StockAction, UserGroupProductConsumption, UserGroupPurchase

        stamp = datetime.combine(self.day - timedelta(days=days_ago), time(12), MOSCOW)
        local = stamp.astimezone().replace(tzinfo=None)
        with SessionLocal() as db:
            action = db.get(StockAction, action_id)
            self.assertEqual(action.group_id, self.gid)
            action.created_at = stamp
            if action.kind == "consumption":
                for line in action.lines:
                    db.get(UserGroupProductConsumption, line["id"]).date_time = local
            elif action.kind == "purchase":
                cycle = db.get(UserGroupPurchase, action.cycle_id)
                cycle.create_date_time = cycle.actual_date = local
            db.commit()

    def snapshot(self):
        # Читаем значения строк, а не только счётчики: GET не должен незаметно
        # поменять цены, даты, статусы, складские операции или план другой семьи.
        from app.database import SessionLocal
        from app.models import (Meal, PurchaseEvent, StockAction, StockReview, UserGroupProduct,
                                UserGroupProductConsumption, UserGroupProductWaste,
                                UserGroupPurchase, UserGroupPurchaseProduct)

        models = (Meal, PurchaseEvent, StockAction, StockReview, UserGroupProduct,
                  UserGroupProductConsumption, UserGroupProductWaste,
                  UserGroupPurchase, UserGroupPurchaseProduct)
        with SessionLocal() as session:
            return {model.__tablename__: session.execute(
                select(model.__table__).order_by(model.id)).all() for model in models}

    def test_access_and_read_only(self):
        other, foreign = self.account()
        self.buy("Рис", 1000, 250)
        self.api("/purchases", name="Гречка", category="Крупы и макароны",
                 unit_id=self.units["г"], quantity=500)
        before = self.snapshot()
        for suffix in (self.report, "/predictions"):
            url = self.path + suffix
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(self.client.get(url, headers=foreign).status_code, 403)
            self.assertEqual(self.client.get(f"/api/groups/{other}" + suffix,
                                              headers=self.auth).status_code, 403)
            for _ in range(2):
                self.api(suffix)
            empty = self.client.get(f"/api/groups/{other}" + suffix, headers=foreign)
            empty.raise_for_status()
            self.assertEqual(empty.headers["cache-control"], "no-store")
            self.assertNotIn("Рис", empty.text)
            self.assertNotIn("Гречка", empty.text)
        self.assertEqual(self.snapshot(), before)

    def test_cold_start_and_invalid_dates(self):
        forecast = self.api("/predictions")
        self.assertTrue(forecast["cold_start"])
        self.assertIsNone(forecast["next_purchase_date"])
        self.assertEqual(forecast["products"], [])
        self.assertEqual(forecast["recommendations"], [])
        report = self.api(self.report)
        for key in ("spending", "food", "waste"):
            self.assertEqual(report[key], dict(amount=None, priced=0, missing=0))
            self.assertIsNone(report["change"][key])

    def test_period_boundaries(self):
        start = self.day - timedelta(days=365)
        report = self.api(f"/insights?start={start}&end={self.day}")
        self.assertEqual((report["start"], report["end"]), (str(start), str(self.day)))
        for first, last in ((self.day, self.day - timedelta(days=1)),
                            (start - timedelta(days=1), self.day),
                            ("0001-01-01", "0001-01-01"),
                            ("9999-12-29", "9999-12-29"),
                            ("2026-02-29", "2026-03-01")):
            with self.subTest(start=first, end=last):
                url = self.path + f"/insights?start={first}&end={last}"
                self.assertEqual(self.client.get(url, headers=self.auth).status_code, 422)

    def test_prices_actual_plan_waste_and_undo(self):
        lot = self.buy("Рис", 500, 100, planned=400)
        eaten = self.use(lot, 150)
        waste = self.use(lot, 100, waste=True)
        before = self.snapshot()
        report = self.api(self.report)
        self.assertEqual(self.snapshot(), before)
        for key, expected in (("spending", 100), ("food", 30), ("waste", 20)):
            self.assertEqual(report[key], dict(amount=expected, priced=1, missing=0))
            self.assertEqual(report["weeks"][0][key], report[key])
        price, = report["prices"]
        self.assertEqual((price["name"], price["unit"]), ("Рис", "кг"))
        self.assertEqual(price["points"], [{"date": str(self.day), "price": 200}])
        plan, = report["plan"]
        self.assertEqual((plan["name"], plan["planned"], plan["actual"]), ("Рис", 400, 500))
        self.assertFalse(plan["unplanned"])
        loss, = report["wasted"]
        self.assertEqual((loss["name"], loss["amount"], loss["quantity"], loss["unit"]),
                         ("Рис", 20, 0.1, "кг"))
        self.undo(waste)
        self.undo(eaten)
        corrected = self.api(self.report)
        self.assertIsNone(corrected["food"]["amount"])
        self.assertIsNone(corrected["waste"]["amount"])
        self.assertEqual(corrected["wasted"], [])
        self.assertEqual(corrected["spending"]["amount"], 100)
        purchase = next(a for a in self.api("/stock-actions") if a["kind"] == "purchase")
        self.undo(purchase["id"])
        after = self.api(self.report)
        self.assertIsNone(after["spending"]["amount"])
        self.assertEqual(after["prices"], [])

    def test_meal_consumption_and_free_lot(self):
        self.buy("Рис", 1, 160, unit="кг")
        self.buy("Гречка", 300, 0)
        meal = self.api("/meals", name="Гарнир", planned_at=f"{self.day}T12:00",
                        base_portions=2, portions=2,
                        ingredients=[dict(name="Рис", unit="г", amount=250)])
        self.api(f"/meals/{meal['id']}/consume?version={meal['version']}", amounts=[250], best_before="2099-01-01")
        report = self.api(self.report)
        self.assertEqual(report["spending"], dict(amount=160, priced=2, missing=0))
        self.assertEqual(report["food"], dict(amount=40, priced=1, missing=0))
        self.assertEqual([r["planned"] for r in report["plan"]], [None, None])
        action = next(a for a in self.api("/stock-actions") if a["kind"] == "meal")
        self.undo(action["id"])
        self.assertIsNone(self.api(self.report)["food"]["amount"])

    def test_weighted_price_previous_period_and_missing_price(self):
        self.buy("Рис", 1000, 150)
        self.move_action(self.api("/stock-actions")[0]["id"], 1)
        self.buy("Рис", 500, 100)
        self.buy("Рис", 1, 350, unit="кг")
        report = self.api(self.report)
        self.assertEqual(report["spending"], dict(amount=450, priced=2, missing=0))
        self.assertEqual(report["previous"]["spending"]["amount"], 150)
        self.assertEqual(report["change"]["spending"], 300)
        price, = report["prices"]
        self.assertEqual(price["points"], [{"date": str(self.day), "price": 300}])
        lot = self.buy("Гречка", 600, None)
        self.use(lot, 50, waste=True)
        partial = self.api(self.report)
        self.assertEqual(partial["spending"], dict(amount=450, priced=2, missing=1))
        self.assertEqual(partial["waste"], dict(amount=None, priced=0, missing=1))
        self.assertIsNone(partial["change"]["spending"])
        yesterday = self.day - timedelta(days=1)
        both = self.api(f"/insights?start={yesterday}&end={self.day}")
        self.assertEqual(both["spending"], dict(amount=600, priced=3, missing=1))
        self.assertEqual((both["weeks"][0]["start"], both["weeks"][-1]["end"]),
                         (str(yesterday), str(self.day)))

    def test_consumption_forecast_excludes_undo_and_pending(self):
        lot = self.buy("Рис", 1000, 200)
        self.move_action(self.api("/stock-actions")[0]["id"], 7)
        self.undo(self.use(lot, 100))
        for days, amount in ((6, 200), (3, 200)):
            self.move_action(self.use(lot, amount), days)
        sparse = self.api("/predictions")
        self.assertTrue(sparse["cold_start"])
        self.assertIsNone(sparse["products"][0]["daily_usage"])
        self.assertEqual(sparse["recommendations"], [])
        self.use(lot, 300)
        before = self.snapshot()
        forecast = self.api("/predictions")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(forecast["cold_start"])
        self.assertEqual((forecast["group_id"], forecast["as_of"], forecast["horizon_days"]),
                         (self.gid, str(self.day), 7))
        product, = forecast["products"]
        self.assertEqual((product["name"], product["unit"], product["remaining"]), ("Рис", "г", 300))
        self.assertEqual((product["usage_days"], product["observed_days"], product["daily_usage"]),
                         (3, 7, 100))
        self.assertEqual(product["runout_date"], str(self.day + timedelta(days=3)))
        recommendation, = forecast["recommendations"]
        self.assertTrue(recommendation["category"])
        self.assertTrue(recommendation["reason"])
        self.assertEqual((recommendation["product_id"], recommendation["quantity"]),
                         (product["product_id"], 400))
        self.api("/purchases", name="Рис", quantity=400, unit_id=self.units["г"],
                 category="Крупы и макароны", product_id=product["product_id"])
        self.assertEqual(self.api("/predictions")["recommendations"], [])

    def test_suggestion_concurrent_and_stale(self):
        lot = self.buy("Рис", 1000, 200)
        for offset in (6, 3, 0):
            self.move_action(self.use(lot, 250), offset)
        self.api("/purchases", name="Гречка", quantity=100, unit_id=self.units["г"],
                 category="Крупы и макароны")
        state = self.api("/purchase/sync")
        item, = self.api("/predictions")["recommendations"]
        product = dict(product_id=item["product_id"], name=item["name"], category=item["category"],
                       unit_id=self.units[item["unit"]], quantity=item["quantity"])
        body = dict(operation_id=secrets.token_hex(16), actor_id=state["actor_id"], action="add",
                    prediction_day=str(self.day), purchase_id=state["purchase"]["id"], product=product)

        def send(data):
            return self.client.post(self.path + "/purchase/manual", headers=self.auth, json=data)

        self.assertEqual(send(dict(body, prediction_day=str(self.day - timedelta(days=1)))).status_code, 409)
        self.use(lot, 20, waste=True)
        self.assertEqual(send(body).status_code, 409)
        self.assertEqual(len(self.api("/purchases")), 1)
        product["quantity"] = self.api("/predictions")["recommendations"][0]["quantity"]
        barrier = Barrier(2)

        def race(data):
            barrier.wait(timeout=10)
            return send(data).status_code

        requests = [body, dict(body, operation_id=secrets.token_hex(16))]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(race, requests))
        self.assertCountEqual(results, [200, 409])
        self.assertTrue(send(requests[results.index(200)]).json()["replay"])
        self.assertCountEqual([row["name"] for row in self.api("/purchases")], ["Рис", "Гречка"])

    def test_regular_purchase_prediction(self):
        for offset in (13, 7, 1):
            self.buy("Рис", 100, 20)
            self.move_action(self.api("/stock-actions")[0]["id"], offset)
        forecast = self.api("/predictions")
        self.assertEqual(forecast["next_purchase_date"], str(self.day + timedelta(days=5)))
        self.assertFalse(forecast["cold_start"])
        self.assertEqual(forecast["recommendations"], [])

    def test_uncertain_stock_not_recommended(self):
        for product, expiry in (("Рис", None), ("Гречка", -1), ("Булгур", 30)):
            lot = self.buy(product, 1, 200, unit="кг", expiry_days=expiry)
            self.move_action(self.api("/stock-actions")[0]["id"], 7)
            for days, amount in ((6, 0.2), (3, 0.2), (0, 0.3)):
                self.move_action(self.use(lot, amount), days)
            if expiry == 30:
                self.api(f"/products/{lot}/review", expected=0.3, expected_review=False, remaining=None)
        forecast = self.api("/predictions")
        self.assertEqual(forecast["recommendations"], [])
        self.assertEqual(len(forecast["products"]), 3)
        for product in forecast["products"]:
            self.assertEqual(product["reliability"], "review")


if __name__ == "__main__":
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise RuntimeError("Нужен чистый процесс до импорта приложения")
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        try:
            url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                              JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false")
            from app.config import settings
            if settings.database_url != url or settings.db_schema != "diplom_all":
                raise RuntimeError("Ожидалась одноразовая БД")
            command.upgrade(Config("alembic.ini"), "head")
            from app.main import app
            with TestClient(app) as client:
                InsightsTest.client = client
                unittest.main(verbosity=2)
        finally:
            server.cleanup()
