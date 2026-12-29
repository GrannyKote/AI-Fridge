"""Registration/assignment acceptance against a private in-memory database."""

from datetime import datetime, timedelta, timezone
import os
from secrets import token_urlsafe
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_session
from app.models import SCHEMA, User, UserGroup, UserGroupPurchase, UserGroupUser
from app.routers import auth, family
from app.services import access
from app.services.pilot import empty_family
from assign_pilot import assign


class RegistrationTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.multiple(
            settings, db_schema="diplom_all", jwt_secret=token_urlsafe(36),
            commercial_access=True, pilot_enabled=True,
            pilot_wave="dry_run", pilot_build="test", pilot_version="v1", pilot_terms="Тестовые условия",
        ))
        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.engine = engine.execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)

        def session():
            with Session(self.engine) as db:
                yield db

        api = FastAPI()
        api.dependency_overrides[get_session] = session
        api.include_router(auth.router)
        api.include_router(family.router)
        self.client = self.enterContext(TestClient(api))

    def register(self, name):
        body = {"login": name, "password": token_urlsafe(16)}
        # Client-supplied mode/source must never grant a research entitlement.
        response = self.client.post("/api/auth/register", json={**body, "access_source": "RESEARCH"})
        self.assertEqual(response.status_code, 201)
        account = response.json()
        self.assertEqual(len(account["groups"]), 1)
        group = account["groups"][0]
        self.assertEqual(group["data_mode"], "real")
        self.assertFalse(account["is_admin"])
        self.assertNotIn("password", account)
        return group["id"], body, {"Authorization": "Bearer " + account["token"]}

    @staticmethod
    def stage(db, group_id, **kwargs):
        params = dict(wave="dry_run", build="test", now=datetime.now(timezone.utc), apply=True)
        assign(db, group_id, **{**params, **kwargs})

    def test_two_empty_profiles_only_explicit_entry_sets_research_time(self):
        one, account, headers = self.register("sample_one")
        two, other, _ = self.register("sample_two")
        self.assertNotEqual(one, two)
        with Session(self.engine) as db:
            for group_id in (one, two):
                group = db.get(UserGroup, group_id)
                self.assertTrue(empty_family(db, group_id))
                self.assertEqual(group.access_source, "DIRECT")
                self.assertEqual(group.trial_end_at - group.trial_start_at, timedelta(hours=168))
            direct_start = db.get(UserGroup, two).trial_start_at
            self.stage(db, one, apply=False)
            self.assertEqual(db.get(UserGroup, one).access_source, "DIRECT")
            self.stage(db, one)
            db.commit()
        for body in [account, other]:
            self.assertEqual(self.client.post("/api/auth/login", json=body).status_code, 200)
        self.assertEqual(self.client.post(f"/api/groups/{one}/family/invitations", headers=headers).status_code, 403)
        with Session(self.engine) as db:
            group = db.get(UserGroup, one)
            self.assertEqual(group.pilot_assigned_wave, "dry_run")
            self.assertIsNone(group.trial_start_at)
            self.assertIsNone(group.trial_end_at)
            self.assertEqual(db.get(UserGroup, two).trial_start_at, direct_start)
            t0 = datetime.now(timezone.utc)
            self.assertEqual(access.start_research(group, t0), t0)
            group.research_first_cycle = group.trial_end_at
            db.commit()
        self.assertEqual(self.client.post("/api/auth/login", json=account).status_code, 200)
        with Session(self.engine) as db:
            group = db.get(UserGroup, one)
            self.assertEqual(access.start_research(group, t0 + timedelta(hours=5)), t0)
            self.assertEqual(access.decision(group, t0 + timedelta(days=21)), "research")
            self.assertEqual(access.decision(group, t0 + timedelta(days=21, seconds=1)), "research_ended")
            self.assertTrue(empty_family(db, one))
            with self.assertRaises(ValueError):
                self.stage(db, one)

    def test_ordinary_registration_disabled_commercial_and_no_unintentional_pilot(self):
        with patch.object(settings, "commercial_access", False):
            group_id, account, headers = self.register("ordinary_test")
            self.assertEqual(self.client.post("/api/auth/register", json=account).status_code, 409)
            self.assertEqual(self.client.post("/api/auth/login", json=account).status_code, 200)
            with Session(self.engine) as db:
                group = db.get(UserGroup, group_id)
                self.assertIsNone(group.trial_start_at)
                self.assertEqual(access.decision(group, datetime.now(timezone.utc)), "free")
            self.assertEqual(self.client.post(f"/api/groups/{group_id}/family/invitations",
                                              headers=headers).status_code, 201)
            with Session(self.engine) as db, self.assertRaises(ValueError):
                self.stage(db, group_id)

    def test_assignment_refuses_missing_gate_wrong_wave_old_or_nonempty_family(self):
        group_id, _, _ = self.register("screening_test")
        with Session(self.engine) as db:
            with patch.object(settings, "pilot_enabled", False), self.assertRaises(ValueError):
                self.stage(db, group_id)
            for patch_args in [dict(wave="main"), dict(build="different"),
                               dict(now=datetime.now(timezone.utc) + timedelta(days=8))]:
                with self.subTest(args=patch_args), self.assertRaises(ValueError):
                    self.stage(db, group_id, **patch_args)
            uid = db.scalar(select(UserGroupUser.id_user).where(UserGroupUser.id_user_group == group_id))
            user = db.get(User, uid)
            user.is_admin, user.admin_role = True, "owner"
            with self.assertRaises(ValueError):
                self.stage(db, group_id)
            user.is_admin, user.admin_role = False, None
            db.add(UserGroupPurchase(id_user_group=group_id, status="cancelled", create_date_time=datetime.now()))
            with self.assertRaises(ValueError):
                self.stage(db, group_id)
            self.assertEqual(db.get(UserGroup, group_id).access_source, "DIRECT")

    def test_live_assignment_needs_approval_and_non_draft_terms(self):
        group_id, _, _ = self.register("release_gate")
        for wave in ("preliminary", "main"):
            with self.subTest(wave=wave), Session(self.engine) as db, patch.object(settings, "pilot_wave", wave):
                with patch.object(settings, "pilot_live_approved", False), self.assertRaises(ValueError):
                    self.stage(db, group_id, wave=wave)
                with patch.multiple(settings, pilot_live_approved=True, pilot_version="pilot-draft-v1"):
                    with self.assertRaises(ValueError):
                        self.stage(db, group_id, wave=wave)
                self.assertEqual(db.get(UserGroup, group_id).access_source, "DIRECT")

    def test_preexisting_invite_cannot_bypass_research_eligibility(self):
        group_id, _, owner = self.register("inviter")
        _, _, neighbour = self.register("new_member")
        url = f"/api/groups/{group_id}/family/invitations"
        code = self.client.post(url, headers=owner).json()["code"]
        body = {"code": code, "group_id": group_id}
        self.assertEqual(self.client.post("/api/families/preview", json={"code": code},
                                          headers=neighbour).status_code, 200)
        # Reproduce a legacy provisioned profile with a still-valid old code.
        # New assignments also reject any existing invitation at the CLI.
        with Session(self.engine) as db:
            db.get(UserGroup, group_id).access_source = "RESEARCH"
            db.commit()
        self.assertEqual(self.client.post("/api/families/preview", json={"code": code},
                                          headers=neighbour).status_code, 404)
        self.assertEqual(self.client.post("/api/families/join", json=body, headers=neighbour).status_code, 404)
        self.assertEqual(self.client.get(f"/api/groups/{group_id}/family", headers=neighbour).status_code, 403)
        self.assertEqual(self.client.post(url, headers=owner).status_code, 403)
