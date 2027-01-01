"""Owner receipt visibility, write protection and version conflicts on synthetic profiles."""
import os
import secrets
import unittest
from unittest.mock import patch

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from check_admin_analytics_postgres import AnalyticsTest as Actors
from check_planning_postgres import PlanningTest as Profiles, TestClient, temporary_app


class Receipts(unittest.TestCase):
    actor = Actors.actor
    register = Profiles.register

    def setUp(self):
        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))
        self.enterContext(patch.multiple(settings, pilot_enabled=True, pilot_wave="dry_run",
            pilot_version=secrets.token_hex(5), pilot_terms="Закрытое приглашение", pilot_build="test"))
        self.owner = self.actor("owner")

    def setup_group(self):
        gid, auth = self.register("proof" + secrets.token_hex(5))
        with SessionLocal.begin() as db:
            assign(db, gid, wave="dry_run", build="test", now=pilot.now(), apply=True)
        path = f"/api/groups/{gid}/pilot"
        invite = self.client.get(path, headers=auth).raise_for_status().json()
        body = dict(eligible=True, accepted=True, research=True, optional=["V1"],
                    version=invite["version"], terms_digest=invite["terms_digest"])
        return gid, auth, path, body

    def test_owner_audit_and_no_third_party_access(self):
        gid, auth, path, body = self.setup_group()
        url = f"/api/admin/pilot/receipts/{gid}"
        c = self.client
        self.assertEqual(c.get(url, headers=self.owner).json(), {"documents": [], "history": []})
        status = c.post(path + "/consent", headers=auth, json=body).raise_for_status().json()
        self.assertEqual(c.get(url).status_code, 401)
        for role in ("support", "operator", "editor", "analyst", None):
            self.assertEqual(c.get(url, headers=self.actor(role)).status_code, 403)
        self.assertEqual(c.get(url, headers=auth).status_code, 403)
        self.assertEqual(c.get(path, headers=self.owner).status_code, 403)
        self.assertEqual(c.get(url + "00000000000000", headers=self.owner).status_code, 422)
        response = c.get(url, headers=self.owner).raise_for_status()
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), {k:status[k] for k in ("history", "documents")})
        with SessionLocal() as db:
            attempts = db.scalars(select(AdminAudit).where(AdminAudit.action == "admin_pilot_receipts",
                                   AdminAudit.object_id == gid)).all()
            self.assertEqual(sum(a.result == "success" for a in attempts), 2)
            self.assertEqual(sum(a.result == "denied" for a in attempts), 6)
        c.post(path + "/withdraw", headers=auth, json={}).raise_for_status()
        history = c.get(url, headers=self.owner).json()["history"]
        self.assertCountEqual([e["code"] for e in history if e["decision"] == "withdrawn"],
                              ["research", "participation", "V1"])

    def test_frozen_package_and_rehearsal_only(self):
        gid, auth, path, body = self.setup_group()
        c = self.client
        c.post(path + "/consent", headers=auth, json=body).raise_for_status()
        with patch.object(settings, "pilot_terms", "Изменение без новой версии"):
            _, other, url, changed = self.setup_group()
            self.assertNotEqual(changed["terms_digest"], body["terms_digest"])
            self.assertEqual(c.post(url + "/consent", headers=other, json=changed).status_code, 409)
            self.assertEqual(c.get(url, headers=other).json()["history"], [])
            self.assertEqual(c.post(path + "/start", headers=auth, json={}).status_code, 409)
            self.assertEqual(c.post(path + "/revoke", headers=auth, json={"code":"V1"}).status_code, 200)
        with patch.multiple(settings, pilot_live_approved=True, pilot_wave="main"):
            self.assertFalse(pilot.pilot_enabled())
        for stmt in (update(PilotDecision).where(PilotDecision.group_id == gid).values(at=pilot.now()),
                     update(DocumentSet).where(DocumentSet.digest == body["terms_digest"]).values(documents=[])):
            with self.assertRaises(DBAPIError), SessionLocal.begin() as db:
                db.execute(stmt)
        self.assertEqual(len(c.get(path, headers=auth).json()["history"]), 9)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        from app.config import settings
        from app.database import SessionLocal
        from app.models import AdminAudit
        from app.pilot_models import PilotDecision, DocumentSet
        from app.services import pilot
        from assign_pilot import assign
        Receipts.client = client
        unittest.main(defaultTest="Receipts", verbosity=2)
