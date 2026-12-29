from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.dependencies import require_group_member
from app.routers.recognition import router
from app.services.receipt_metrics import ReceiptMetrics
from app.services.recognition import Unreadable


class ReceiptMetricsTest(TestCase):
    def test_fixed_counters_atomic_and_detached(self):
        m = ReceiptMetrics()
        draft = dict(items=[dict(name="PRIVATE", unit="кг", quantity=1, price=.1), dict(price=.2)],
                     receipt_total=.3, operation_id="SECRET")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: m.record("pdf", draft), range(80)))
        m.record("photo", None)
        m.record("photo", dict(items=[dict(price=None)], receipt_total=0))
        m.record("photo", dict(items=[dict(price=20)], receipt_total=10))
        m.record("unknown", draft)
        data = m.snapshot()
        self.assertEqual(data["pdf"], dict(attempts=80, drafts=80, failed=0, rows=160,
                                           complete=80, comparable=80, balanced=80))
        self.assertEqual(data["photo"], dict(attempts=3, drafts=2, failed=1, rows=2,
                                             complete=0, comparable=1, balanced=0))
        self.assertNotRegex(str(data), "PRIVATE|SECRET|unknown")
        data["pdf"]["rows"] = 1
        self.assertEqual(m.snapshot()["pdf"]["rows"], 160)

    def test_only_accepted_receipt_uploads_count(self):
        app = FastAPI()
        app.include_router(router)
        route = "/api/groups/1/recognition/receipt"
        m = ReceiptMetrics()
        with TestClient(app) as client, patch("app.routers.recognition.metrics", m):
            files = {"file": ("private.jpg", b"fixture", "image/jpeg")}
            self.assertEqual(client.post(route, files=files).status_code, 401)
            app.dependency_overrides[require_group_member] = lambda: True
            client.post(route, data={"text":"Сыр 1 кг 100,00"})
            with patch("app.routers.recognition.read_image", return_value="Рис 1 кг 80,00\nИТОГО 80,00"):
                self.assertEqual(client.post(route, files=files).status_code, 200)
            with patch("app.routers.recognition.read_pdf", side_effect=Unreadable("Ошибка")):
                self.assertEqual(client.post(route, files={"file": ("x.pdf", b"%PDF-")}).status_code, 422)
        self.assertEqual(m.snapshot()["photo"]["attempts"], 1)
        self.assertEqual(m.snapshot()["photo"]["balanced"], 1)
        self.assertEqual(m.snapshot()["pdf"]["failed"], 1)
