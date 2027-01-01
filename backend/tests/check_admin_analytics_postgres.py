"""ADM-08. From backend: PYTHONPATH=. python tests/check_admin_analytics_postgres.py."""
from datetime import datetime, timedelta, timezone
import secrets
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from check_planning_postgres import temporary_app


STAMP = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
DAY = timedelta(days=1)


class AnalyticsTest(unittest.TestCase):
    path = "/api/admin/analytics"

    def actor(self, role):
        from app.database import SessionLocal
        from app.models import User
        data = self.client.post("/api/auth/register", json={
            "login": "metrics" + secrets.token_hex(4), "password": secrets.token_urlsafe(18),
        }).raise_for_status().json()
        if role:
            with SessionLocal.begin() as session:
                actor = session.get(User, data["id"])
                actor.is_admin, actor.admin_role = True, role
        return {"Authorization": "Bearer " + data["token"]}

    def family(self, events=(), *, build="release", wave="main", mode="real", source="RESEARCH",
               started=STAMP - 3 * DAY, withdrawn=False, confirmed=True):
        from app.config import settings
        from app.database import SessionLocal
        from app.models import User, UserGroup
        from app.pilot_models import Enrollment, PilotEvent
        from app.services import pilot_documents, pilot_ledger
        with SessionLocal.begin() as session:
            group = UserGroup(name="private-name", data_mode=mode, access_source=source,
                              pilot_withdrawn=withdrawn, pilot_assigned_wave=wave)
            user = User(login="private" + secrets.token_hex(6), password=secrets.token_urlsafe(16))
            session.add_all([group, user])
            session.flush()
            with patch.multiple(settings, pilot_wave=wave, pilot_version="v1", pilot_build=build):
                bundle = pilot_documents.bundle()
            enrollment = Enrollment(user_id=user.id, group_id=group.id, wave=wave, version="v1",
                build=build, terms_digest=bundle["terms_digest"], consent_at=STAMP - 60 * DAY, started_at=started)
            session.add(enrollment)
            if confirmed:
                pilot_ledger.record(session, enrollment, bundle["documents"], set())
            session.flush()
            for i, (kind, at) in enumerate(events):
                session.add(PilotEvent(group_id=group.id, kind=kind, source_id=i, at=at))
            return group.id

    def test_access(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)
        for role in [None, "support", "editor", "operator"]:
            self.assertEqual(self.client.get(self.path, headers=self.actor(role)).status_code, 403)

    def test_aggregate(self):
        from app.database import SessionLocal
        from app.models import UserGroup
        from app.pilot_models import Enrollment
        actor, owner = self.actor("analyst"), self.actor("owner")
        midnight = STAMP.replace(hour=21) - DAY
        minute = timedelta(minutes=1)
        gid = self.family([("plan_created", midnight - minute), ("stock_reviewed", midnight)])
        self.family([("list_approved", STAMP - minute), ("purchase_recorded", STAMP)])
        self.family([("plan_created", STAMP - 7 * DAY)], started=STAMP - 8 * DAY)
        self.family([("plan_created", STAMP - 30 * DAY)], started=STAMP - 31 * DAY)
        self.family([("research_started", STAMP), ("plan_created", STAMP + minute),
                     ("stock_reviewed", STAMP - 4 * DAY)])
        self.family(build="small")
        self.family(started=None)
        self.family(started=STAMP + minute)
        event = [("plan_created", STAMP)]
        self.family(event, wave="dry_run")
        self.family(event, source="DIRECT")
        self.family(event, mode="legacy")
        self.family(event, withdrawn=True)
        self.family(event, confirmed=False)
        for i in range(5):
            self.family([("plan_created", STAMP - 30 * DAY + minute)] +
                        [("stock_reviewed", STAMP - j * DAY) for j in range(i)],
                        build="threshold", started=STAMP - 31 * DAY)
        with patch("app.services.pilot.now", return_value=STAMP):
            response = self.client.get(self.path, headers=actor).raise_for_status()
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertNotIn("private", response.text)
            self.assertNotIn("small", response.text)
            data = response.json()
            self.assertEqual(data["definitions"], "draft")
            self.assertEqual(set(data["unavailable"]), {"ocr_errors", "corrections", "forecast_quality"})
            release, threshold = data["cohorts"]
            dates = [(STAMP.date() - i * DAY).isoformat() for i in reversed(range(31))]
            self.assertEqual(release, dict(wave="main", version="v1", build="release",
                started=5, active_7d=None, active_30d=None, repeat_30d=None,
                daily=[dict(date=date, active=None if i in (23, 29, 30) else 0)
                       for i, date in enumerate(dates)]))
            self.assertEqual(threshold, dict(wave="main", version="v1", build="threshold",
                started=5, active_7d=None, active_30d=5, repeat_30d=None,
                daily=[dict(date=date, active=count) for date, count in
                       zip(dates, [5] + [0]*26 + [None]*4, strict=True)]))
            rows = self.client.get(self.path, headers=owner).raise_for_status().json()["cohorts"]
            self.assertEqual([row["started"] for row in rows], [5, 1, 5])
            self.assertEqual([rows[0][k] for k in ("active_7d", "active_30d", "repeat_30d")], [2, 3, 1])
            self.assertEqual([day["active"] for day in rows[0]["daily"]], [0]*23 + [1] + [0]*5 + [1, 2])
            self.assertEqual([day["active"] for day in rows[1]["daily"]], [0]*31)
            self.assertEqual([day["active"] for day in rows[2]["daily"]], [5] + [0]*26 + [1, 2, 3, 4])
            with SessionLocal.begin() as session:
                session.get(UserGroup, gid).pilot_withdrawn = True
                session.delete(session.get(Enrollment, gid))
            self.assertEqual(self.client.get(self.path, headers=actor).json()["cohorts"], [threshold])
            rows = self.client.get(self.path, headers=owner).json()["cohorts"]
            self.assertEqual((rows[0]["started"], rows[0]["repeat_30d"]), (4, 0))
            self.assertEqual([day["active"] for day in rows[0]["daily"][-2:]], [0, 1])


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        AnalyticsTest.client = client
        unittest.main(verbosity=2)
