"""Run as a standalone process. All profiles, data, flags and consents are synthetic."""
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import select

from check_planning_postgres import temporary_app


class Pilot(unittest.TestCase):
    def account(self):
        account = self.client.post("/api/auth/register", json=dict(
            login="pilot" + secrets.token_hex(5), password=secrets.token_urlsafe(16))).raise_for_status().json()
        return account["groups"][0]["id"], {"Authorization": "Bearer " + account["token"]}

    def setUp(self):
        self.gid, self.auth = self.account()
        self.path = f"/api/groups/{self.gid}"
        self.invite = self.path + "/pilot"
        self.unit = next(u["id"] for u in self.client.get("/api/units").json() if u["name"] == "г")
        self.place = self.client.get("/api/places").json()[0]["id"]
        self.enterContext(patch.multiple(settings, pilot_enabled=True, pilot_wave="dry_run",
            pilot_version="v1", pilot_terms="Тестовые условия", pilot_build="test", pilot_live_approved=False))
        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))

    def get(self, path=None, headers=None):
        result = self.client.get(path or self.invite, headers=headers or self.auth)
        result.raise_for_status()
        return result.json()

    def post(self, suffix, payload, code=200):
        response = self.client.post(self.path + suffix, headers=self.auth, json=payload)
        self.assertEqual(response.status_code, code, (suffix, response.text))
        return response.json() if response.content else None

    def assign(self):
        from assign_pilot import assign
        with SessionLocal() as session:
            assign(session, self.gid, wave=settings.pilot_wave, build=settings.pilot_build, apply=True, now=pilot.now())
            session.commit()
        invitation = self.get()
        self.assertEqual(invitation["state"], "invited")
        return dict(accepted=True, eligible=True, research=True, optional=[],
                    version="v1", terms_digest=invitation["terms_digest"])

    def start(self):
        body = self.assign()
        self.assertEqual(self.post("/pilot/consent", body)["state"], "consented")
        self.assertEqual(self.post("/pilot/consent", body)["state"], "consented")
        active = self.post("/pilot/start", {})
        self.assertEqual(active["state"], "active")
        self.assertEqual(self.post("/pilot/start", {})["started_at"], active["started_at"])
        return active

    def facts(self):
        with SessionLocal() as db:
            return list(db.scalars(select(PilotEvent.kind).where(PilotEvent.group_id == self.gid)))

    def meal(self):
        return self.post("/meals", dict(name="Гарнир", portions=1, base_portions=1,
            planned_at=date.today().isoformat() + "T12:00:00",
            ingredients=[dict(name="Рис", unit="г", amount=100)]), 201)

    def cycle(self, *, check="Рис", approve=True, amount=100, prior=None, cancel=False):
        meal = prior or self.meal()
        self.post("/meals/reviews", dict(name=check, unit="г", state="unknown"), 201)
        line = self.post("/purchases", dict(name="Рис", category="Крупы и макароны",
            unit_id=self.unit, quantity=100, meal_source=dict(ingredient="Рис", unit="г",
                versions={str(meal["id"]): meal["version"]})), 201)
        cycle = self.get(self.path + "/purchase/status")["id"]
        if cancel:
            self.post(f"/meals/{meal['id']}/cancel?version={meal['version']}", {})
        if approve:
            self.post(f"/purchase/{cycle}/approve", dict(pending_ids=[line["id"]]))
        payload = dict(operation_id=secrets.token_hex(16), items=[dict(
            id=line["id"], storage_place_id=self.place, quantity=amount, price=100,
            best_before=(date.today() + timedelta(days=60)).isoformat())])
        for _ in range(2):
            self.post("/purchase/checkout", payload, 204)
        return dict(cycle_id=cycle, new_plan=True, confirmed_main=True, assistance="none"), meal

    def test_access_and_terms(self):
        self.assertEqual(self.get()["state"], "unavailable")
        self.post("/pilot/start", {}, 403)
        self.assertEqual(self.client.get("/api/admin/pilot", headers=self.auth).status_code, 403)
        self.assertEqual(self.client.get(self.invite).status_code, 401)
        other = self.account()[1]
        self.assertEqual(self.client.get(self.invite, headers=other).status_code, 403)
        body = self.assign()
        self.post("/pilot/start", {}, 409)
        for values in (dict(eligible=False), dict(accepted=False), dict(version="old"), dict(terms_digest="a"*64)):
            self.post("/pilot/consent", {**body, **values}, 409)
        self.post("/pilot/consent", {**body, "accepted":1}, 422)
        self.post("/pilot/consent", {**body, "started_at":"2020-01-01"}, 422)
        self.post("/pilot/consent", body)
        self.assertFalse(self.facts())
        with patch.object(settings, "pilot_terms", "Новый текст"):
            self.post("/pilot/start", {}, 409)
        self.assertEqual(self.post("/pilot/withdraw", {})["state"], "withdrawn")
        self.assertFalse(self.facts())

    def test_no_retroactive_history(self):
        self.meal()
        self.assertFalse(self.facts())
        from assign_pilot import assign
        with SessionLocal() as db, self.assertRaises(ValueError):
            assign(db, self.gid, wave="dry_run", build="test", now=pilot.now(), apply=True)

    def test_prepared_food_is_not_a_plan(self):
        self.start()
        self.post("/meals/prepared", dict(name="Суп", total_g=600, serving_g=300,
            best_before=(date.today()+timedelta(days=2)).isoformat()), 201)
        self.assertEqual(self.facts(), ["research_started"])
        self.meal()
        self.assertEqual(self.facts().count("plan_created"), 1)

    def test_rollback_and_paused_capture(self):
        from app.models import Meal
        self.start()
        with SessionLocal() as db:
            db.add(Meal(group_id=self.gid, original={}, current={}, version=1,
                        planned_at=pilot.now().replace(tzinfo=None), cancelled=False))
            db.flush()
            self.assertIsNotNone(db.scalar(select(PilotEvent.id).where(
                PilotEvent.group_id == self.gid, PilotEvent.kind == "plan_created")))
            db.rollback()
        with patch.object(settings, "pilot_enabled", False):
            self.meal()
        with patch.dict(os.environ, APP_BUILD="different"):
            self.meal()
        with patch.object(settings, "pilot_terms", "Другая версия"):
            self.meal()
        self.assertEqual(self.facts(), ["research_started"])

    def test_cancelled_meal_and_reversed_purchase(self):
        self.start()
        invalid, _ = self.cycle(cancel=True)
        self.post("/pilot/confirm", invalid, 409)
        self.assertNotIn("list_approved", self.facts())
        candidate, _ = self.cycle()
        action = self.get(self.path + "/stock-actions")[0]
        self.post(f"/stock-actions/{action['id']}/undo", {})
        self.post("/pilot/confirm", candidate, 409)
        self.assertNotIn("cycle_completed", self.facts())

    def test_distinct_cohorts_and_families(self):
        admin_group, headers = self.account()
        with SessionLocal() as db:
            admin = db.scalar(select(User).join(UserGroupUser, UserGroupUser.id_user == User.id)
                              .where(UserGroupUser.id_user_group == admin_group))
            admin.is_admin, admin.admin_role = True, "owner"
            db.commit()
        self.start()
        previous = self.invite
        first, _ = self.cycle()
        for wave in ("preliminary", "main"):
            self.gid, self.auth = self.account()
            self.path = f"/api/groups/{self.gid}"
            self.invite = self.path + "/pilot"
            with patch.multiple(settings, pilot_wave=wave, pilot_live_approved=True), \
                    patch("app.services.pilot_documents.live_ready", return_value=True):
                self.start()
                self.post("/pilot/confirm", first, 409)
                self.assertEqual(self.client.post(previous+"/confirm", headers=self.auth, json=first).status_code, 403)
        result = self.get("/api/admin/pilot",headers)
        by_wave = {row["wave"]:row for row in result["cohorts"]}
        for wave in ("preliminary", "main"):
            self.assertEqual(by_wave[wave]["started"], 1)
            self.assertEqual(by_wave[wave]["purchase_recorded"], 0)
        self.assertGreaterEqual(by_wave["dry_run"]["purchase_recorded"], 1)

    def test_two_cycles_admin_and_withdrawal(self):
        self.start()
        first, old_meal = self.cycle()
        self.assertNotIn("cycle_completed", self.facts())
        self.assertTrue(self.get()["cycles"][0]["can_confirm"])
        self.post("/pilot/confirm", {**first, "confirmed_main":False}, 409)
        self.post("/pilot/confirm", {**first, "new_plan":False}, 409)
        self.post("/pilot/confirm", {**first, "cycle_id":2147483647}, 409)
        with ThreadPoolExecutor(2) as pool:
            answers = list(pool.map(lambda _: self.post("/pilot/confirm", first), range(2)))
        self.assertEqual(answers[0]["deadline"], answers[1]["deadline"])
        self.post("/pilot/confirm", {**first, "assistance":"guided"}, 409)
        stale, _ = self.cycle(prior=old_meal)
        self.post("/pilot/confirm", stale, 409)
        second, _ = self.cycle()
        self.post("/pilot/confirm", {**second,"assistance":"guided"})
        third, _ = self.cycle()
        self.post("/pilot/confirm", third, 409)
        self.assertEqual(self.facts().count("cycle_completed"), 2)
        self.assertEqual(self.facts().count("research_started"), 1)
        admin_group, headers = self.account()
        with SessionLocal() as db:
            admin = db.scalar(select(User).join(UserGroupUser, UserGroupUser.id_user == User.id)
                              .where(UserGroupUser.id_user_group == admin_group))
            admin.is_admin, admin.admin_role = True, "owner"
            db.commit()
        report = self.get("/api/admin/pilot",headers)
        self.assertNotIn("group_id", str(report))
        def current(data):
            return next(r for r in data["cohorts"] if (r["wave"], r["build"]) == ("dry_run", "test"))

        row = current(report)
        self.assertGreaterEqual(row["cycle_completed"], 1, report)
        self.assertGreaterEqual(row["pending_first"], 1)
        with patch.object(pilot, "now", return_value=pilot.now()+timedelta(days=22)):
            self.assertEqual(self.get()["state"], "ended")
            final = current(self.get("/api/admin/pilot", headers))
        self.assertEqual((final["n1"], final["n2"]), (1, 0))
        with patch.object(settings, "pilot_enabled", False):
            for _ in range(2):
                self.assertEqual(self.post("/pilot/withdraw", {})["state"], "withdrawn")
        self.assertFalse(self.facts())
        after = current(self.get("/api/admin/pilot", headers))
        self.assertEqual(after["withdrawn_started"], row["withdrawn_started"] + 1)
        self.assertEqual(after["started"], row["started"] - 1)
        self.post("/pilot/start", {}, 403)
        self.assertTrue(self.get(self.path + "/products"))
        self.post("/meals/reviews", dict(name="Рис", unit="г", state="unknown"), 201)
        self.assertFalse(self.facts())

    def test_partial_is_not_completion(self):
        self.start()
        partial, _ = self.cycle(amount=10)
        self.post("/pilot/confirm", partial, 409)
        pending = self.get(self.path + "/purchases")
        self.post(f"/purchase/{partial['cycle_id']}/finish", dict(pending_ids=[row["id"] for row in pending]))
        self.post("/pilot/confirm", partial, 409)

    def test_unrelated_review_and_missing_approval(self):
        self.start()
        wrong, _ = self.cycle(check="Кофе")
        self.post("/pilot/confirm", wrong, 409)
        next_cycle, _ = self.cycle(approve=False)
        self.post("/pilot/confirm", next_cycle, 409)
        self.assertNotIn("list_approved", self.facts())
        self.assertNotIn("purchase_recorded", self.facts())

    def test_rollback_protection(self):
        self.start()
        # Полный откат останавливается на защите журнала решений (0057).
        # Отдельно проверяем именно запрет удаления согласий на шаге 0044.
        revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("0044")
        with SessionLocal() as db, Operations.context(MigrationContext.configure(db.connection())):
            with self.assertRaisesRegex(RuntimeError, "Нельзя удалить согласия"):
                revision.module.downgrade()
        with self.assertRaisesRegex(RuntimeError, "Сначала сохраните журнал подтверждений"):
            command.downgrade(Config("alembic.ini"), "0056")
        self.assertEqual(self.get()["state"], "active")


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        from app.config import settings
        from app.database import SessionLocal
        from app.models import User, UserGroupUser
        from app.pilot_models import PilotEvent
        from app.services import pilot
        Pilot.client = client
        unittest.main(verbosity=2)
