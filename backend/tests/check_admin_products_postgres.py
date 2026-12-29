"""ADM-06: редактор и отмена на временном PostgreSQL, без внешнего сервера."""
from concurrent.futures import ThreadPoolExecutor
import secrets
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from check_planning_postgres import temporary_app

ROOT = "/api/admin/products"


class AdminProductsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.database import SessionLocal
        from app.models import Product, ProductCategory, User

        for role in ("editor", "owner", "support", "analyst", "operator", "member"):
            name = role + secrets.token_hex(4)
            account = cls.client.post("/api/auth/register", json=dict(
                login=name, password=secrets.token_urlsafe(18))).raise_for_status().json()
            setattr(cls, role, {"Authorization": "Bearer " + account["token"]})
            with SessionLocal.begin() as db:
                if role != "member":
                    db.execute(update(User).where(User.login == name).values(is_admin=True, admin_role=role))
                else:
                    db.add(Product(name="Частнаястрока", id_user_created=account["id"],
                                   id_product_category=db.scalar(select(ProductCategory.id).limit(1))))
        bases = cls.client.get(ROOT, headers=cls.editor, params={"q": "мол"}).raise_for_status().json()["bases"]
        cls.milk = next(b for b in bases if b["name"] == "Молоко")
        cls.variant = next(v["id"] for v in cls.milk["variants"] if v["name"] == "Молоко 2,5%")

    def post(self, path, body=None, status=200, actor=None):
        response = self.client.post(ROOT + path, headers=actor or self.editor, json=body)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def edit(self, text):
        return dict(text=text, operation="add", base_product_id=self.milk["id"], variant_id=self.variant)

    def test_access_and_examples(self):
        for actor in (self.member, self.support, self.analyst, self.operator):
            self.assertEqual(self.client.get(ROOT, headers=actor).status_code, 403)
            self.post("/preview", self.edit("Мол."), 403, actor)
        self.assertEqual(self.client.get("/api/admin/catalog/aliases", headers=self.editor).status_code, 403)
        found = self.client.get(ROOT, headers=self.editor, params={"q": "Частнаястрока"}).json()
        self.assertEqual(found["products"], [])
        unknown = self.post("/inspect", {"text": "Мол. паст. 2,5% 2 × 0,5 л"})
        self.assertEqual(unknown["status"], "unknown")
        result = self.post("/inspect", {"text": "Молоко паст. 2,5% 2 × 0,5 л"})
        self.assertEqual(result["status"], "suggested")
        self.assertEqual(result["candidates"][0]["variant_id"], self.variant)
        self.assertEqual(result["amount"]["base_unit"], "мл")
        self.assertEqual(float(result["amount"]["quantity"]), 1000)
        self.assertTrue(result["stem_aliases"])
        self.post("/inspect", {"text": "Мол.", "group_id": 1}, 422)
        self.post("/inspect", {"text": "Чек 123456789"}, 422)
        self.post("/preview", self.edit("Мол. 3,2%"), 422)

    def test_preview_apply_and_undo(self):
        from app.database import SessionLocal
        from app.models import AdminAudit

        edit = self.edit("Мол. пробное 2,5% 950 мл")
        sample = dict(text=edit["text"])
        preview = self.post("/preview", edit)
        self.assertEqual(preview["before"]["status"], "unknown")
        self.assertEqual(preview["after"]["status"], "suggested")
        self.assertEqual(self.post("/inspect", sample)["aliases"], [])
        body = dict(edit=edit, ticket=preview["ticket"])
        self.post("/apply", dict(edit=edit), 422)
        self.post("/apply", body, 409, self.owner)
        self.post("/apply", dict(body, edit=self.edit("Другое название")), 409)
        self.assertEqual(self.post("/inspect", sample)["aliases"], [])
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(lambda _: self.client.post(ROOT + "/apply", headers=self.editor,
                                                             json=body).status_code, range(2)))
        self.assertCountEqual(codes, [200, 409])
        result = self.post("/inspect", sample)
        self.assertEqual(result["candidates"][0]["variant_id"], self.variant)
        path = "/changes/" + str(result["undo_id"])
        undo = self.post(path + "/preview")
        self.assertEqual(undo["after"]["status"], "unknown")
        self.assertTrue(self.post("/inspect", sample)["aliases"])
        self.post(path + "/undo", dict(ticket=undo["ticket"]))
        self.assertEqual(self.post("/inspect", sample)["aliases"], [])
        self.post(path + "/undo", dict(ticket=undo["ticket"]), 409)
        self.post("/apply", body, 409)
        with SessionLocal() as db:
            event = db.scalar(select(AdminAudit).where(AdminAudit.action == "apply_alias_change",
                                                       AdminAudit.result == "success",
                                                       AdminAudit.object_id == result["undo_id"]))
            self.assertEqual(event.actor_role, "editor")

    def test_conflicting_changes_and_restore_removed_alias(self):
        edit = self.edit("Условное молоко")
        other = dict(edit, variant_id=None)
        other_ticket = self.post("/preview", other)["ticket"]
        saved = self.post("/apply", dict(edit=edit, ticket=self.post("/preview", edit)["ticket"]))
        self.post("/apply", dict(edit=other, ticket=other_ticket), 409)
        path = "/changes/" + str(saved["id"])
        stale = self.post(path + "/preview")
        remove = dict(edit, operation="remove")
        deleted = self.post("/apply", dict(edit=remove, ticket=self.post("/preview", remove)["ticket"]))
        self.post(path + "/undo", dict(ticket=stale["ticket"]), 409)
        restore = "/changes/" + str(deleted["id"])
        self.post(restore + "/undo", dict(ticket=self.post(restore + "/preview")["ticket"]))
        self.post(path + "/undo", dict(ticket=stale["ticket"]), 409)
        self.assertEqual(self.post("/inspect", dict(text=edit["text"]))["aliases"][0]["variant_id"], self.variant)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        AdminProductsTest.client = client
        unittest.main()
