"""Owner recruitment, CLI interoperability and participant rights on disposable PG."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import select

from check_admin_analytics_postgres import AnalyticsTest as Actors
from check_planning_postgres import PlanningTest as Profiles, TestClient, temporary_app


class Recruitment(unittest.TestCase):
    actor = Actors.actor
    register = Profiles.register
    path = "/api/admin/pilot/"

    def test_rehearsal(self):
        from app.config import settings
        from app.database import SessionLocal
        from app.models import AdminAudit, UserGroup
        from app.pilot_models import Enrollment
        from app.services import pilot
        from assign_pilot import assign

        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))
        self.enterContext(patch.multiple(settings, pilot_enabled=True, pilot_build="test",
                                         pilot_wave="dry_run", pilot_version="v1", pilot_terms="Тест"))
        c = self.client
        url = self.path + "status"
        owner = self.actor("owner")
        self.assertEqual(c.get(url).status_code, 401)
        for role in (None, "analyst", "operator", "editor", "support"):
            actor = self.actor(role)
            self.assertEqual(c.get(url, headers=actor).status_code, 403)
            self.assertEqual(c.post(self.path + "plan", headers=actor,
                                    json=dict(revision="0" * 64, target_n=1)).status_code, 403)

        def status():
            response = c.get(url, headers=owner).raise_for_status()
            self.assertEqual(response.headers["cache-control"], "no-store")
            return response.json()

        def post(action, state, **kwargs):
            return c.post(self.path + action, headers=owner,
                          json=dict(revision=state["revision"], **kwargs))

        def race(action, state, params):
            barrier = Barrier(2, timeout=10)

            def attempt(payload):
                barrier.wait()
                return post(action, state, **payload).status_code

            with ThreadPoolExecutor(2) as pool:
                self.assertCountEqual(pool.map(attempt, params), [200, 409])

        with patch.object(settings, "pilot_enabled", False):
            self.assertIsNone(status()["current"])
            self.assertEqual(post("plan", status(), target_n=2).status_code, 409)
        with patch.multiple(settings, pilot_wave="main", pilot_live_approved=True), \
                patch("app.services.pilot_documents.live_ready", return_value=True):
            live = status()
            self.assertEqual(live["current"]["wave"], "main")
            self.assertFalse(live["writable"])
            self.assertEqual(post("plan", live, target_n=2).status_code, 409)

        before = status()
        self.assertIsNone(before["plan"])
        for n in (False, 0, 10001, "3"):
            self.assertEqual(post("plan", before, target_n=n).status_code, 422)
        race("plan", before, [dict(target_n=2)] * 2)
        state = status()
        self.assertEqual(post("plan", state, target_n=3).status_code, 409)
        first, participant = self.register("firstcandidate")
        second, _ = self.register("secondcandidate")
        third, _ = self.register("thirdcandidate")
        self.assertEqual(post("check", state, group_id=first).json(), dict(eligible=True, reason=None))
        self.assertFalse(post("check", state, group_id=2147483647).json()["eligible"])
        for bad in ({}, dict(confirm_screening=False), dict(confirm_screening=1)):
            self.assertEqual(post("assign", state, group_id=first, **bad).status_code, 422)
        with SessionLocal() as db:
            self.assertEqual(db.get(UserGroup, first).access_source, "DIRECT")
        state = post("assign", state, group_id=first, confirm_screening=True).raise_for_status().json()
        self.assertEqual(state["plan"]["assigned"], 1)
        self.assertFalse(post("check", state, group_id=first).json()["eligible"])
        paused = post("pause", state).raise_for_status().json()
        self.assertTrue(paused["plan"]["paused"])
        self.assertEqual(post("assign", paused, group_id=second, confirm_screening=True).status_code, 409)
        with SessionLocal() as db:
            self.assertIsNone(db.get(Enrollment, first))
            self.assertIsNone(db.get(UserGroup, first).trial_start_at)
            with self.assertRaisesRegex(ValueError, "приостановлен"):
                assign(db, second, wave="dry_run", build="test", now=pilot.now(), apply=True)
        family = f"/api/groups/{first}/pilot"
        invite = c.get(family, headers=participant).raise_for_status().json()
        self.assertEqual(invite["state"], "invited")
        consent = dict(accepted=True, eligible=True, research=True, optional=[],
                       version="v1", terms_digest=invite["terms_digest"])
        for action, body, expected in (("consent", consent, "consented"), ("start", {}, "active"),
                                       ("withdraw", {}, "withdrawn")):
            response = c.post(family + "/" + action, headers=participant, json=body).raise_for_status()
            self.assertEqual(response.json()["state"], expected)
        resumed = post("resume", paused).raise_for_status().json()
        self.assertEqual(resumed["plan"]["assigned"], 1)
        self.assertEqual(post("pause", state).status_code, 409)
        with patch.object(settings, "pilot_terms", "Другие условия"):
            self.assertFalse(status()["writable"])
            self.assertEqual(post("check", resumed, group_id=second).status_code, 409)
        race("assign", resumed, [dict(group_id=i, confirm_screening=True) for i in (second, third)])
        self.assertEqual(status()["plan"], dict(assigned=2, target_n=2, paused=False))
        with SessionLocal() as db:
            with self.assertRaisesRegex(ValueError, "Лимит"):
                assign(db, third, wave="dry_run", build="test", now=pilot.now(), apply=True)
            events = db.scalars(select(AdminAudit).where(AdminAudit.action == "admin_pilot_assign")).all()
            self.assertCountEqual([e.object_id for e in events if e.result == "success"],
                                  [first, next(i for i in (second, third)
                                               if db.get(UserGroup, i).access_source == "RESEARCH")])
            self.assertTrue(any(e.status_code == 409 for e in events))


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        Recruitment.client = client
        unittest.main(defaultTest="Recruitment", verbosity=2)
