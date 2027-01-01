"""Standalone check. Temporary PostgreSQL, fake vault and fake transport only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete

from check_planning_postgres import temporary_app


# Published example public key, RFC 8292. No private keys in fixtures.
PUBLIC = "BA1Hxzyi1RUM1b5wjxsn7nGxAszw2u61m164i3MrAIxHF6YK5h4SDYic-dRuU_RCPCfA5aq9ojSwk5Y2EmClBPs"
KEYS = {"p256dh": PUBLIC, "auth": "A" * 22}
FCM = "https://fcm.googleapis.com/fcm/send/"


class FakeVault:
    def __init__(self):
        self.contents = {}

    def encrypt(self, data):
        ref = uuid4().bytes
        self.contents[ref] = data
        return ref

    def decrypt(self, ref):
        return self.contents[ref]


class BrowserPush(unittest.TestCase):
    def account(self):
        row = self.client.post("/api/auth/register", json=dict(
            login="browser" + uuid4().hex[:12], password="test-only-Password123")).raise_for_status().json()
        return row["id"], row["groups"][0]["id"], {"Authorization": "Bearer " + row["token"]}

    def setUp(self):
        self.uid, self.gid, self.auth = self.account()
        self.path = f"/api/groups/{self.gid}"
        self.url = self.path + "/push"
        self.endpoint = FCM + uuid4().hex
        self.address = dict(endpoint=self.endpoint)
        self.body = dict(**self.address, accepted=True, keys=KEYS)
        self.at = datetime.now(timezone.utc)
        self.today = self.at.astimezone(push.MOSCOW).date()
        self.vault = FakeVault()
        self.enterContext(patch.object(push, "cipher", return_value=self.vault))
        self.enterContext(patch.multiple(settings, push_enabled=True, push_send_enabled=True,
            push_public_key=PUBLIC, push_storage_key_file=os.path.abspath(__file__)))
        self.enterContext(patch.object(send_push, "live_transport", side_effect=AssertionError))
        self.addCleanup(self.clear)

    def clear(self):
        with SessionLocal.begin() as db:
            db.execute(delete(push.Subscription))

    def post(self, action="subscribe", body=None, code=200, auth=None):
        result = self.client.post(self.url + "/" + action, headers=auth or self.auth,
                                  json=body if body is not None else self.body)
        self.assertEqual(result.status_code, code, result.text)
        self.assertNotIn(self.endpoint, result.text)
        return result.json()

    def meal(self, **kwargs):
        stock = dict(remaining=2, best_before=self.today.isoformat(), daily=1)
        with SessionLocal.begin() as db:
            db.add(Meal(group_id=self.gid, planned_at=self.at.replace(tzinfo=None), original={},
                        current={}, version=1, cancelled=False, consumption={"portions": stock | kwargs}))

    def test_disabled_and_optional_consent(self):
        with patch.object(settings, "push_enabled", False):
            self.assertEqual(self.client.get(self.url, headers=self.auth).json(),
                             dict(enabled=False, public_key=None))
            self.post(code=409)
            with patch.object(dispatch, "SessionLocal", side_effect=AssertionError):
                self.assertTrue(dispatch.run()["disabled"])
        cfg = self.client.get(self.url, headers=self.auth)
        self.assertEqual(cfg.headers["cache-control"], "no-store")
        self.assertEqual(cfg.json(), dict(enabled=True, public_key=PUBLIC))
        self.post(body=self.body | {"accepted": 1}, code=422)
        self.post(body=self.body | {"user_id": 77}, code=422)
        self.post(body=self.body | {"keys": KEYS | {"auth": "wrong"}}, code=422)
        self.post(body=self.body | {"keys": KEYS | {"p256dh": "A" * 87}}, code=422)
        first = self.post()
        self.assertRegex(first["binding_id"], "^[a-f0-9]{32}$")
        self.assertEqual(self.post(), first)
        with patch.object(settings, "push_enabled", False):
            self.assertEqual(self.post("status", self.address), first)
            for _ in range(2):
                self.assertFalse(self.post("unsubscribe", self.address)["subscribed"])
        self.assertNotEqual(self.post(), first)

    def test_endpoints(self):
        from app.routers.push import _exclude_access
        self.assertFalse(_exclude_access(Mock(args=("address", "POST", self.url + "/status?x", "1.1", 200))))
        self.assertTrue(_exclude_access(Mock(args=("address", "GET", "/api/health", "1.1", 200))))
        for host in [FCM, "https://updates.push.services.mozilla.com/wpush/v2/", "https://web.push.apple.com/"]:
            self.assertTrue(push.valid_endpoint(host + "a_0-b" * 8))
        for url in ["http://127.0.0.1/", "https://example.org/", "https://fcm.googleapis.com.bad/",
                    "https://user@fcm.googleapis.com/fcm/send/", "https://fcm.googleapis.com:443/fcm/send/",
                    self.endpoint + "?query", self.endpoint + "#fragment", self.endpoint + "/../another",
                    self.endpoint + "\n", self.endpoint + "%00", self.endpoint + "x" * 5000]:
            res = self.post(body=self.body | {"endpoint": url}, code=422)
            self.assertNotIn(url, str(res))

    def test_isolation_and_leave(self):
        _, _, other = self.account()
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.post(code=403, auth=other)
        code = self.client.post(self.path + "/family/invitations", headers=self.auth).json()["code"]
        self.client.post("/api/families/join", headers=other,
                         json=dict(code=code, group_id=self.gid)).raise_for_status()
        first = self.post()
        self.post(code=409, auth=other)
        self.assertFalse(self.post("status", self.address, auth=other)["subscribed"])
        self.post("unsubscribe", self.address, auth=other)
        self.assertEqual(self.post("status", self.address), first)
        with SessionLocal.begin() as db:
            db.execute(delete(UserGroupUser).where(UserGroupUser.id_user == self.uid))
        with SessionLocal() as db:
            self.assertIsNone(db.get(push.Subscription, first["binding_id"]))

    def test_dry_run_and_cli(self):
        self.meal()
        self.post()
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(send_push.main([]), 0)
            self.assertEqual(json.loads(out.getvalue())["due"], 1)
        self.assertEqual(dispatch.run()["due"], 1)
        with patch.object(settings, "push_send_enabled", False), redirect_stdout(io.StringIO()):
            self.assertEqual(send_push.main(["--send"]), 2)
            self.assertTrue(dispatch.run(transport=Mock())["disabled"])
        send_push.live_transport.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "Откат"):
            command.downgrade(Config("alembic.ini"), "0044")

    def test_calendar(self):
        due = dispatch.due
        today = self.today
        stock = dict(remaining=6, daily=2, best_before=(today + timedelta(days=2)).isoformat(),
            allocations=[dict(user_id=7, daily=1), dict(user_id=9, daily=1)])
        self.assertFalse(due(stock, 7, today))
        event = dict(action="eat", amount=1, eat_for=9,
                     at=f"{today - timedelta(days=1)}T21:00:00+00:00")
        stock["changes"] = [event, {"action": "count"}]
        self.assertTrue(due(stock, 7, today))
        self.assertFalse(due(stock, 8, today))
        self.assertFalse(due(stock | {"remaining": 5}, 7, today))
        self.assertFalse(due(stock | {"best_before": None}, 7, today))
        self.assertFalse(due(stock | {"remaining": 0}, 7, today))
        self.assertTrue(due(stock | {"remaining": 1, "best_before": str(today - timedelta(days=1))}, 7, today))
        self.assertTrue(due(stock | {"remaining": 1, "best_before": str(today + timedelta(days=1))}, 9, today))

    def test_racing_workers(self):
        binding = self.post()["binding_id"]
        self.meal()
        self.meal()
        send = Mock(return_value=201)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: dispatch.run(transport=send), range(2)))
        self.assertEqual(sum(r["accepted"] for r in results), 1)
        send.assert_called_once_with(dict(endpoint=self.endpoint, keys=KEYS), dict(
            title="ПродуктыДома", body="Проверьте сроки хранения готовых блюд.",
            url="/menu?ready=1", tag="prepared-expiry", binding_id=binding))
        self.assertEqual(dispatch.run()["due"], 0)
        self.assertEqual(dispatch.run(clock=lambda: self.at + timedelta(days=1))["due"], 1)

    def test_withdraw_before_io(self):
        self.post()
        self.meal()
        send = Mock()
        original = dispatch._after_claim

        def revoke(*args):
            self.post("unsubscribe", self.address)
            return original(*args)

        with patch.object(dispatch, "_after_claim", revoke):
            self.assertEqual(dispatch.run(transport=send)["due"], 1)
        send.assert_not_called()

    def test_day_boundary(self):
        self.post()
        self.meal()
        send = Mock()
        times = iter([self.at, self.at + timedelta(days=1)])
        self.assertEqual(dispatch.run(transport=send, clock=lambda: next(times))["due"], 1)
        send.assert_not_called()
        self.assertEqual(dispatch.run(clock=lambda: self.at + timedelta(days=1))["due"], 1)

    def test_failed_gone_expired(self):
        self.meal()
        self.post()
        send = Mock(side_effect=RuntimeError(self.endpoint))
        result = dispatch.run(transport=send)
        self.assertNotIn(self.endpoint, str(result))
        self.assertEqual(result["failed"], 1)
        self.assertEqual(dispatch.run(transport=send)["due"], 0)
        for status in [404, 410]:
            result = dispatch.run(transport=Mock(return_value=status), clock=lambda: self.at + timedelta(days=1))
            self.assertEqual(result["removed"], 1)
            self.assertFalse(self.post("status", self.address)["subscribed"])
            self.post()
        late = self.at + timedelta(days=91)
        self.assertEqual(dispatch.run(transport=send, clock=lambda: late)["due"], 0)
        self.assertFalse(self.post("status", self.address)["subscribed"])
        self.assertEqual(send.call_count, 1)

    def test_invalid_sealed_target(self):
        self.post()
        self.meal()
        ref, data = next(iter(self.vault.contents.items()))
        self.vault.contents[ref] = json.dumps(json.loads(data) | {"endpoint": "https://example.org/"}).encode()
        send = Mock()
        self.assertEqual(dispatch.run(transport=send)["failed"], 1)
        send.assert_not_called()

    def test_research_window_and_withdrawal(self):
        from assign_pilot import assign
        self.enterContext(patch.multiple(settings, pilot_enabled=True, pilot_wave="dry_run",
            pilot_version="v1", pilot_terms="Тестовые условия", pilot_build="test", pilot_live_approved=False))
        self.enterContext(patch.dict(os.environ, APP_BUILD="test"))
        with SessionLocal.begin() as db:
            assign(db, self.gid, wave="dry_run", build="test", apply=True, now=self.at)
        self.post(code=409)
        pilot = self.path + "/pilot"
        invite = self.client.get(pilot, headers=self.auth).json()
        body = dict(accepted=True, eligible=True, research=True, optional=[],
                    version="v1", terms_digest=invite["terms_digest"])
        for name, payload in [("/consent", body), ("/start", {})]:
            self.client.post(pilot + name, headers=self.auth, json=payload).raise_for_status()
        self.post()
        self.meal()
        self.assertEqual(dispatch.run()["due"], 1)
        self.assertEqual(dispatch.run(clock=lambda: self.at + timedelta(days=8))["due"], 0)
        self.assertEqual(dispatch.run(transport=Mock())["due"], 0)
        self.client.post(pilot + "/withdraw", headers=self.auth, json={}).raise_for_status()
        self.assertFalse(self.post("status", self.address)["subscribed"])
        self.post(code=409)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        import send_push
        from app.config import settings
        from app.database import SessionLocal
        from app.models import Meal, UserGroupUser
        from app.services import push, push_dispatch as dispatch
        BrowserPush.client = client
        unittest.main(verbosity=2)
