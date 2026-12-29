"""ADM-05. From backend: PYTHONPATH=. python tests/check_admin_health_postgres.py."""
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select

from check_planning_postgres import temporary_app


class HealthTest(unittest.TestCase):
    path = "/api/admin/health"

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, PD_HEALTH_DIR=str(self.root)))

    def account(self, role):
        from app.database import SessionLocal
        from app.models import User
        data = self.client.post("/api/auth/register", json={
            "login": "health" + secrets.token_hex(5), "password": secrets.token_urlsafe(20),
        }).raise_for_status().json()
        if role:
            with SessionLocal.begin() as db:
                user = db.get(User, data["id"])
                user.is_admin, user.admin_role = True, role
        return {"Authorization": "Bearer " + data["token"]}

    def test_access_and_audit(self):
        from app.database import SessionLocal
        from app.models import AdminAudit
        self.assertEqual(self.client.get(self.path).status_code, 401)
        for role, status in [(None, 403), ("support", 403), ("analyst", 403),
                             ("operator", 200), ("owner", 200)]:
            response = self.client.get(self.path, headers=self.account(role))
            self.assertEqual(response.status_code, status)
            with SessionLocal() as db:
                event = db.scalar(select(AdminAudit).where(
                    AdminAudit.action == "service_health").order_by(AdminAudit.id.desc()).limit(1))
                self.assertEqual((event.object_type, event.status_code, event.actor_role),
                                 ("health", status, role))
            if status == 200:
                self.assertEqual(response.headers["cache-control"], "no-store")
                data = response.json()
                self.assertEqual(data["api"], "ok")
                self.assertEqual(set(data), {"api", "checked_at", "backup", "restore", "push",
                    "push_enabled", "push_send_enabled", "errors", "errors_since", "receipts"})
                self.assertEqual(set(data["receipts"]), {"photo", "pdf", "since"})
                self.assertTrue(all(data[key] is None for key in ("backup", "restore", "push")))

    def test_receipts(self):
        from tools.pilot_health import publish
        actor = self.account("operator")
        publish("backup", True)
        publish("restore", False)
        with self.assertRaises(ValueError):
            publish("push", None, dict(dry_run=True, accepted=0, failed=0, removed=0))
        publish("push", None, dict(dry_run=False, accepted=3, failed=1, removed=0,
                                    endpoint="not-public"))
        response = self.client.get(self.path, headers=actor).raise_for_status()
        self.assertNotIn("not-public", response.text)
        self.assertNotIn(str(self.root), response.text)
        data = response.json()
        self.assertEqual(data["backup"]["status"], "ok")
        self.assertEqual(data["restore"]["status"], "failed")
        self.assertEqual(data["push"]["accepted"], 3)
        self.assertEqual(data["push"]["status"], "failed")
        backup = self.root / "backup.json"
        backup.rename(self.root / "actual")
        backup.symlink_to(self.root / "actual")
        (self.root / "restore.json").write_text('{"job":"restore","status":"ok","at":"secret"}')
        (self.root / "push.json").write_bytes(b"x" * 513)
        data = self.client.get(self.path, headers=actor).raise_for_status().json()
        self.assertTrue(all(data[key] is None for key in ("backup", "restore", "push")))

    def test_errors(self):
        from app.error_monitor import Alerts, ENDPOINT
        alerts = Alerts(clock=lambda: 10)
        with patch("app.error_monitor.LOG.error") as log:
            alerts.notify("render")
            alerts.notify("render")
            alerts.notify("not-public")
            log.assert_called_once()
            self.assertEqual(alerts.snapshot()["errors"]["render"], 2)
            alerts.counts["render"] = 999999
            alerts.notify("render")
            self.assertEqual(alerts.snapshot()["errors"]["render"], 999999)
        actor = self.account("operator")
        before = self.client.get(self.path, headers=actor).raise_for_status().json()["errors"]
        self.assertEqual(set(before), {"runtime", "render", "rejection", "exception", "http_5xx"})
        self.assertEqual(self.client.post(ENDPOINT, headers={
            "sec-fetch-site": "same-origin", "x-pd-error": "runtime"}).status_code, 204)
        after = self.client.get(self.path, headers=actor).raise_for_status().json()["errors"]
        self.assertEqual(after["runtime"], before["runtime"] + 1)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        HealthTest.client = client
        unittest.main(verbosity=2)
