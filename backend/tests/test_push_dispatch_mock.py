"""In-memory dispatch policy checks. No PostgreSQL, signing material or delivery."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch

from app.services import push_dispatch as dispatch


class DispatchPolicyTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, 20, 59, tzinfo=timezone.utc)
        self.row = SimpleNamespace(group_id=3, user_id=2, member_id=7, attempt_day=None,
                                   consented_at=self.now - timedelta(days=1))
        sessions = self.enterContext(patch.object(dispatch, "SessionLocal"))
        db = sessions.begin.return_value.__enter__.return_value
        sessions.return_value.__enter__.return_value.execute.return_value.all.return_value = [
            ("test-binding", 3, 2)]
        group = SimpleNamespace(access_source="TEST")
        db.get.side_effect = lambda model, *a, **kw: group if model is dispatch.UserGroup else self.row
        db.scalars.return_value = [dict(remaining=1, best_before="2026-12-11")] * 2
        self.enterContext(patch.multiple(dispatch.push, enabled=lambda: True, allowed=lambda *a: True))
        self.member = self.enterContext(patch.object(dispatch.push, "membership", return_value=7))
        self.enterContext(patch.object(dispatch, "settings", push_send_enabled=True))
        self.deliver = self.enterContext(patch.object(dispatch, "_deliver", return_value="failed"))

    def dispatch_once(self):
        return dispatch.run(clock=lambda: self.now, transport=MagicMock())

    def test_multiple_meals_and_failure_do_not_trigger_retries_before_moscow_midnight(self):
        self.assertEqual(self.dispatch_once()["failed"], 1)
        self.now += timedelta(seconds=59)
        self.assertEqual(self.dispatch_once()["due"], 0)
        self.deliver.assert_called_once()
        self.now += timedelta(seconds=1)
        self.assertEqual(self.dispatch_once()["failed"], 1)
        self.assertEqual(self.deliver.call_count, 2)

    def test_new_membership_after_claim_cannot_receive_previous_reminder(self):
        self.member.side_effect = [7, 8]
        result = self.dispatch_once()
        self.assertEqual(result["due"], 1)
        self.assertEqual(result["accepted"], 0)
        self.deliver.assert_not_called()
