import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.dependencies import require_group_member
from app.routers.recognition import router


class Hints(unittest.TestCase):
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
                else:
                    self.assertNotIn("base_names", result.json())
                    self.assertNotIn("suggested_name", item)
