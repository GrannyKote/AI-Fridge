"""TR-01. Запуск из backend, только на временной PostgreSQL:

PYTHONPATH="$PWD/.venv/lib/python3.12/site-packages:$PWD" uv run --no-project \
    --with pgserver --with httpx --with PyJWT --with alembic python -B tests/check_receipt_channels_postgres.py
"""
import os
import secrets
import sys
import tempfile
import unittest
from contextlib import chdir
from datetime import date

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


@unittest.skipUnless(__name__ == "__main__", "Запустите отдельно для создания временной PostgreSQL")
class ReceiptChannelsTest(unittest.TestCase):
    def register(self, login):
        response = self.client.post("/api/auth/register", json=dict(
            login=login, password=secrets.token_urlsafe(18)))
        response.raise_for_status()
        account = response.json()
        self.client.headers["Authorization"] = "Bearer " + account["token"]
        return "/api/groups/" + str(account["groups"][0]["id"])

    def get(self, path):
        response = self.client.get(path)
        response.raise_for_status()
        return response.json()

    def setUp(self):
        self.prepare_family("receipt_" + secrets.token_hex(16))

    def prepare_family(self, key):
        self.group = self.register("family" + secrets.token_hex(5))
        unit = next(row["id"] for row in self.get("/api/units") if row["name"] == "г")
        rice = dict(name="Рис", category="Крупы и макароны", unit_id=unit, quantity=150)
        plan = self.client.patch(self.group + "/purchase/plan", json=dict(plan_date=date.today().isoformat()))
        plan.raise_for_status()
        self.client.post(self.group + "/purchases", json=dict(rice, purchase_id=plan.json()["id"])).raise_for_status()
        row, = self.get(self.group + "/purchases")
        details = dict(price=19.5, best_before="2031-10-10", storage_place_id=self.get("/api/places")[0]["id"])
        self.direct = dict(operation_id=key, receipt=True, items=[dict(rice, **details)])
        self.checkout = dict(operation_id=key, items=[dict(id=row["id"], quantity=150, **details)])

    def state(self):
        return {path: self.get(self.group + "/" + path)
                for path in ("products", "stock-actions", "purchases", "purchase/status")}

    def submit(self, body, status, replayed=False):
        path = "/purchase/checkout" if "id" in body["items"][0] else "/products/import"
        response = self.client.post(self.group + path, json=body)
        self.assertEqual(response.status_code, status, response.text)
        if status == 200:
            self.assertEqual(response.json(), dict(added=len(body["items"]), replayed=replayed))
        return response

    def check_order(self, direct_first):
        before = self.state()
        first, second = (self.direct, self.checkout) if direct_first else (self.checkout, self.direct)
        success = 200 if direct_first else 204
        self.submit(first, success)
        after = self.state()
        self.assertEqual([(p["name"], p["remaining"]) for p in after["products"]], [("Рис", 150)])
        self.assertEqual([a["kind"] for a in after["stock-actions"]], ["manual" if direct_first else "purchase"])
        if direct_first:
            self.assertEqual(after["purchases"], before["purchases"])
            self.assertEqual(after["purchase/status"], before["purchase/status"])
        else:
            self.assertEqual(after["purchases"], [])

        with self.subTest(request="cross-channel"):
            conflict = self.submit(second, 409)
            self.assertIn("напрямую в кладовую" if direct_first else "через список покупок",
                          conflict.json()["detail"])
        self.assertEqual(sum(p["remaining"] for p in self.get(self.group + "/products")), 150)
        self.assertEqual(self.state(), after)

        # Потерянный ответ, изменённое количество и частичное совпадение чека.
        self.submit(first, success, replayed=True)
        for body in (first, second):
            self.submit(dict(body, items=[dict(body["items"][0], quantity=100)]), 409)
        rice, = self.direct["items"]
        self.submit(dict(self.direct, items=[rice, dict(rice, name="Гречка")]), 409)
        self.assertEqual(self.state(), after)

        action, = after["stock-actions"]
        self.client.post(self.group + f"/stock-actions/{action['id']}/undo", json={}).raise_for_status()
        undone = self.state()
        self.assertEqual(undone["products"], [])
        self.submit(second, 409)
        self.assertEqual(self.state(), undone)
        if direct_first:
            self.submit(dict(first, restore_action_id=action["id"]), 200)
            self.submit(second, 409)
            self.assertEqual(sum(p["remaining"] for p in self.get(self.group + "/products")), 150)

    def test_import_then_checkout(self):
        self.check_order(True)

    def test_checkout_then_import(self):
        self.check_order(False)

    def test_receipt_flag_then_checkout_without_prefix(self):
        self.direct["operation_id"] = self.checkout["operation_id"] = secrets.token_hex(8)
        self.check_order(True)

    def test_checkout_then_receipt_flag_without_prefix(self):
        self.direct["operation_id"] = self.checkout["operation_id"] = secrets.token_hex(8)
        self.check_order(False)

    def test_legacy_import_without_receipt_action(self):
        del self.direct["receipt"]
        self.submit(self.direct, 200)
        before = self.state()
        self.submit(self.checkout, 409)
        self.assertEqual(self.state(), before)

    def test_unrelated_manual_keys(self):
        key = "manual_" + secrets.token_hex(16)
        self.submit(dict(self.direct, receipt=False, operation_id=key), 200)
        self.submit(dict(self.checkout, operation_id=key), 204)
        self.assertEqual(sum(p["remaining"] for p in self.get(self.group + "/products")), 300)

    def test_independent_purchases(self):
        self.submit(self.direct, 200)
        self.submit(dict(self.checkout, operation_id="receipt_" + secrets.token_hex(16)), 204)
        self.assertEqual(sum(p["remaining"] for p in self.get(self.group + "/products")), 300)
        self.prepare_family(self.direct["operation_id"])
        self.submit(self.checkout, 204)
        self.submit(self.direct, 409)
        self.assertEqual(sum(p["remaining"] for p in self.get(self.group + "/products")), 150)


if __name__ == "__main__":
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise RuntimeError("Приложение уже загружено, запустите тест отдельным процессом")
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        try:
            url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                              JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false")
            with chdir(directory):
                from app.config import settings
            if settings.database_url != url or settings.db_schema != "diplom_all":
                raise RuntimeError("Ожидалась временная БД")
            command.upgrade(Config("alembic.ini"), "head")
            from app.database import engine
            from app.main import app
            try:
                with TestClient(app) as client:
                    ReceiptChannelsTest.client = client
                    unittest.main(verbosity=2)
            finally:
                engine.dispose()
        finally:
            server.cleanup()
