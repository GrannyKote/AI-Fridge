"""Из backend: PYTHONPATH=. python -B tests/check_receipt_photo_postgres.py.

Нужны pgserver, Pillow, DejaVu Sans Mono, Tesseract с rus + eng, Node 24 и frontend/app/src.
Фото создаётся в памяти, без QR, метаданных и подстановки текста вместо OCR.
"""
import json
import secrets
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
from pathlib import Path
from threading import Barrier

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, select

from check_planning_postgres import temporary_app


def receipt_jpeg():
    paper = Image.new("RGB", (920, 440), "#fffef8")
    draw = ImageDraw.Draw(paper)
    font = ImageFont.truetype("DejaVuSansMono.ttf", 44)
    lines = ("КАССОВЫЙ ЧЕК", "Молоко 900 мл", "2 шт  х 89,90 = 179,80",
             "Рис 0,3 кг 42,00", "ИТОГО 221,80")
    for index, line in enumerate(lines):
        draw.text((60, 36 + 72 * index), line, font=font, fill="#242424")
    stream = BytesIO()
    paper.save(stream, format="JPEG", quality=90)
    return stream.getvalue()


@unittest.skipUnless(__name__ == "__main__", "Только отдельный процесс с временным PostgreSQL")
class ReceiptPhotoTest(unittest.TestCase):
    def get(self, path):
        result = self.client.get(path, headers=self.headers)
        result.raise_for_status()
        return result.json()

    def recognize(self, photo, boxes=False):
        result = self.client.post(self.group + "/recognition/receipt", params={"boxes": boxes}, headers=self.headers,
                                  files={"file": ("photo.jpg", photo, "image/jpeg")})
        self.assertEqual(result.status_code, 200, result.text[:500])
        self.assertIn("no-store", result.headers["cache-control"])
        draft = result.json()
        self.assertEqual((draft["mode"], draft["source"]), ("receipt", "photo"))
        self.assertIsNone(draft["code"])
        self.assertIsNone(draft["receipt"])
        self.assertRegex(draft["operation_id"], r"^receipt_[a-f0-9]{32}$")
        self.assertCountEqual([(r["name"], r["quantity"], r["unit"], r["price"]) for r in draft["items"]],
                              [("Молоко", 1800, "мл", 179.80), ("Рис", 0.3, "кг", 42)], draft["items"])
        return draft

    def test_same_photo_from_pantry_then_checkout(self):
        """Два распознавания одного JPEG, клиентские формы и два реальных маршрута API."""
        account = self.client.post("/api/auth/register", json={
            "login": "dual" + secrets.token_hex(5), "password": secrets.token_urlsafe(18)})
        account.raise_for_status()
        user = account.json()
        self.headers = {"Authorization": "Bearer " + user["token"]}
        self.group = f"/api/groups/{user['groups'][0]['id']}"
        plan = self.client.patch(self.group + "/purchase/plan", headers=self.headers,
                                 json={"plan_date": date.today().isoformat()})
        plan.raise_for_status()
        photo = receipt_jpeg()
        direct, checkout = self.recognize(photo), self.recognize(photo, boxes=True)
        self.assertEqual(direct["operation_id"], checkout["operation_id"])
        # Node только сериализует оба запроса. В него не передаются аккаунт и авторизация.
        result = subprocess.run(["node", "--input-type=module", "-e", """
            import {readFileSync} from 'node:fs'
            import {pantryImport, mergeImport} from './src/lib/importReview.js'
            import {checkoutItem} from './src/lib/checkout.js'
            import {shoppingApi} from './src/api/client.js'
            const {direct, checkout, units, purchaseId, place} = JSON.parse(readFileSync(0,'utf8'))
            const lines = draft => draft.items.map(item => ({
              name:item.name, category:item.name==='Рис' ? 'Крупы и макароны' : 'Молочные',
              quantity:String(item.quantity), unit:item.unit, price:String(item.price),
              target:'extra', checked:true, placeId:String(place), bestBefore:'', unknownExpiry:true
            }))
            const pantry = {...pantryImport(lines(direct),units,direct.operation_id),receipt:true}
            const rows = mergeImport([],lines(checkout),{purchaseId,units,onlyImported:true})
            globalThis.fetch = async (_,options) => {
              process.stdout.write(JSON.stringify([pantry,JSON.parse(options.body)]))
              return new Response(null,{status:204})
            }
            await shoppingApi.checkout(1,rows.map(row=>checkoutItem({...row,unknownExpiry:true})),checkout.operation_id)
        """], cwd=Path(__file__).resolve().parents[2] / "frontend/app", check=True, timeout=20,
            text=True, stdout=subprocess.PIPE, input=json.dumps(dict(
                direct=direct, checkout=checkout, units=self.get("/api/units"),
                purchaseId=plan.json()["id"], place=self.get("/api/places")[0]["id"])))
        pantry, purchase = json.loads(result.stdout)
        self.assertEqual(pantry["operation_id"], purchase["operation_id"])
        self.assertEqual(len(purchase["items"]), 2)
        self.assertEqual(self.client.post(self.group + "/products/import", headers=self.headers,
                                          json=pantry).json(), {"added": 2, "replayed": False})
        paths = ["/products", "/stock-actions", "/purchases", "/purchase/status"]
        before = [self.get(self.group + path) for path in paths]
        self.assertEqual(len(before[0]), 2)
        rejected = self.client.post(self.group + "/purchase/checkout", headers=self.headers, json=purchase)
        self.assertEqual(rejected.status_code, 409)
        self.assertIn("чек", rejected.json()["detail"].lower())
        self.assertEqual([self.get(self.group + path) for path in paths], before)

    def test_photo_preview_confirm_and_repeat(self):
        from app.database import SessionLocal
        from app.models import PantryImport, UserGroupProduct

        response = self.client.post("/api/auth/register", json={
            "login": "photo" + secrets.token_hex(5), "password": secrets.token_urlsafe(18)})
        response.raise_for_status()
        user = response.json()
        self.headers = {"Authorization": "Bearer " + user["token"]}
        group_id = user["groups"][0]["id"]
        self.group = f"/api/groups/{group_id}"
        products = self.group + "/products"
        actions = self.group + "/stock-actions"
        units = {row["name"]: row["id"] for row in self.get("/api/units")}
        categories = {"Молоко": "Молочные", "Рис": "Крупы и макароны"}

        def counts():
            with SessionLocal() as db:
                return (db.scalar(select(func.count()).select_from(PantryImport).where(
                            PantryImport.group_id == group_id)),
                        db.scalar(select(func.count()).select_from(UserGroupProduct).where(
                            UserGroupProduct.id_user_group == group_id)))

        def post(preview, **options):
            items = [dict(name=r["name"], category=categories[r["name"]], quantity=r["quantity"],
                          unit_id=units[r["unit"]], price=r["price"], best_before=None)
                     for r in preview["items"]]
            return self.client.post(products + "/import", headers=self.headers, json={
                "operation_id": preview["operation_id"], "items": items, "receipt": True, **options})

        def confirm(preview, replayed):
            result = post(preview)
            self.assertEqual(result.status_code, 200, result.text[:500])
            self.assertEqual(result.json(), dict(added=2, replayed=replayed))

        photo = receipt_jpeg()
        draft = self.recognize(photo)
        self.assertEqual(counts(), (0, 0))
        self.assertEqual(self.get(products), [])
        self.assertEqual(self.get(actions), [])

        confirm(draft, False)
        saved = self.get(products)
        movements = self.get(actions)
        self.assertEqual(counts(), (1, 2))
        self.assertEqual(len(movements), 1)
        self.assertEqual(len(movements[0]["lines"]), 2)
        self.assertTrue(all(line["receipt"] for line in movements[0]["lines"]))
        self.assertCountEqual([(r["name"], r["remaining"], r["unit"], r["price"]) for r in saved],
                              [("Молоко", 1800, "мл", 179.80), ("Рис", 0.3, "кг", 42)])

        repeated = self.recognize(photo, boxes=True)
        self.assertFalse(any("boxes" in line for line in draft["items"]))
        self.assertTrue(any(line.get("boxes") for line in repeated["items"]))
        self.assertNotIn("lines", repeated)
        self.assertEqual(repeated["operation_id"], draft["operation_id"])
        confirm(repeated, True)
        self.assertEqual(counts(), (1, 2))
        self.assertEqual(self.get(products), saved)
        self.assertEqual(self.get(actions), movements)
        undo = actions + "/" + str(movements[0]["id"]) + "/undo"
        self.client.post(undo, headers=self.headers).raise_for_status()
        self.assertEqual(self.get(products), [])
        self.assertEqual(self.client.post(undo, headers=self.headers).status_code, 409)
        # Тот же файл, тот же ключ: обычная повторная отправка не восстанавливает партии.
        again = self.recognize(photo)
        conflict = post(again)
        self.assertEqual(conflict.status_code, 409)
        original = movements[0]["id"]
        self.assertEqual(conflict.json()["detail"], {"code": "receipt_undone", "action_id": original})
        self.assertEqual(post(again, restore_action_id=original+1).status_code, 409)
        self.assertEqual(post(dict(again, operation_id="receipt_" + secrets.token_hex(16)),
                              restore_action_id=original).status_code, 409)
        self.assertEqual(counts(), (1, 2))
        self.assertEqual(self.get(products), [])

        barrier = Barrier(2)

        def restore(_):
            barrier.wait(timeout=10)
            response = post(again, restore_action_id=original)
            response.raise_for_status()
            return response.json()["replayed"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(restore, range(2))), [True, False])
        confirm(again, True)
        self.assertEqual(counts(), (1, 4))
        self.assertEqual(len(self.get(products)), 2)
        history = self.get(actions)
        self.assertEqual(len(history), 2)
        self.assertTrue(history[1]["undone_at"])
        self.assertIsNone(history[0]["undone_at"])
        second = history[0]["id"]
        self.client.post(f"{actions}/{second}/undo", headers=self.headers).raise_for_status()
        self.assertEqual(post(again, restore_action_id=original).status_code, 409)
        self.assertEqual(self.get(products), [])
        self.assertEqual(post(again, restore_action_id=second).json(), dict(added=2, replayed=False))
        action = self.get(actions)[0]
        lot = action["lines"][-1]["lot"]
        self.client.post(f"{products}/{lot}/consumption", headers=self.headers,
                         json={"quantity": 0.1}).raise_for_status()
        before = self.get(products)
        self.assertEqual(self.client.post(f"{actions}/{action['id']}/undo", headers=self.headers).status_code, 409)
        self.assertEqual(self.get(products), before)
        self.assertEqual(len(before), 2)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        ReceiptPhotoTest.client = client
        unittest.main(verbosity=2)
