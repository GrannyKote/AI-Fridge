"""PD-102/112. Из backend: запуск отдельным процессом с pgserver и httpx."""
import os
import secrets
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, contextmanager
from threading import Barrier

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


@contextmanager
def temporary_app():
    if any(k == "app" or k.startswith("app.") for k in sys.modules):
        raise RuntimeError("Запустите проверку отдельным процессом")
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        try:
            url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                              JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false")
            with chdir(directory):
                from app.config import settings
            if settings.database_url != url or settings.db_schema != "diplom_all":
                raise RuntimeError("Ожидался временный кластер")
            cfg = Config("alembic.ini")
            command.upgrade(cfg, "head")
            command.downgrade(cfg, "0042")
            command.upgrade(cfg, "head")
            from app.database import engine
            from app.main import app
            try:
                yield app
            finally:
                engine.dispose()
        finally:
            server.cleanup()


class PlanningTest(unittest.TestCase):
    def register(self, name):
        result = self.client.post("/api/auth/register", json={
            "login": name, "password": secrets.token_urlsafe(16)})
        result.raise_for_status()
        data = result.json()
        return data["groups"][0]["id"], {"Authorization": "Bearer " + data["token"]}

    def setUp(self):
        gid, self.owner = self.register("owner" + secrets.token_hex(4))
        _, self.member = self.register("member" + secrets.token_hex(4))
        self.group = f"/api/groups/{gid}"
        code = self.client.post(self.group + "/family/invitations", headers=self.owner).json()["code"]
        self.client.post("/api/families/join", headers=self.member,
                         json=dict(code=code, group_id=gid)).raise_for_status()

    def test_budget(self):
        path = self.group + "/budget/2026-12"
        c = self.client
        self.assertEqual(c.get(path).status_code, 401)
        _, other = self.register("neighbour")
        self.assertEqual(c.get(path, headers=other).status_code, 403)
        self.assertEqual(c.get(path + "0", headers=self.owner).status_code, 422)
        self.assertEqual(c.get(self.group + "/budget/2026-13", headers=self.owner).status_code, 422)
        self.assertEqual(c.get(path, headers=self.owner).json(),
                         dict(month="2026-12", amount_kopecks=None, version=0, can_edit=True))

        def save(amount, version=0, headers=self.owner):
            return c.put(path, headers=headers, json=dict(amount_kopecks=amount, version=version))

        for bad in [0, -1, True, 1.1, 100_000_000_000, "10"]:
            self.assertEqual(save(bad).status_code, 422)
        self.assertEqual(save(1, headers=self.member).status_code, 403)
        self.assertEqual(save(1, headers=other).status_code, 403)
        barrier = Barrier(2)

        def parallel(amount):
            barrier.wait(timeout=10)
            return save(amount).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(parallel, [200001, 440099]), [200, 409])
        response = c.get(path, headers=self.member)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertFalse(response.json()["can_edit"])
        self.assertIn(response.json()["amount_kopecks"], [200001, 440099])
        self.assertIsNone(c.get(self.group + "/budget/2027-01", headers=self.owner).json()["amount_kopecks"])
        self.assertEqual(save(None, 1).json()["version"], 2)
        self.assertEqual(save(1).status_code, 409)
        self.assertEqual(save(1, 2).json()["amount_kopecks"], 1)

    def test_private_feedback(self):
        c = self.client
        path = self.group + "/prediction-feedback"
        unit = next(row["id"] for row in c.get("/api/units", headers=self.owner).json() if row["name"] == "г")
        c.post(self.group + "/products/import", headers=self.owner, json=dict(
            operation_id=secrets.token_hex(12), items=[dict(name="Рис", category="Крупы и макароны",
                                                           unit_id=unit, quantity=100, best_before=None)]
        )).raise_for_status()
        pid = str(c.get(self.group + "/products", headers=self.owner).json()[0]["product_id"])
        url = path + "/" + pid
        gid, other = self.register("external")
        vote = {"rating": "useful"}
        self.assertEqual(c.put(url, headers=other, json=vote).status_code, 403)
        self.assertEqual(c.put(f"/api/groups/{gid}/prediction-feedback/{pid}",
                               headers=other, json=vote).status_code, 404)
        self.assertEqual(c.put(url, headers=self.owner, json={"rating": "x"}).status_code, 422)
        for rating in ["useful", "useful", "unneeded", "wrong_stock", None]:
            c.put(url, headers=self.member, json={"rating": rating}).raise_for_status()
            self.assertEqual(c.get(path, headers=self.member).json(), {pid: rating} if rating else {})
            self.assertEqual(c.get(path, headers=self.owner).json(), {})
        self.assertEqual(c.get(self.group + "/purchases", headers=self.member).json(), [])


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        PlanningTest.client = client
        unittest.main(verbosity=2)
