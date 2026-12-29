"""Одноразовая локальная БД для ручной проверки версии списка и пересчёта."""
import os
import secrets
import tempfile
from datetime import datetime

import pgserver
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient


def seed(c, password):
    account = c.post("/api/auth/register", json=dict(login="verifyplan", password=password)).json()
    c.headers["Authorization"] = "Bearer " + account["token"]
    path = "/api/groups/" + str(account["groups"][0]["id"])
    gram = next(u["id"] for u in c.get("/api/units").json() if u["name"] == "г")
    pid = c.patch(path+"/purchase/plan", json=dict(plan_date="2027-01-01")).json()["id"]
    meal = dict(name="Плов", portions=2, base_portions=2, planned_at="2027-01-01T12:00:00",
                ingredients=[dict(name="Рис", amount=180, unit="г")])
    mid = c.post(path+"/meals", json=meal).json()["id"]
    item = c.post(path+"/purchases", json=dict(name="Рис", category="Крупы и макароны",
        quantity=180, unit_id=gram, purchase_id=pid,
        meal_source=dict(ingredient="Рис", unit="г", versions={str(mid):1}))).json()
    approved = c.post(path+f"/purchase/{pid}/approve", json=dict(pending_ids=[item["id"]])).json()
    assert "Уточните остаток" in approved["items"][0]["plan_check"]
    c.put(path+f"/meals/{mid}?version=1",
          json=dict(meal, portions=4, planned_at="2027-01-03T12:00:00")).raise_for_status()
    c.post(path+"/meals/reviews", json=dict(name="Рис", unit="г", amount=100,
           state="confirmed", best_before="2030-01-01")).raise_for_status()
    current = c.get(path+"/purchases").json()[0]
    assert current["quantity"] == 180 and "Не хватает 260 г" in current["plan_check"]
    assert "2027-01-03" in current["plan_check"]
    stored = c.get(path+"/purchase/versions").json()[0]
    assert datetime.fromisoformat(stored.pop("approved_at")) == datetime.fromisoformat(approved.pop("approved_at"))
    assert stored == approved
    units = {u["name"]:u["id"] for u in c.get("/api/units").json()}
    for name, unit, until in [
        ("Рис басмати","г","2099-05-01"), ("Гречка","г",None),
        ("Помидоры","г","2099-05-01"), ("Моцарелла","г","2099-05-01"),
        ("Базилик","г","2099-05-01"), ("Оливковое масло","мл","2099-05-01")
    ]:
        c.post(path+"/products", json=dict(name=name, category="Прочее", quantity=500,
            unit_id=units[unit], storage_place_id=1, price=100, best_before=until)).raise_for_status()
    library = c.get(path+"/meals/catalog").json()
    assert len(library) == 500
    # (250 + 150 + 10 + 15) × 100 / 500 / 2
    assert next(d for d in library if d["id"] == 79)["cost"]["per_portion"] == 42.5
    assert next(d for d in library if d["id"] == 34)["cost"]["per_portion"] is None


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        cluster = pgserver.get_server(directory)
        try:
            url = cluster.get_uri().replace("postgresql://", "postgresql+psycopg://")
            os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                              JWT_SECRET=secrets.token_urlsafe(48))
            from app.config import settings
            if settings.database_url != url:
                raise RuntimeError("Ожидалась временная БД")
            command.upgrade(Config("alembic.ini"), "head")
            from app.main import app
            with TestClient(app) as client:
                seed(client, os.environ.pop("PREVIEW_PASSWORD"))
            if os.environ.get("PREVIEW_SERVE") == "1":
                app.mount("/", StaticFiles(directory="../frontend/app/dist", html=True))
                # Отдельный origin для проверки первого запуска без сброса
                # настроек существующей вкладки, кэша или service worker.
                uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PREVIEW_PORT", "18437")))
        finally:
            cluster.cleanup()
