"""Запускается отдельным процессом из backend, с одноразовой PostgreSQL."""
import os
import secrets
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import patch
from threading import Event

import pgserver
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


class WeekTest(unittest.TestCase):
    def setUp(self):
        account = self.client.post("/api/auth/register", json=dict(
            login="week" + secrets.token_hex(5), password=secrets.token_urlsafe(18))).json()
        self.client.headers["Authorization"] = "Bearer " + account["token"]
        self.group = "/api/groups/" + str(account["groups"][0]["id"])
        self.week = self.group + "/meals/week"
        self.start = date.today() + timedelta(days=2)
        self.period = self.group + f"/meals?start={self.start}&end={self.start+timedelta(days=6)}"
        self.units = {u["name"]:u["id"] for u in self.get("/api/units")}
        self.body = dict(start=str(self.start), action="preview", entries=[
            dict(template_id=79, portions=4, days=2, planned_at=str(self.start)+"T12:00"),
            dict(template_id=79, portions=2, planned_at=str(self.start+timedelta(days=2))+"T12:00")])

    def get(self, url):
        r = self.client.get(url)
        r.raise_for_status()
        return r.json()

    def send(self, expected=200, **changes):
        r = self.client.post(self.week, json=dict(self.body, **changes))
        self.assertEqual(r.status_code, expected, r.text[:300])
        return r.json()

    def stock(self, expiry):
        self.client.post(self.group+"/products", json=dict(name="Помидоры", category="Овощи",
            quantity=0.4, unit_id=self.units["кг"], best_before=expiry)).raise_for_status()

    def test_preview_changed_stock_parallel_save(self):
        first = self.send()
        self.assertTrue(all(i["notice"] for i in first["items"]))
        self.assertEqual(self.get(self.period), [])
        self.assertEqual(self.get(self.group+"/purchases"), [])
        self.stock("2099-01-01")
        self.send(409, action="shop", revision=first["revision"])
        preview = self.send()
        self.assertEqual(next(i["quantity"] for i in preview["items"] if i["name"]=="Помидоры"),350)
        data = dict(self.body, action="shop", revision=preview["revision"])
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.client.post(self.week, json=data), range(2)))
        self.assertEqual(sorted(r.status_code for r in results), [200,409])
        result = next(r.json() for r in results if r.status_code == 200)
        self.assertEqual((result["created"],result["added"]), (2,4))
        self.assertEqual([r["cooking_days"] for r in self.get(self.period)], [2,1])
        rows = self.get(self.group+"/purchases")
        self.assertEqual(len(rows),4)
        self.assertEqual(next(r["plan_quantity"] for r in rows if r["name"]=="Помидоры"),350)
        self.assertEqual(self.get(self.group+"/products")[0]["remaining"],0.4)
        self.assertTrue(all(len(r["meal_source"]["versions"]) == 2 for r in rows))

    def test_list_watch(self):
        from app.routers import list_watch
        from fastapi import Request
        attached = Event()
        original = Request.is_disconnected
        async def subscribed(request):
            attached.set()
            return await original(request)
        url = self.group + "/purchase/watch"
        gid = int(self.group.split("/")[-1])
        with patch.object(Request, "is_disconnected", subscribed), patch.object(list_watch, "_timeout", 3):
            with ThreadPoolExecutor(1) as pool:
                waiting = pool.submit(self.client.get, url)
                self.assertTrue(attached.wait(2))
                list_watch.notify(gid + 1)
                self.assertFalse(waiting.done())
                self.client.post(self.group+"/purchases", json=dict(name="Рис", category="Крупы",
                    unit_id=self.units["г"], quantity=10)).raise_for_status()
                response = waiting.result(timeout=2)
                self.assertEqual(response.json(), {"changed":True})
                self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertNotIn(gid,list_watch._waiting)
        self.setUp()
        self.assertEqual(self.client.get(url).status_code,403)

    def test_rollback_and_save_only(self):
        from app.services import shopping
        preview = self.send()
        create = shopping.create_purchase
        def fail(*args, **kwargs):
            create(*args, **kwargs)
            raise ValueError("Ошибка после первой строки")
        with patch.object(shopping, "create_purchase", fail):
            self.send(422, action="shop", revision=preview["revision"])
        self.assertEqual(self.get(self.period),[])
        self.assertEqual(self.get(self.group+"/purchases"),[])
        self.send(action="save", revision=preview["revision"])
        self.assertEqual(len(self.get(self.period)),2)
        self.assertEqual(self.get(self.group+"/purchases"),[])

    def test_rescheduled_purchase_stales_preview(self):
        endpoint = self.group + "/purchase/plan"
        self.client.patch(endpoint, json=dict(plan_date=str(self.start))).raise_for_status()
        preview = self.send()
        self.client.patch(endpoint, json=dict(plan_date=str(self.start+timedelta(days=1)))).raise_for_status()
        self.send(409, action="shop", revision=preview["revision"])
        self.assertEqual(self.get(self.period), [])
        self.assertEqual(self.get(self.group+"/purchases"), [])
        fresh = self.send()
        self.assertNotEqual(fresh["revision"],preview["revision"])
        self.assertEqual(self.send(action="shop", revision=fresh["revision"])["added"],4)

    def test_unknown_date_existing_line_members_and_plan(self):
        self.stock(None)
        first = self.send()
        self.assertTrue(any("Помидоры" in s for s in first["skipped"]))
        self.client.post(self.group+"/purchases", json=dict(name="Моцарелла", category="Сыры",
            unit_id=self.units["г"], quantity=10)).raise_for_status()
        self.send(409, action="save", revision=first["revision"])
        second = self.send()
        self.assertTrue(any("Моцарелла" in s for s in second["skipped"]))
        self.client.post(self.group+"/meals", json=dict(name="Салат", portions=2, base_portions=2,
            ingredients=[dict(name="Базилик", unit="г", amount=5)],
            planned_at=str(self.start)+"T10:00")).raise_for_status()
        self.send(409, action="save", revision=second["revision"])
        third = self.send()
        self.assertEqual(next(i["quantity"] for i in third["items"] if i["name"]=="Базилик"),35)
        self.send(409, member_ids=[2000000000])
        self.send(422, entries=[self.body["entries"][0]]*2)
        self.client.put(self.group+"/family/preferences", json=dict(
            preferences=[], exclusions=["помидор"], allergens=[])).raise_for_status()
        self.send(409, action="shop", revision=third["revision"])
        self.send(409)
        other = self.week
        self.setUp()
        self.assertEqual(self.client.post(other, json=self.body).status_code,403)


if __name__ == "__main__":
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise RuntimeError("Запустите тест отдельным процессом")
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
                WeekTest.client = client
                unittest.main(verbosity=2)
        finally:
            server.cleanup()
