"""PD-42, E01/E07/E08. Из backend, с зависимостями приложения в .venv:

PYTHONPATH="$PWD/.venv/lib/python3.12/site-packages:$PWD" uv run --no-project \
    --with pgserver --with httpx --with PyJWT --with alembic python -B tests/check_two_cycles_postgres.py
"""
import os
import secrets
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select


@unittest.skipUnless(__name__ == "__main__", "Запустите отдельно для создания временной PostgreSQL")
class TwoCycles(unittest.TestCase):
    def request_json(self, method, path, **payload):
        response = self.client.request(method, path, json=payload or None)
        response.raise_for_status()
        return response.json()

    def sign_in(self, action, credentials):
        account = self.request_json("POST", "/api/auth/" + action, **credentials)
        self.client.headers["Authorization"] = "Bearer " + account["token"]
        return "/api/groups/" + str(account["groups"][0]["id"])

    def stock(self):
        lots = self.request_json("GET", self.path + "/products")
        self.assertTrue(all(p["name"] == "Рис" and not p["needs_review"] for p in lots))
        return [(p, Decimal(str(p["remaining"])) * {"г": 1, "кг": 1000}[p["unit"]])
                for p in lots]

    def meal(self, name, amount, portions, day):
        return self.request_json("POST", self.path + "/meals", name=name,
            ingredients=[dict(name="Рис", unit="г", amount=amount)],
            base_portions=2, portions=portions, planned_at=day.isoformat() + "T12:00:00")

    def plan(self, day, meals, expected):
        pid = self.request_json("PATCH", self.path + "/purchase/plan",
                                plan_date=day.isoformat())["id"]
        # Из ответа API строим клиентский список. Сервер независимо проверяет
        # дефицит по партиям, не получая ни одной ручной сверки.
        (_, grams), = self.stock()
        deficit = sum(m["amounts"][0] for m in meals) - float(grams)
        self.assertEqual(deficit, expected)
        source = dict(ingredient="Рис", unit="г",
                      versions={str(m["id"]): m["version"] for m in meals})
        item = self.request_json("POST", self.path + "/purchases", **self.rice,
            unit_id=self.units["г"], quantity=deficit, purchase_id=pid, meal_source=source)
        row, = self.request_json("GET", self.path + "/purchases")
        self.assertEqual((row["id"], row["quantity"]), (item["id"], expected))
        self.assertEqual(row["plan_quantity"], expected)
        self.assertIn(f"Не хватает {expected} г", row["plan_check"])
        self.request_json("POST", self.path + f"/purchase/{pid}/approve", pending_ids=[row["id"]])
        return pid, row

    def checkout(self, pid, row, **actual):
        body = dict(operation_id=f"cycle_{pid}", items=[dict(
            id=row["id"], plan_quantity=row["plan_quantity"], storage_place_id=self.place,
            best_before=self.expiry, **actual)])
        for _ in range(2):
            response = self.client.post(self.path + "/purchase/checkout", json=body)
            self.assertEqual(response.status_code, 204, response.text)
        self.assertEqual(self.request_json("GET", self.path + "/purchases"), [])
        status = self.request_json("GET", self.path + "/purchase/status")
        self.assertEqual((status["id"], status["status"]), (pid, "completed"))
        return body

    def test_two_cycles(self):
        from app.database import SessionLocal
        from app.models import PurchaseEvent

        today = date.today()
        tomorrow = today + timedelta(days=1)
        self.expiry = (today + timedelta(days=30)).isoformat()
        self.rice = dict(name="Рис", category="Крупы и макароны")
        family = dict(login="cyclefamily", password=secrets.token_urlsafe(18))
        other = dict(login="neighbour", password=secrets.token_urlsafe(18))
        neighbour = self.sign_in("register", other)
        self.units = {u["name"]: u["id"] for u in self.request_json("GET", "/api/units")}
        self.place = self.request_json("GET", "/api/places")[0]["id"]
        self.request_json("POST", neighbour + "/products", **self.rice, quantity=999,
            unit_id=self.units["г"], best_before=self.expiry, storage_place_id=self.place)
        control = self.request_json("GET", neighbour + "/products")
        self.path = self.sign_in("register", family)
        self.assertNotEqual(self.path, neighbour)
        self.assertEqual(self.client.get(neighbour + "/products").status_code, 403)
        self.request_json("POST", self.path + "/products", **self.rice, quantity=0.2,
            unit_id=self.units["кг"], best_before=tomorrow.isoformat(), storage_place_id=self.place)

        meals = [self.meal("Плов", 150, 4, today), self.meal("Гарнир", 200, 2, today)]
        self.assertEqual([m["amounts"] for m in meals], [[300], [200]])
        first, line = self.plan(today, meals, 300)
        replay = self.checkout(first, line, package=dict(size=500, unit="г", count=1))
        self.assertEqual([g for _, g in self.stock()], [200, 500])
        for meal, left in zip(meals, [400, 200]):
            result = self.request_json("POST", self.path +
                f"/meals/{meal['id']}/consume?version={meal['version']}", amounts=meal["amounts"],
                best_before=self.expiry, total_g=600, serving_g=200)
            self.assertTrue(result["cooked"])
            portions = self.request_json("GET", self.path + "/meals/leftovers")
            portion = next(row for row in portions if row["id"] == meal["id"])
            self.assertEqual((portion["remaining"], portion["remaining_g"]), (3, 600))
            (lot, grams), = self.stock()
            self.assertEqual((lot["package"]["size"], grams), (500, left))

        self.assertEqual(self.sign_in("login", family), self.path)
        second, line = self.plan(tomorrow, [self.meal("Ризотто", 350, 2, tomorrow)], 150)
        self.assertNotEqual(first, second)
        # Запоздалый повтор из предыдущего цикла не должен закрыть новый список.
        self.assertEqual(self.client.post(self.path + "/purchase/checkout", json=replay).status_code, 204)
        self.assertEqual(self.request_json("GET", self.path + "/purchases"), [line])
        self.checkout(second, line, quantity=line["quantity"])
        self.assertEqual(sorted(g for _, g in self.stock()), [150, 200])
        self.assertEqual(self.request_json("GET", self.path + "/meals/reviews"), [])
        history = self.request_json("GET", self.path + "/stock-actions")
        self.assertEqual(sorted(a["cycle_id"] for a in history if a["kind"] == "purchase"),
                         [first, second])
        self.assertEqual(sum(a["kind"] == "meal" for a in history), 2)
        with SessionLocal() as db:
            closed = db.execute(select(PurchaseEvent.household_id, PurchaseEvent.cycle_id)
                .where(PurchaseEvent.kind == "purchase_closed").order_by(PurchaseEvent.id)).all()
            gid = int(self.path.rsplit("/", 1)[1])
            self.assertEqual(closed, [(gid, first), (gid, second)])

        self.assertEqual(self.sign_in("login", other), neighbour)
        self.assertEqual(self.client.post(self.path + "/purchase/checkout", json=replay).status_code, 403)
        self.assertEqual(self.request_json("GET", neighbour + "/products"), control)
        self.assertEqual(self.request_json("GET", neighbour + "/purchases"), [])
        self.assertEqual(self.request_json("GET", neighbour + "/meals/reviews"), [])


if __name__ == "__main__":
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise RuntimeError("Приложение уже загружено, запустите тест отдельным процессом")
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        try:
            url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                              JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false")
            from app.config import settings
            if settings.database_url != url or settings.db_schema != "diplom_all":
                raise RuntimeError("Ожидалась временная БД")
            command.upgrade(Config("alembic.ini"), "head")
            from app.main import app
            with TestClient(app) as client:
                TwoCycles.client = client
                unittest.main(verbosity=2)
        finally:
            server.cleanup()
