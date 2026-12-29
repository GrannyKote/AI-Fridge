"""ADM-07. Из backend: PYTHONPATH=. python tests/check_admin_dishes_postgres.py."""
import base64
from datetime import date, timedelta
from io import BytesIO
import secrets
import unittest

from fastapi.testclient import TestClient
from alembic import command
from alembic.config import Config
from PIL import Image
from sqlalchemy import update

from check_planning_postgres import temporary_app


def jpeg(width=20):
    output = BytesIO()
    Image.new("RGB", (width, 12), "green").save(output, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue() + b"trailer").decode()


class DishesTest(unittest.TestCase):
    def register(self, role=None):
        from app.database import SessionLocal
        from app.models import User

        login = "kitchen" + secrets.token_hex(4)
        result = self.client.post("/api/auth/register", json={
            "login": login, "password": secrets.token_urlsafe(16)})
        result.raise_for_status()
        if role:
            with SessionLocal.begin() as db:
                db.execute(update(User).where(User.login == login).values(is_admin=True, admin_role=role))
        return {"Authorization": "Bearer " + result.json()["token"]}, result.json()["groups"][0]["id"]

    def setUp(self):
        self.editor, _ = self.register("editor")
        self.family, group = self.register()
        self.meals = f"/api/groups/{group}/meals"
        self.base = "/api/admin/dishes"

    def admin(self, path="", method="GET", body=None, status=200):
        result = self.client.request(method, self.base + path, headers=self.editor, json=body)
        self.assertEqual(result.status_code, status, (method, path, result.text[:300]))
        return result.json()

    def catalog(self):
        result = self.client.get(self.meals + "/catalog", headers=self.family)
        result.raise_for_status()
        return {row["id"]: row for row in result.json()}

    def move(self, row, action, status=200):
        return self.admin(f"/{row['id']}/{action}", "POST", dict(revision=row["revision"]), status)

    def save(self, row, recipe, status=200):
        return self.admin(f"/{row['id']}", "PUT", dict(revision=row["revision"], recipe=recipe), status)

    def test_publication_preserves_snapshots(self):
        self.assertEqual(self.client.get(self.base, headers=self.family).status_code, 403)
        owner, _ = self.register("owner")
        self.assertEqual(self.client.get(self.base, headers=owner).status_code, 200)
        items = self.admin()["items"]
        self.assertGreaterEqual(len(items), 500)
        self.assertEqual([r["name"].lower().replace("ё", "е") for r in items],
                         sorted(r["name"].lower().replace("ё", "е") for r in items))
        original = self.admin("/1")
        before = self.catalog()[1]
        self.assertIsInstance(before["ingredients"][0]["amount"], (float, int))
        planned = self.client.post(self.meals, headers=self.family, json={
            "name": "Личная каша", "planned_at": "2026-10-20T10:00", "portions": 2,
            "template_id": 1, "ingredients": before["ingredients"], "save_recipe": True})
        planned.raise_for_status()
        self.assertNotIn("Личная каша", str(self.admin()))
        recipe = dict(original["recipe"], name="Рис с проверенной порцией", base_portions=3,
                      ingredients=[dict(name="Рис", unit="г", amount=120.5)], photo=jpeg(),
                      allergens=["кунжут"], nutrition_source="Технологическая карта 45",
                      per_portion=dict(kcal=180, protein=5, fat=2.5, carbs=32))
        draft = self.save(original, recipe)
        self.assertEqual(draft["stage"], "draft")
        self.assertEqual(draft["version"], 2)
        self.assertFalse(base64.b64decode(draft["recipe"]["photo"].split(",")[1]).endswith(b"trailer"))
        self.save(original, recipe, 409)
        self.move(draft, "publish", 409)
        self.move(draft, "review", 422)
        draft = self.save(draft, dict(recipe, yield_g=510))
        review = self.move(draft, "review")
        self.save(review, recipe, 409)
        self.assertEqual(before, self.catalog()[1])
        photo = self.meals + "/catalog/1/2/photo"
        self.assertEqual(self.client.get(photo, headers=self.family).status_code, 404)
        returned = self.move(review, "return")
        self.assertEqual(returned["stage"], "draft")
        published = self.move(self.move(returned, "review"), "publish")
        self.assertEqual(published["published"], 2)
        self.move(published, "publish", 409)
        after = self.catalog()[1]
        self.assertEqual(after["yield_g"], 510)
        self.assertEqual(after["base_portions"], 3)
        self.assertEqual(after["ingredients"], recipe["ingredients"])
        self.assertEqual(after["nutrition"]["per_portion"], recipe["per_portion"])
        self.assertEqual(after["nutrition"]["attribution"], recipe["nutrition_source"])
        self.assertIn("кунжут", after["nutrition"]["allergens"])
        self.assertTrue(after["has_photo"])
        self.assertEqual(self.client.get(photo, headers=self.family).json()["photo"], published["recipe"]["photo"])
        self.assertEqual([v["version"] for v in self.admin("/1/history")], [2, 1])
        self.assertEqual(self.admin("/1/history/1")["recipe"], original["recipe"])
        unchanged = self.client.get(self.meals + "?start=2026-10-20&end=2026-10-20", headers=self.family)
        self.assertEqual(unchanged.json(), [planned.json()])
        saved = self.client.get(self.meals + "/recipes", headers=self.family).json()[0]
        self.assertEqual(saved["ingredients"], before["ingredients"])
        self.assertEqual(saved["name"], "Личная каша")

    def test_protect_drafts_on_downgrade(self):
        recipe = dict(self.admin("/3")["recipe"], name="Только черновик")
        row = self.admin("", "POST", recipe, 201)
        with self.assertRaisesRegex(RuntimeError, "потере версий"):
            command.downgrade(Config("alembic.ini"), "0049")
        self.assertEqual(self.admin(f"/{row['id']}")["recipe"]["name"], recipe["name"])

    def test_create_and_validate(self):
        recipe = dict(self.admin("/2")["recipe"], name="Новая каша с молоком", yield_g=500,
                      ingredients=[dict(name="Молоко", amount=250, unit="г")], allergens=["арахис"])
        for invalid in [dict(photo="https://example.invalid/test.jpg"), dict(photo=jpeg(481)),
                        dict(photo="data:image/jpeg;base64," + "A" * 200001), dict(yield_g=0),
                        dict(base_portions=0), dict(ingredients=[]), dict(ingredients=recipe["ingredients"] * 2),
                        dict(per_portion=dict(kcal=100, protein=2, fat=3, carbs=10), nutrition_source="")]:
            self.admin("", "POST", dict(recipe, **invalid), 422)
        row = self.admin("", "POST", recipe, 201)
        self.assertNotIn(row["id"], self.catalog())
        self.assertCountEqual(row["nutrition"]["allergens"], ["молоко", "арахис"])
        self.move(self.move(row, "review"), "publish")
        self.assertEqual(self.catalog()[row["id"]]["name"], recipe["name"])
        start = str(date.today() + timedelta(days=2))
        week = dict(start=start, action="preview", entries=[
            dict(template_id=row["id"], portions=1, planned_at=start+"T12:00")])
        self.client.post(self.meals + "/week", headers=self.family, json=week).raise_for_status()
        preferences = self.meals.removesuffix("/meals") + "/family/preferences"
        self.client.put(preferences, headers=self.family, json=dict(
            preferences=[], exclusions=[], allergens=["арахис"])).raise_for_status()
        blocked = self.client.post(self.meals + "/week", headers=self.family, json=week)
        self.assertEqual(blocked.status_code, 409)
        self.assertIn("ограничения", blocked.json()["detail"])
        duplicate = self.admin("", "POST", recipe, 201)
        self.move(self.move(duplicate, "review"), "publish", 409)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        DishesTest.client = client
        unittest.main(verbosity=2)
