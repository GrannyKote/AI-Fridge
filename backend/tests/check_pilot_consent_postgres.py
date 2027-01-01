"""Consent receipts for synthetic participants on one disposable PostgreSQL cluster."""
import hashlib
import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import patch

from sqlalchemy import select, update
from sqlalchemy.exc import DBAPIError

from check_planning_postgres import PlanningTest as Profiles, TestClient, temporary_app


OPTIONAL = {"F1", "V1", "M1", "M2", "M3"}
MANDATORY = {"participation", "research"}


class Consent(unittest.TestCase):
    register = Profiles.register

    def setUp(self):
        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))
        self.enterContext(patch.multiple(settings, pilot_enabled=True, pilot_wave="dry_run",
            pilot_version="v1", pilot_terms="Тестовые условия", pilot_build="test", pilot_live_approved=False))
        self.gid, self.auth = self.register("receipt" + secrets.token_hex(5))
        self.path = f"/api/groups/{self.gid}/pilot"
        with SessionLocal.begin() as db:
            assign(db, self.gid, wave="dry_run", build="test", now=pilot.now(), apply=True)
        self.invite = self.status()
        self.assertEqual(self.invite["state"], "invited")
        self.body = dict(eligible=True, accepted=True, research=True, optional=["M1", "F1"],
                         version=self.invite["version"], terms_digest=self.invite["terms_digest"])

    def status(self):
        return self.client.get(self.path, headers=self.auth).raise_for_status().json()

    def post(self, action, payload, expected=200):
        response = self.client.post(self.path + "/" + action, headers=self.auth, json=payload)
        self.assertEqual(response.status_code, expected, (action, response.text))
        if expected == 200:
            return response.json()

    def race(self, action, payload):
        barrier = Barrier(2, timeout=10)

        def send(_):
            barrier.wait()
            return self.post(action, payload)["history"]

        with ThreadPoolExecutor(2) as pool:
            histories = list(pool.map(send, range(2)))
        self.assertEqual(histories[0], histories[1])
        self.assertEqual(histories[0], self.status()["history"])
        return histories[0]

    def assert_receipts(self, history, accepted):
        documents = {d["code"]: d for d in self.invite["documents"]}
        expected = {"privacy": "shown", **dict.fromkeys(MANDATORY, "accepted"),
                    **{code: "accepted" if code in accepted else "declined" for code in OPTIONAL}}
        self.assertCountEqual([(row["code"], row["decision"]) for row in history], expected.items())
        for row in history:
            self.assertEqual(set(row), {"code", "decision", "version", "digest", "at"})
            doc = documents[row["code"]]
            self.assertEqual((row["version"], row["digest"]), (doc["version"], doc["digest"]))
            self.assertIsNotNone(datetime.fromisoformat(row["at"]).utcoffset())

    def assert_bundle(self, bundle, *, public):
        docs = bundle["documents"]
        payload = docs if public else [bundle["wave"], bundle["build"], docs]
        encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.assertEqual(bundle["terms_digest"], hashlib.sha256(encoded.encode()).hexdigest())
        self.assertCountEqual([d["code"] for d in docs], MANDATORY | OPTIONAL | {"privacy"})
        for doc in docs:
            self.assertEqual(set(doc), {"code", "title", "text", "version", "digest", "required", "available"})
            self.assertTrue(doc["title"].strip() and doc["text"].strip() and doc["version"])
            self.assertIs(doc["available"], True)
            self.assertEqual(doc["digest"], hashlib.sha256(doc["text"].encode()).hexdigest())
            self.assertEqual(doc["required"], doc["code"] in MANDATORY)

    def test_public_bundle_excludes_private_wave_terms(self):
        response = self.client.get("/api/pilot/documents").raise_for_status()
        self.assertEqual(response.headers["cache-control"], "no-store")
        public = response.json()
        self.assertEqual(set(public), {"version", "terms_digest", "documents", "mode"})
        self.assertEqual(public["mode"], "dry_run")
        with patch.object(settings, "pilot_enabled", False):
            disabled = self.client.get("/api/pilot/documents").raise_for_status().json()
            self.assertEqual(disabled, public | dict(mode="disabled"))
        self.assert_bundle(public, public=True)
        self.assert_bundle(self.invite, public=False)
        self.assertNotIn(settings.pilot_terms, str(public))
        self.assertIn(settings.pilot_terms, str(self.invite["documents"]))
        self.assertNotEqual(public["terms_digest"], self.invite["terms_digest"])
        self.post("consent", self.body | dict(terms_digest=public["terms_digest"]), 409)
        self.assertEqual(self.status()["history"], [])

    def test_invalid_or_incomplete_choices_write_nothing(self):
        for key in ("research", "optional"):
            self.post("consent", {k: v for k, v in self.body.items() if k != key}, 422)
        for invalid in (dict(research=1), dict(optional=["privacy"]),
                        dict(optional=["unknown"]), dict(optional="M2")):
            self.post("consent", self.body | invalid, 422)
        self.post("consent", self.body | dict(research=False), 409)
        self.post("consent", self.body | dict(optional=["M1", "M1"]), 422)
        self.post("withdraw", {}, 409)
        self.assertEqual(self.status()["history"], [])
        with SessionLocal() as db:
            self.assertIsNone(db.get(Enrollment, self.gid))
        self.post("consent", self.body | dict(optional=[]))
        self.assert_receipts(self.status()["history"], [])
        self.assertEqual(self.post("start", {})["state"], "active")
        withdrawn = self.post("withdraw", {})["history"]
        self.assertCountEqual([r["code"] for r in withdrawn if r["decision"] == "withdrawn"], MANDATORY)

    def test_replay_is_idempotent_but_stale_or_different_choices_are_rejected(self):
        initial = self.race("consent", self.body)
        self.assert_receipts(initial, self.body["optional"])
        self.assertEqual(self.status()["documents"], self.invite["documents"])
        self.post("consent", self.body | dict(optional=["F1", "M1"]))
        for change in (dict(optional=[]), dict(optional=["M1", "F1", "M3"]),
                       dict(version="old"), dict(terms_digest="a" * 64)):
            self.post("consent", self.body | change, 409)
        with patch.object(settings, "pilot_terms", "Новая редакция"):
            self.post("consent", self.body, 409)
            self.post("start", {}, 409)
            self.assertEqual(self.status()["documents"], self.invite["documents"])
        self.assertEqual(self.status()["history"], initial)

    def test_saved_text_and_decisions_are_immutable(self):
        self.post("consent", self.body)
        for statement in (
            update(DocumentSet).where(DocumentSet.digest == self.body["terms_digest"]).values(documents=[]),
            update(PilotDecision).where(PilotDecision.group_id == self.gid,
                PilotDecision.code == "M1").values(decision="declined"),
        ):
            with SessionLocal() as db, self.assertRaisesRegex(DBAPIError, "Pilot records cannot be edited"):
                db.execute(statement)
        self.assert_receipts(self.status()["history"], self.body["optional"])

    def test_individual_then_full_withdrawal(self):
        self.post("consent", self.body | dict(optional=sorted(OPTIONAL)))
        self.post("start", {})
        before = self.status()["history"]
        self.assert_receipts(before, OPTIONAL)
        _, other = self.register("other" + secrets.token_hex(5))
        denied = self.client.post(self.path + "/revoke", headers=other, json={"code": "M1"})
        self.assertEqual(denied.status_code, 403)
        self.post("revoke", {"code": "research"}, 422)
        self.assertEqual(self.status()["history"], before)
        partial = self.race("revoke", {"code": "M1"})
        self.assertEqual(partial[:-1], before)
        self.assertEqual((partial[-1]["code"], partial[-1]["decision"]), ("M1", "withdrawn"))
        self.assertEqual(self.status()["state"], "active")
        with SessionLocal() as db:
            self.assertIsNotNone(db.get(Enrollment, self.gid))
            self.assertIsNotNone(db.scalar(select(PilotEvent.id).where(PilotEvent.group_id == self.gid)))
        with patch.object(settings, "pilot_enabled", False):
            final = self.race("withdraw", {})
        self.assertEqual(final[:len(partial)], partial)
        self.assertCountEqual([r["code"] for r in final if r["decision"] == "withdrawn"], OPTIONAL | MANDATORY)
        withdrawn = self.status()
        self.assertEqual(withdrawn["state"], "withdrawn")
        self.assertEqual(withdrawn["documents"], self.invite["documents"])
        self.assertEqual(withdrawn["history"], final)
        with SessionLocal() as db:
            self.assertIsNone(db.get(Enrollment, self.gid))
            self.assertIsNone(db.scalar(select(PilotEvent.id).where(PilotEvent.group_id == self.gid)))


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        from app.config import settings
        from app.database import SessionLocal
        from app.pilot_models import DocumentSet, Enrollment, PilotDecision, PilotEvent
        from app.services import pilot
        from assign_pilot import assign
        Consent.client = client
        unittest.main(defaultTest="Consent", verbosity=2)
