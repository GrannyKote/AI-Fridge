"""ADM-01. Из backend: PYTHONPATH=. python tests/check_admin_roles_postgres.py."""
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text, update

from check_planning_postgres import temporary_app


class AdminRolesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.database import engine
        cfg = Config("alembic.ini")
        command.downgrade(cfg, "0045")
        with engine.begin() as db:
            db.execute(text('INSERT INTO diplom_all."user" (login,password,is_admin) '
                            'VALUES (:name,:password,:admin)'),
                       [dict(name=name, password=secrets.token_urlsafe(24), admin=admin)
                        for name, admin in (("legacy_staff", True), ("legacy_member", False))])
        command.upgrade(cfg, "head")

    def test_migration_and_policy(self):
        from app.admin_access import POLICY
        from app.routers.admin import router
        from app.main import ADMIN_MODULES
        routers = [router, *(module.router for module in ADMIN_MODULES)]
        self.assertEqual({route.endpoint.__name__ for sub in routers for route in sub.routes}, set(POLICY))
        response = self.client.get("/api/admin/users", headers=self.owner)
        self.assertEqual(response.headers["cache-control"], "no-store")
        by_name = {u["login"]: u["admin_role"] for u in response.json()}
        self.assertEqual(by_name["legacy_staff"], "owner")
        self.assertIsNone(by_name["legacy_member"])
        from app.database import SessionLocal
        audit = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("0046")
        with SessionLocal() as db, Operations.context(MigrationContext.configure(db.connection())):
            with self.assertRaisesRegex(RuntimeError, "журнал административных действий"):
                audit.module.downgrade()
        with self.assertRaisesRegex(RuntimeError, "Откат невозможен"):
            command.downgrade(Config("alembic.ini"), "0045")
        self.assertEqual(self.client.get("/api/admin/audit").status_code, 401)
        self.admin("GET", "audit?limit=101", 422)
        self.admin("PATCH", f"users/{self.uid}/role", 422, json=dict(
            expected_role=None, admin_role="support", reason="Вместо кода свободный текст"))
        row = self.admin("GET", "audit")["items"][0]
        self.assertEqual((row["action"], row["status_code"], row["reason"]),
                         ("change_role", 422, "request_failed"))

    def test_mutual_demotion_preserves_an_owner(self):
        self.change(None, "owner", "appointment")
        barrier = Barrier(2)

        def demote(pair):
            actor, target = pair
            barrier.wait(timeout=10)
            return self.client.patch(f"/api/admin/users/{target}/role", headers=actor, json=dict(
                admin_role=None, expected_role="owner", reason="departure")).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(demote, [(self.owner, self.uid), (self.member, self.owner_id)]),
                                  [200, 403])

    def test_atomic_with_audit(self):
        from app.database import SessionLocal
        from app.models import AdminAudit, News, User

        def fail(*args):
            raise RuntimeError("Тестовый сбой записи журнала")

        title = "Не публиковать " + secrets.token_hex(4)
        event.listen(AdminAudit, "before_insert", fail)
        try:
            # Монитор приложения преобразует исключение в обезличенный HTTP 500.
            self.change(None, "support", "appointment", 500)
            self.admin("POST", "news", 500, json=dict(header=title, body="Проверка транзакции"))
        finally:
            event.remove(AdminAudit, "before_insert", fail)
        with SessionLocal() as db:
            self.assertIsNone(db.get(User, self.uid).admin_role)
            self.assertIsNone(db.scalar(select(News.id).where(News.header == title)))

    def test_small_groups(self):
        self.change(None, "analyst", "appointment")
        rows = [{"started": 4}, {"started": 5}]
        with patch("app.services.pilot.cohorts", side_effect=lambda db: {"cohorts": rows}):
            self.assertEqual(self.admin("GET", "pilot", actor=self.member)["cohorts"], rows[1:])
            self.assertEqual(self.admin("GET", "pilot")["cohorts"], rows)

    def register(self, prefix, *, owner=False):
        from app.database import SessionLocal
        from app.models import User

        credentials = dict(login=prefix + secrets.token_hex(4), password=secrets.token_urlsafe(16))
        result = self.client.post("/api/auth/register", json=credentials)
        result.raise_for_status()
        uid = result.json()["id"]
        if owner:
            with SessionLocal.begin() as session:
                session.execute(update(User).where(User.id == uid).values(
                    is_admin=True, admin_role="owner"))
        login = self.client.post("/api/auth/login", json=credentials)
        login.raise_for_status()
        data = login.json()
        self.assertEqual(data["admin_role"], "owner" if owner else None)
        self.private.extend([*credentials.values(), data["token"]])
        return uid, {"Authorization": "Bearer " + data["token"]}, data["groups"][0]["id"]

    def setUp(self):
        self.private = []
        self.owner_id, self.owner, self.group_id = self.register("director", owner=True)
        self.uid, self.member, _ = self.register("operator")

    def admin(self, method, path, status=200, *, actor=None, **kwargs):
        response = self.client.request(method, "/api/admin/" + path,
                                       headers=self.owner if actor is None else actor, **kwargs)
        self.assertEqual(response.status_code, status, (method, path, response.status_code))
        if status != 204:
            return response.json()

    def change(self, old, new, reason, status=200):
        result = self.admin("PATCH", f"users/{self.uid}/role", status, json={
            "expected_role": old, "admin_role": new, "reason": reason})
        if status == 200:
            self.assertEqual(result["id"], self.uid)
            self.assertEqual(result["admin_role"], new)
            users = self.admin("GET", "users")
            self.assertEqual(next(row for row in users if row["id"] == self.uid), result)

    def check_access(self, role):
        # Заголовок получен ещё до назначения: права определяются текущей ролью.
        for path in ("users", "news", "catalog/aliases", "audit", "feedback", "pilot"):
            allowed = role == "owner" or (role, path) in {
                ("support", "feedback"), ("analyst", "pilot")}
            with self.subTest(role=role, path=path):
                self.admin("GET", path, 200 if allowed else 403, actor=self.member)
        if role != "owner":
            self.admin("POST", "news", 403, actor=self.member, json={"header": "Объявление"})
            self.admin("PATCH", f"users/{self.owner_id}/role", 403, actor=self.member,
                       json=dict(expected_role="owner", admin_role="analyst", reason="transfer"))

    def test_roles_and_audit(self):
        message, header, body = "Уточнить остаток гречки", "Ответ оператором", "Проверьте вес упаковки"
        self.private.extend([message, header, body, "groats.gif"])
        picture = bytes.fromhex("47494638396101000100800000000000ffffff2c000000000100010000020144003b")
        sent = self.client.post("/api/feedback", headers=self.owner, data={"text": message},
                                files={"images": ("groats.gif", picture, "image/gif")})
        sent.raise_for_status()
        ticket = f"feedback/{sent.json()['id']}"
        self.check_access(None)
        self.change(None, "support", "appointment")
        self.check_access("support")
        detail = self.admin("GET", ticket, actor=self.member)
        self.assertEqual(detail["feedback_text"], message)
        image = f"/api/admin/{ticket}/items/{detail['items'][0]['id']}"
        self.assertEqual(self.client.get(image, headers=self.member).content, picture)
        reply = dict(header=header, body=body)
        self.admin("POST", ticket + "/reply", 201, actor=self.member, json=reply)
        self.change("support", "analyst", "transfer")
        self.change("support", None, "departure", 409)
        self.check_access("analyst")
        self.admin("GET", ticket, 403, actor=self.member)
        self.admin("POST", ticket + "/reply", 403, actor=self.member, json=reply)
        self.change("analyst", "owner", "correction")
        self.check_access("owner")
        self.change("owner", None, "departure")
        self.check_access(None)

        own = self.client.patch(f"/api/admin/users/{self.owner_id}/role", headers=self.owner,
                                json=dict(expected_role="owner", admin_role=None, reason="departure"))
        self.assertIn(own.status_code, (400, 403, 409, 422))
        roles = {row["id"]: row["admin_role"] for row in self.admin("GET", "users")}
        self.assertEqual(roles[self.owner_id], "owner")
        self.assertIsNone(roles[self.uid])
        self.admin("GET", "news/999999", 404)
        self.admin("GET", "audit")
        events = self.audit_pages()

        def recorded(**fields):
            self.assertTrue(any(fields.items() <= event.items() for event in events), fields)

        recorded(action="change_role", actor_id=self.owner_id, actor_role="owner",
                 object_id=self.uid, old_role="support", new_role="analyst",
                 reason="transfer", result="success", status_code=200)
        recorded(action="change_role", actor_id=self.owner_id, object_id=self.uid,
                 old_role="owner", new_role=None, reason="departure", result="success")
        recorded(action="list_users", actor_id=self.uid, actor_role="support",
                 result="denied", status_code=403)
        recorded(action="aggregates", actor_id=self.uid, actor_role="analyst",
                 result="success", status_code=200)
        recorded(action="reply_to_feedback", actor_id=self.uid, result="success", status_code=201)
        recorded(action="get_news", actor_id=self.owner_id, result="error", status_code=404)
        recorded(action="list_audit", actor_id=self.owner_id, result="success")

    def audit_pages(self):
        params = {"limit": 5}
        events = []
        fields = set("id created_at actor_id actor_role action object_type object_id "
                     "reason result status_code old_role new_role".split())
        while True:
            page = self.admin("GET", "audit", params=params)
            self.assertEqual(set(page), {"items", "next_before_id"})
            rows = page["items"]
            self.assertLessEqual(len(rows), params["limit"])
            for row in rows:
                self.assertEqual(set(row), fields)
                for value in self.private:
                    self.assertNotIn(value, str(row))
                if events:
                    self.assertLess(row["id"], events[-1]["id"])
                events.append(row)
            cursor = page["next_before_id"]
            if cursor is None:
                break
            self.assertEqual(len(rows), params["limit"])
            self.assertEqual(cursor, rows[-1]["id"])
            params["before_id"] = cursor
        self.assertGreater(len(events), params["limit"])
        return events

    def test_owner_operations(self):
        password = secrets.token_urlsafe(16)
        self.private.append(password)
        self.admin("PATCH", f"users/{self.uid}/password", 404, json={"password": password})
        self.admin("GET", "pilot")
        self.admin("GET", "feedback")
        news = dict(header="Обновление каталога", body="Добавили крупы")
        self.private.extend(news.values())
        item = self.admin("POST", "news", 201, json=news)
        path = f"news/{item['id']}"
        self.assertEqual(self.admin("GET", path)["body"], news["body"])
        self.admin("GET", "news")
        self.admin("GET", path + "/seen")
        self.admin("PATCH", path, json=dict(news, body="Добавили гречку"))
        self.admin("DELETE", path, 204)

        category = "Крупы и макароны"
        products = f"/api/groups/{self.group_id}/products"
        unit = next(row["id"] for row in self.client.get("/api/units", headers=self.owner).json()
                    if row["name"] == "г")
        self.client.post(products + "/import", headers=self.owner, json={
            "operation_id": secrets.token_hex(12),
            "items": [dict(name="Гречка", category=category, unit_id=unit,
                           quantity=100, best_before=None)]}).raise_for_status()
        pid = self.client.get(products, headers=self.owner).json()[0]["product_id"]
        categories = self.client.get("/api/categories", headers=self.owner).json()
        cid = next(row["id"] for row in categories if row["name"] == category)
        base = self.admin("POST", "catalog/bases", 201,
                          json=dict(name="Крупа тестовая", category_id=cid))["id"]
        variant = self.admin("POST", f"catalog/bases/{base}/variants", 201,
                             json=dict(name="Ядрица тестовая"))["id"]
        binding = dict(base_product_id=base, variant_id=variant)
        self.admin("PUT", f"products/{pid}/classification", 204, json=binding)
        self.admin("POST", "catalog/aliases", 409, json=dict(binding, name="Крупатест"))
        self.admin("GET", "catalog/aliases")
        self.admin("DELETE", "catalog/aliases/1", 409)
        for operation in ("add", "remove"):
            edit = dict(binding, text="Крупатест", operation=operation)
            proof = self.admin("POST", "products/preview", json=edit)
            self.admin("POST", "products/apply", json=dict(edit=edit, ticket=proof["ticket"]))
        self.audit_pages()


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        AdminRolesTest.client = client
        unittest.main(verbosity=2)
