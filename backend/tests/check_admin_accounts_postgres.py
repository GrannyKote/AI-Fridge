"""ADM-02. Только синтетические учётные записи и одноразовый PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
import secrets
import unittest

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from check_planning_postgres import temporary_app


class Accounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.database import engine
        cfg = Config("alembic.ini")
        cls.old = secrets.token_urlsafe(20)
        command.downgrade(cfg, "0046")
        with engine.begin() as db:
            db.execute(text('INSERT INTO diplom_all."user"(login,password,is_admin,admin_role) '
                            "VALUES ('prior',:value,true,'owner')"), {"value": cls.old})
        command.upgrade(cfg, "head")

    def test_legacy_and_directory(self):
        from app.database import SessionLocal
        from app.models import User
        account = self.client.post("/api/auth/login", json={"login":"prior", "password":self.old})
        account.raise_for_status()
        with SessionLocal() as db:
            self.assertNotEqual(db.get(User, account.json()["id"]).password, self.old)
        headers = {"Authorization":"Bearer " + account.json()["token"]}
        for name in ("orange44", "orange55", "pear"):
            self.client.post("/api/auth/register", json=dict(login=name, password=self.old)).raise_for_status()
        def page(**params):
            return self.client.get("/api/admin/users", headers=headers, params=params).raise_for_status().json()
        first, = page(q="OrAnge", limit=1)
        second, = page(q="orange", limit=1, offset=1)
        self.assertEqual([first["login"], second["login"]], ["orange44", "orange55"])
        self.assertEqual(page(q=str(second["id"]))[0], second)
        self.assertEqual(page(q="%"), [])
        self.assertNotIn("password", first)
        self.assertNotIn("recovery_digest", first)

    def test_recovery(self):
        from app.database import SessionLocal
        from app.models import User
        user = dict(login="restore96", password=secrets.token_urlsafe(24))
        a = self.client.post("/api/auth/register", json=user).raise_for_status().json()
        auth = dict(Authorization="Bearer " + a["token"])
        path = "/api/auth/recovery-code"
        self.assertEqual(self.client.post(path, json={"password":self.old}, headers=auth).status_code, 403)
        def issue():
            r = self.client.post(path, json={"password":user["password"]}, headers=auth).raise_for_status()
            self.assertEqual(r.headers["cache-control"], "no-store")
            return r.json()["code"]
        previous, current = issue(), issue()
        with SessionLocal() as db:
            row = db.get(User, a["id"])
            self.assertNotEqual(row.password, user["password"])
            self.assertNotEqual(row.recovery_digest, current)
        new = secrets.token_urlsafe(24)
        def redeem(code):
            return self.client.post("/api/auth/recover", json=dict(
                login=user["login"], code=code, new_password=new)).status_code
        self.assertEqual(redeem(previous), 400)
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(redeem, [current, current]), [204, 400])
        self.assertEqual(self.client.get("/api/families", headers=auth).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json=user).status_code, 401)
        user["password"] = new
        self.client.post("/api/auth/login", json=user).raise_for_status()
        with SessionLocal() as db:
            self.assertIsNone(db.get(User, a["id"]).recovery_digest)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        Accounts.client = client
        unittest.main(verbosity=2)
