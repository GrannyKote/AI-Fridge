"""PD-81/83. Запуск из backend, только на временной PostgreSQL:

PYTHONPATH="$PWD/.venv/lib/python3.12/site-packages:$PWD" uv run --no-project \
    --with pgserver --with httpx --with PyJWT --with alembic python -B tests/check_pantry_import_postgres.py
"""
import os
import secrets
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
from datetime import date
from threading import Barrier

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select


@unittest.skipUnless(__name__ == "__main__", "Запустите отдельно для создания временной PostgreSQL")
class PantryImportTest(unittest.TestCase):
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

    def test_import(self):
        from app.database import SessionLocal
        from app.models import PantryImport, Product

        group = self.register("importfamily")
        endpoint = group + "/products/import"
        unit = next(row["id"] for row in self.get("/api/units") if row["name"] == "г")
        rice = dict(name="Рис", category="Крупы и макароны", unit_id=unit, quantity=150)
        plan = self.client.patch(group + "/purchase/plan", json=dict(plan_date=date.today().isoformat()))
        plan.raise_for_status()
        self.client.post(group + "/purchases", json=dict(rice, purchase_id=plan.json()["id"])).raise_for_status()
        purchases = self.get(group + "/purchases")
        state = self.get(group + "/purchase/status")
        first = dict(rice, name="Крупа импортная", best_before=None)
        second = dict(rice, best_before="2031-10-10", price=19.5, storage_place_id=self.get("/api/places")[0]["id"])
        body = dict(operation_id="receipt_" + secrets.token_hex(16), items=[first, second])

        for invalid in [dict(body, operation_id="short"), dict(body, operation_id="a" * 81),
                        dict(body, operation_id="!" * 16), dict(body, items=[]),
                        dict(body, items=[first] * 101),
                        *(dict(body, items=[{k: v for k, v in first.items() if k != field}])
                          for field in ("unit_id", "quantity", "category"))]:
            self.assertEqual(self.client.post(endpoint, json=invalid).status_code, 422)

        # Вторая строка проходит проверку схемы, но не сохраняется. Откат включает справочник.
        failed = dict(body, items=[first, dict(second, unit_id=999999)])
        self.assertEqual(self.client.post(endpoint, json=failed).status_code, 422)
        self.assertEqual(self.get(group + "/products"), [])
        self.assertEqual(self.get(group + "/stock-actions"), [])
        with SessionLocal() as db:
            self.assertIsNone(db.scalar(select(PantryImport)))
            self.assertIsNone(db.scalar(select(Product).where(Product.name == first["name"])))

        barrier = Barrier(4)

        def send(_):
            barrier.wait(timeout=10)
            response = self.client.post(endpoint, json=body)
            response.raise_for_status()
            return response.json()

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(send, range(4)))
        self.assertCountEqual(results, [dict(added=2, replayed=False)] + [dict(added=2, replayed=True)] * 3)
        changed = dict(body, items=[first, dict(second, quantity=200)])
        self.assertEqual(self.client.post(endpoint, json=changed).status_code, 409)
        self.assertEqual(len(self.get(group + "/stock-actions")), 2)
        self.assertCountEqual([(row["name"], row["remaining"], row["best_before"])
                               for row in self.get(group + "/products")],
                              [(first["name"], 150, None), ("Рис", 150, second["best_before"])])
        self.assertEqual(self.get(group + "/purchases"), purchases)
        self.assertEqual(self.get(group + "/purchase/status"), state)

        other = self.register("importother")
        self.assertEqual(self.client.post(endpoint, json=body).status_code, 403)
        response = self.client.post(other + "/products/import", json=body)
        self.assertEqual(response.json(), dict(added=2, replayed=False))
        batch = dict(operation_id="a" * 80, items=[first] * 100)
        response = self.client.post(other + "/products/import", json=batch)
        self.assertEqual(response.json(), dict(added=100, replayed=False))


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
                    PantryImportTest.client = client
                    unittest.main(verbosity=2)
            finally:
                engine.dispose()
        finally:
            server.cleanup()
