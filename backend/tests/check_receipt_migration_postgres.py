"""RC-05/07. Run directly; each case starts its own disposable PostgreSQL on /tmp."""
from contextlib import chdir, contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError


BACKEND = Path(__file__).resolve().parents[1]
SCHEMA = "diplom_all"


@contextmanager
def disposable():
    if any(key == "app" or key.startswith("app.") for key in sys.modules):
        raise RuntimeError("Run in a fresh interpreter")
    with TemporaryDirectory(dir="/tmp", prefix="rc53-") as tmp, chdir(tmp), patch.dict(
        os.environ, {"PATH": "/usr/bin:/bin", "HOME": tmp, "XDG_RUNTIME_DIR": tmp,
                     "LANG": "C.UTF-8", "TMPDIR": tmp}, clear=True
    ):
        import pgserver

        data = Path(tmp) / "data"
        data.mkdir(mode=0o700)
        server = pgserver.get_server(data, cleanup_mode="delete")
        try:
            url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
            parsed = make_url(url)
            if parsed.host or parsed.query.get("host") != str(data):
                raise RuntimeError("Expected private Unix socket")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA=SCHEMA,
                              JWT_SECRET=secrets.token_urlsafe(48))
            sys.path.insert(0, str(BACKEND))
            from app.config import settings
            if settings.database_url != url or settings.db_schema != SCHEMA:
                raise RuntimeError("Unexpected database settings")
            from app.database import engine
            try:
                with engine.connect() as conn:
                    if (Path(conn.scalar(text("SHOW data_directory"))).resolve() != data
                            or conn.scalar(text("SHOW listen_addresses"))
                            or inspect(conn).has_schema(SCHEMA)):
                        raise RuntimeError("Expected fresh private cluster")
                cfg = Config()
                cfg.set_main_option("script_location", str(BACKEND / "alembic"))
                yield cfg, engine
            finally:
                engine.dispose()
        finally:
            server.cleanup()


@unittest.skipUnless(__name__ == "__main__", "Standalone process only")
class ReceiptMigration(unittest.TestCase):
    def rows(self, sql):
        with self.db.connect() as conn:
            return conn.execute(text(sql)).all()

    def schema(self, version):
        self.assertEqual(self.rows("SELECT version_num FROM diplom_all.alembic_version"), [(version,)])
        meta = inspect(self.db)
        columns = {c["name"]: c for c in meta.get_columns("pantry_import", schema=SCHEMA)}
        if version == "0052":
            self.assertNotIn("receipt_action_id", columns)
            return
        self.assertTrue(columns["receipt_action_id"]["nullable"])
        links = [fk for fk in meta.get_foreign_keys("pantry_import", schema=SCHEMA)
                 if fk["constrained_columns"] == ["receipt_action_id"]]
        self.assertEqual([(k["referred_schema"], k["referred_table"], k["referred_columns"])
                          for k in links], [(SCHEMA, "stock_action", ["id"])])

    def test_clean(self):
        with disposable() as (cfg, self.db):
            command.upgrade(cfg, "0053")
            self.schema("0053")
            self.assertEqual(self.rows("SELECT count(*) FROM diplom_all.pantry_import"), [(0,)])

    def test_upgrade(self):
        with disposable() as (cfg, self.db):
            command.upgrade(cfg, "0052")
            self.schema("0052")
            with self.db.begin() as conn:
                gid = conn.scalar(text("INSERT INTO diplom_all.user_group(name) VALUES ('legacy') RETURNING id"))
                conn.execute(text("""
                    INSERT INTO diplom_all.pantry_import(group_id,operation_id,fingerprint)
                    VALUES (:gid,'legacy_receipt_001',repeat('a',64))
                """), {"gid": gid})
                conn.execute(text("""
                    INSERT INTO diplom_all.stock_action(group_id,kind,created_at,lines)
                    VALUES (:gid,'manual',now(),json_build_array(json_build_object('receipt',true)))
                """), {"gid": gid})
            legacy = "SELECT group_id, operation_id, fingerprint FROM diplom_all.pantry_import"
            before = self.rows(legacy)
            history = "SELECT id, group_id, lines::text, undone_at FROM diplom_all.stock_action ORDER BY id"
            journal = self.rows(history)
            command.upgrade(cfg, "0053")
            self.schema("0053")
            self.assertEqual(self.rows(legacy), before)
            self.assertEqual(self.rows("SELECT receipt_action_id FROM diplom_all.pantry_import"), [(None,)])
            self.assertEqual(self.rows(history), journal)
            with self.assertRaises(IntegrityError) as failure, self.db.begin() as conn:
                conn.execute(text("UPDATE diplom_all.pantry_import SET receipt_action_id=-1"))
            self.assertEqual(failure.exception.orig.sqlstate, "23503")
            command.downgrade(cfg, "0052")
            self.schema("0052")
            self.assertEqual(self.rows(legacy), before)
            command.upgrade(cfg, "0053")
            self.schema("0053")
            self.assertEqual(self.rows(history), journal)

            # Контракт 0053 проверен выше. Текущий API запускаем только на head.
            command.upgrade(cfg, "head")
            from app.main import app
            with TestClient(app) as client:
                self.check_families(client)

            command.downgrade(cfg, "0053")
            imports = "SELECT * FROM diplom_all.pantry_import ORDER BY group_id,operation_id"
            saved, actions = self.rows(imports), self.rows(history)
            with self.assertRaisesRegex(RuntimeError, "Откат 0053 удалит связи"):
                command.downgrade(cfg, "0052")
            self.schema("0053")
            self.assertEqual(self.rows(imports), saved)
            self.assertEqual(self.rows(history), actions)

    def check_families(self, client):
        def register():
            result = client.post("/api/auth/register", json={
                "login": "rc" + secrets.token_hex(6), "password": secrets.token_urlsafe(18)})
            result.raise_for_status()
            user = result.json()
            return user["groups"][0]["id"], {"Authorization": "Bearer " + user["token"]}

        a, alice = register()
        b, bob = register()
        self.assertNotEqual(a, b)
        units = client.get("/api/units", headers=alice).json()
        unit = next(row["id"] for row in units if row["name"] == "г")
        operation = "receipt_" + "8" * 32
        payload = dict(receipt=True, operation_id=operation, items=[
            dict(name="Рис", category="Крупы и макароны", quantity=100, unit_id=unit,
                 price=20, best_before=None)])

        def send(gid, auth, **options):
            return client.post(f"/api/groups/{gid}/products/import", headers=auth, json={**payload, **options})

        def links():
            records = self.rows("""
                SELECT p.group_id, p.receipt_action_id, s.group_id
                FROM diplom_all.pantry_import p
                LEFT JOIN diplom_all.stock_action s ON s.id=p.receipt_action_id
                WHERE p.receipt_action_id IS NOT NULL
            """)
            self.assertTrue(all(gid == owner for gid, _, owner in records))
            self.assertEqual(len(records), 2)
            return {gid: action for gid, action, _ in records}

        def products(gid, auth):
            response = client.get(f"/api/groups/{gid}/products", headers=auth)
            response.raise_for_status()
            return response.json()

        self.assertEqual(send(a, bob).status_code, 403)
        for gid, auth in ((a, alice), (b, bob)):
            self.assertEqual(send(gid, auth).json(), {"added": 1, "replayed": False})
            self.assertEqual(send(gid, auth).json(), {"added": 1, "replayed": True})
            self.assertEqual(len(products(gid, auth)), 1)
        original = links()
        self.assertNotEqual(original[a], original[b])
        other = products(b, bob)
        undo = f"/api/groups/{a}/stock-actions/{original[a]}/undo"
        self.assertEqual(client.post(undo, headers=bob).status_code, 403)
        client.post(undo, headers=alice).raise_for_status()
        self.assertEqual(products(a, alice), [])
        self.assertEqual(send(a, alice).status_code, 409)
        wrong = send(a, alice, restore_action_id=original[b])
        self.assertEqual(wrong.status_code, 409)
        self.assertEqual(wrong.json()["detail"], {"code": "receipt_undone", "action_id": original[a]})
        self.assertEqual(links(), original)
        self.assertEqual(products(a, alice), [])
        self.assertEqual(send(a, alice, restore_action_id=original[a]).json(), {"added": 1, "replayed": False})
        current = links()
        self.assertNotIn(current[a], original.values())
        self.assertEqual(current[b], original[b])
        self.assertEqual(len(products(a, alice)), 1)
        self.assertEqual(products(b, bob), other)


if __name__ == "__main__":
    # Separate interpreters: settings and the engine are module singletons.
    if len(sys.argv) == 1:
        for case in ("test_clean", "test_upgrade"):
            subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()),
                            "ReceiptMigration." + case], check=True)
    else:
        unittest.main(verbosity=2)
