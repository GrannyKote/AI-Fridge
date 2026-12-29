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
        assert [e["name"] for e in after["changes"]] == ["Рис", "Рис", "Рис"]
        assert a.post(path + f"{pid}/cancel").is_success
        assert a.post(path + "manual", json=dict(add, operation_id=uuid4().hex,
                      opening=False, purchase_id=pid)).status_code == 409
        assert a.post(path + "manual", json=add).json()["replay"]
        assert not b.get(path + "sync").json()["items"]
        assert b.get(path + "sync").json()["changes"][0]["action"] == "cancel"
        print("OK: 2 клиента, повтор, авторство, устаревшая версия, закрытие, изоляция")

        group = f"/api/groups/{gid}"
        day = dict(plan_date="2031-01-01")
        cycle = a.patch(path + "plan", json=day).json()["id"]
        assert b.patch(path + "plan", json=day).is_success  # нет правки, нет нового автора
        meal = a.post(group + "/meals", json=dict(name="Плов", planned_at="2031-01-02T12:00",
            base_portions=2, portions=2, ingredients=[dict(name="Рис", amount=180, unit="г")])).json()
        source = dict(ingredient="Рис", unit="г", versions={str(meal["id"]): 1})
        created = b.post(group + "/purchases", json=dict(product, meal_source=source)).json()
        edited = a.patch(group + f"/purchases/{created['id']}", json={"quantity": 200}).json()
        pending = {"pending_ids": [edited["id"]]}
        version = b.post(path + f"{cycle}/approve", json=pending).json()
        assert a.post(path + f"{cycle}/approve", json=pending).json()["id"] == version["id"]
        place = a.get("/api/places").json()[0]["id"]

        def buy(actor, item_id, quantity):
            body = dict(operation_id=uuid4().hex, items=[dict(id=item_id, quantity=quantity,
                        storage_place_id=place, best_before="2031-03-01")])
            for _ in range(2):
                assert actor.post(path + "checkout", json=body).status_code == 204

        buy(a, edited["id"], 100)
        remaining, = b.get(path + "sync").json()["items"]
        assert b.post(path + f"{cycle}/finish", json={"pending_ids": [remaining["id"]]}).is_success
        copied = a.post(path + f"{cycle}/repeat/{version['id']}").json()
        line, = b.get(path + "sync").json()["items"]
        buy(b, line["id"], 200)
        log = a.get(path + "sync").json()["changes"]
        assert [(r["action"], r["author"]) for r in log[:7]] == [
            ("complete", "otherbuyer"), ("repeat", "firstbuyer"), ("finish", "otherbuyer"),
            ("checkout", "firstbuyer"), ("approve", "otherbuyer"),
            ("revise", "firstbuyer"), ("menu", "otherbuyer")]
        assert log[0]["purchase_id"] == copied["id"]
        assert log[5]["name"] == log[6]["name"] == "Рис"
        assert (log[7]["action"], log[7]["author"]) == ("date", "firstbuyer")
        created = a.post(group + "/purchases", json=product).json()
        assert b.delete(group + f"/purchases/{created['id']}").is_success
        log = a.get(path + "sync").json()["changes"]
        assert [(r["action"], r["author"], r["name"]) for r in log[:2]] == [
            ("remove", "otherbuyer", "Рис"), ("add", "firstbuyer", "Рис")]
        created = a.post(group + "/purchases", json=product).json()
        buy(b, created["id"], 50)
        state = a.get(path + "sync").json()
        old = state["purchase"]["id"]
        new = a.post(path + f"{old}/next", json=dict(pending_ids=[state["items"][0]["id"]])).json()
        log = b.get(path + "sync").json()["changes"]
        assert [(r["action"], r["author"], r["purchase_id"]) for r in log[:2]] == [
            ("next", "firstbuyer", new["id"]), ("finish", "firstbuyer", old)]
        print("OK: меню, дата, согласование, повтор, зачисление, завершение и следующий цикл")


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
