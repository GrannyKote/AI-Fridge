import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.dependencies import require_group_member
from app.routers.recognition import router


class ReceiptPdfRoute(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.dependency_overrides[require_group_member] = lambda: True
        self.client = self.enterContext(TestClient(self.app))
        self.decode = self.enterContext(patch("app.routers.recognition.read_pdf",
                                             return_value="Рис 0,3 кг 42,00\nИТОГО 42,00"))

    def post(self, mode="receipt", data=b"%PDF-fixture", mime="application/pdf"):
        return self.client.post("/api/groups/1/recognition/"+mode,
                                files={"file": ("private.pdf", data, mime)})

    def test_pdf_preview_same_bytes_same_operation(self):
        first = self.post()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.headers["cache-control"], "no-store")
        self.assertEqual(first.json()["source"], "pdf")
        self.assertEqual(first.json()["receipt_total"], 42)
        self.assertEqual(first.json()["items"][0]["quantity"], .3)
        self.assertEqual(self.post(mime="application/octet-stream").json()["operation_id"],
                         first.json()["operation_id"])
        self.assertNotIn("private.pdf", first.text)

    def test_invalid_or_wrong_mode_never_decoded(self):
        for mode in ("qr", "product", "barcode", "expiry", "appearance"):
            self.assertEqual(self.post(mode).status_code, 415)
        self.assertEqual(self.post(data=b"not PDF").status_code, 415)
        self.app.dependency_overrides.clear()
        self.assertEqual(self.post().status_code, 401)
        self.decode.assert_not_called()
