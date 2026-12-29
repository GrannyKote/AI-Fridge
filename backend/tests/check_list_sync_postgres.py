"""PD-87/89/90/93/94. Запуск как check_two_cycles_postgres.py, только в отдельном процессе."""
import os
import secrets
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


def exercise(app):
    from app.database import SessionLocal
    from app.models import UserGroupUser

    def join(client, login):
        response = client.post("/api/auth/register", json=dict(login=login,
            password=secrets.token_urlsafe(18)))
        response.raise_for_status()
        account = response.json()
        client.headers["Authorization"] = "Bearer " + account["token"]
        return account["id"], account["groups"][0]["id"]

    with TestClient(app) as a, TestClient(app) as b, TestClient(app) as neighbour:
        first, gid = join(a, "firstbuyer")
        second, _ = join(b, "otherbuyer")
        join(neighbour, "neighbour")
        with SessionLocal() as db:
            db.add(UserGroupUser(id_user=second, id_user_group=gid))
            db.commit()
        path = f"/api/groups/{gid}/purchase/"
        unit = next(u["id"] for u in a.get("/api/units").json() if u["name"] == "г")
        product = dict(unit_id=unit, name="Рис", category="Крупы и макароны", quantity=180)
        add = dict(actor_id=first, operation_id=uuid4().hex, action="add",
                   opening=True, purchase_id=None, product=product)
        assert neighbour.get(path + "sync").status_code == 403
        assert neighbour.post(path + "manual", json=add).status_code == 403
        assert b.post(path + "manual", json=add).status_code == 409
        barrier = Barrier(2)

        def send(_):
            with TestClient(app, headers={"Authorization": a.headers["Authorization"]}) as client:
                barrier.wait(timeout=10)
                response = client.post(path + "manual", json=add)
                response.raise_for_status()
                return response.json()["replay"]

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(send, range(2))) == [False, True]
        snapshot = b.get(path + "sync").json()
        row, = snapshot["items"]
        assert row["quantity"] == 180 and row["author"] == "firstbuyer"
        pid = snapshot["purchase"]["id"]
        assert a.post(path + "manual", json=dict(add, product=dict(product, quantity=300))).status_code == 409
        edit = dict(actor_id=second, operation_id=uuid4().hex, action="revise",
                    purchase_id=pid, item_id=row["id"], quantity=260)
        assert b.post(path + "manual", json=edit).status_code == 200
        assert b.post(path + "manual", json=edit).json()["replay"]
        stale = dict(edit, actor_id=first, quantity=100, operation_id=uuid4().hex)
        assert a.post(path + "manual", json=stale).status_code == 409
        remove = dict(actor_id=first, action="remove", purchase_id=pid,
                      operation_id=uuid4().hex, item_id=row["id"])
        assert a.post(path + "manual", json=remove).status_code == 409
        state = a.get(path + "sync").json()
        current, = state["items"]
        assert current["quantity"] == 260 and current["author"] == "firstbuyer"
        assert current["edits"][-1]["author"] == "otherbuyer"
        assert [e["action"] for e in state["changes"]] == ["revise", "add"]
        remove.update(item_id=current["id"], operation_id=uuid4().hex)
        assert a.post(path + "manual", json=remove).status_code == 200
        assert a.post(path + "manual", json=remove).json()["replay"]
        after = b.get(path + "sync").json()
        assert not after["items"] and len(after["changes"]) == 3
        assert after["changes"][0]["author"] == "firstbuyer"
        assert a.post(path + f"{pid}/cancel").is_success
        assert a.post(path + "manual", json=dict(add, operation_id=uuid4().hex,
                      opening=False, purchase_id=pid)).status_code == 409
        assert a.post(path + "manual", json=add).json()["replay"]
        assert not b.get(path + "sync").json()["items"]
        print("OK: 2 клиента, повтор, авторство, устаревшая версия, закрытие, изоляция")


if __name__ == "__main__":
    if not __debug__ or any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise RuntimeError("Нужен отдельный процесс с включёнными проверками")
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
            exercise(app)
        finally:
            server.cleanup()
