import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.dependencies import require_group_member
from app.routers.recognition import router


class Hints(unittest.TestCase):
    def test_context_option_is_advisory_and_only_for_receipts(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_group_member] = lambda: True
        with TestClient(app) as client:
            for name, expected in (("Молоко Простоквашино 2,5%", ["Молоко"]),
                                   ("Молоко соевое 2,5%", []), ("Сырный продукт", [])):
                raw = name+" 900 мл 99,00"
                row, = client.post("/api/groups/1/recognition/receipt", data={"text":raw}).json()["items"]
                self.assertEqual(row.get("suggested_names", []), expected)
                self.assertEqual((row["raw"], row["name"]), (raw, name.capitalize()))
                self.assertEqual((row["price"], row["quantity"], row["unit"]), (99, 900, "мл"))

    def test_receipt_choices_need_consent(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_group_member] = lambda: True
        with TestClient(app) as client:
            for mode in ("receipt", "product"):
                raw = "Басмати 1 кг" + (" 150,00" if mode == "receipt" else "")
                item, = client.post("/api/groups/1/recognition/"+mode, data={"text": raw}).json()["items"]
                self.assertEqual((item["name"], item["raw"]), ("Басмати", raw))
                self.assertEqual(item.get("suggested_names", []),
                                 ["Рис басмати", "Рис"] if mode == "receipt" else [])

    def test_only_receipt_keeps_both_names(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_group_member] = lambda: True
        with TestClient(app) as client:
            for mode in ("receipt", "product"):
                result = client.post("/api/groups/1/recognition/"+mode,
                                     data={"text": "Филе куриное 1 кг 300,00"})
                self.assertEqual(result.status_code, 200)
                item = result.json()["items"][0]
                self.assertIn("Филе куриное", item["raw"])
                if mode == "receipt":
                    names = result.json()["base_names"]
                    self.assertEqual(len(names), 263)
                    self.assertEqual(names, sorted(set(names)))
                    self.assertIn("Куриное филе", names)
                    self.assertNotIn("Филе куриное", names)
                    self.assertEqual(item["name"], "Филе куриное")
                    self.assertEqual(item["suggested_name"], "Куриное филе")
                    self.assertNotIn(item["suggested_name"], item.get("suggested_names", []))
                else:
                    self.assertNotIn("base_names", result.json())
                    self.assertNotIn("suggested_name", item)
