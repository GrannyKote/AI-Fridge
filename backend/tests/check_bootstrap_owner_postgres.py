"""Изолированная проверка консольной и одноразовой активации."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from check_planning_postgres import temporary_app, TestClient


def check():
    with temporary_app() as app, TestClient(app) as client, TemporaryDirectory() as folder:
        from app.bootstrap_owner import create_owner, Refused
        from app.database import SessionLocal
        from app.models import User, AdminAudit
        test = TestCase()
        secret = secrets.token_urlsafe(24)
        def login(name):
            return client.post("/api/auth/login", json={"login": name, "password": secret})

        def overview(name):
            profile = login(name).json()
            assert profile["admin_role"] == "owner" and not profile["groups"]
            headers = {"Authorization": "Bearer " + profile["token"]}
            assert client.get("/api/admin/overview", headers=headers).status_code == 200
            entries = client.get("/api/admin/audit", headers=headers).json()["items"]
            created = [e for e in entries if e["action"] == "bootstrap_owner"]
            assert len(created) == 1 and created[0]["object_id"] == profile["id"]

        assert client.post("/api/auth/register", json={"login": "Family", "password": secret}).status_code == 201
        for name in ("FAMILY", "bad name", "x"):
            with test.assertRaises(Refused):
                create_owner(name, password=secret)
        with test.assertRaises(Refused):
            create_owner("staff", password="x")
        target = Path(folder) / "activation"
        target.touch()
        with test.assertRaises(FileExistsError):
            create_owner("staff", activation_file=target)
        assert target.stat().st_size == 0
        target.unlink()
        with SessionLocal() as db:
            assert db.scalars(select(User.login)).all() == ["Family"]
            assert db.scalar(select(AdminAudit.id)) is None
        print("OK: existing login, invalid input, rollback on file conflict")
        gate = Barrier(2, timeout=10)
        def attempt(name):
            gate.wait()
            try:
                create_owner(name, password=secret)
                return name
            except Refused:
                return None
        with ThreadPoolExecutor(2) as pool:
            names = list(pool.map(attempt, ["staff1", "staff2"]))
        winner, = [name for name in names if name]
        overview(winner)
        with test.assertRaises(Refused):
            create_owner("second", password=secret)
        assert not login("Family").json()["is_admin"]
        print("OK: one concurrent owner, login, overview, audit, family unchanged")

    # Separate process normally owns one temporary_app. Reuse only this disposable
    # schema for the legacy activation test via a fresh invocation below.


def activation():
    with temporary_app() as app, TestClient(app) as client, TemporaryDirectory() as folder:
        from app.bootstrap_owner import create_owner, Refused
        command.downgrade(Config("alembic.ini"), "0054")
        target = Path(folder) / "activation"
        create_owner("pd_admin", activation_file=target)
        assert target.stat().st_mode & 0o777 == 0o600
        secret = secrets.token_urlsafe(24)
        auth = {"login": "pd_admin", "password": secret}
        assert client.post("/api/auth/login", json=auth).status_code == 401
        data = {"login": "pd_admin", "code": target.read_text().strip(), "new_password": secret}
        assert client.post("/api/auth/recover", json=data).status_code == 204
        assert client.post("/api/auth/recover", json=data).status_code == 400
        profile = client.post("/api/auth/login", json=auth).json()
        assert profile["admin_role"] == "owner"
        with TestCase().assertRaises(Refused):
            create_owner("second", activation_file=target)
        # Активация совместима с 0054. Обзор читает журнал согласий с 0057.
        # Проверяем сохранность владельца после штатного обновления схемы.
        command.upgrade(Config("alembic.ini"), "head")
        updated = client.post("/api/auth/login", json=auth)
        assert updated.status_code == 200
        assert updated.json()["id"] == profile["id"]
        assert updated.json()["admin_role"] == "owner"
        headers = {"Authorization": "Bearer " + updated.json()["token"]}
        assert client.get("/api/admin/overview", headers=headers).status_code == 200
        with TestCase().assertRaises(Refused):
            create_owner("second", activation_file=target)
        print("OK: 0054 activation only once, same owner and overview after upgrade to head")


if __name__ == "__main__":
    import subprocess
    import sys
    if sys.argv[1:] == ["activation"]:
        activation()
    else:
        check()
        subprocess.run([sys.executable, "-B", __file__, "activation"], check=True)
