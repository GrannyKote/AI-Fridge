"""Pure synthetic controls; no database or product accounts."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.config import settings
from app.services.pilot import counts, pilot_enabled


class PilotRules(unittest.TestCase):
    start = datetime(2027, 2, 1, 9, tzinfo=timezone.utc)
    first = start + timedelta(hours=168)
    second = first + timedelta(hours=336)
    closed = second + timedelta(seconds=1)

    def completion(self, number, at, assistance="none"):
        return SimpleNamespace(cycle_id=number, kind="cycle_completed", at=at, assistance=assistance)

    def test_no_unapproved_wave_or_draft(self):
        with patch.dict(os.environ, APP_BUILD="build-1"), patch.multiple(settings,
                pilot_enabled=True, db_schema="diplom_all", pilot_wave="dry_run",
                pilot_build="build-1", pilot_live_approved=False,
                pilot_version="pilot-draft-v1", pilot_terms="Тестовые условия"):
            self.assertTrue(pilot_enabled())
            for wave in ("preliminary", "main"):
                settings.pilot_wave = wave
                self.assertFalse(pilot_enabled())
                with patch.object(settings, "pilot_live_approved", True):
                    self.assertFalse(pilot_enabled())
                    with patch.object(settings, "pilot_version", "approved-v2"):
                        self.assertFalse(pilot_enabled())
                        with patch("app.services.pilot_documents.live_ready", return_value=True):
                            self.assertTrue(pilot_enabled())
            settings.pilot_wave = "dry_run"
            for key, value in (("db_schema", "diplom_demo"), ("pilot_enabled", False), ("pilot_build", "old"),
                               ("pilot_terms", " "), ("pilot_version", ""), ("pilot_wave", "other")):
                with patch.object(settings, key, value):
                    self.assertFalse(pilot_enabled())

    def test_inclusive_deadlines_and_mature_counts(self):
        one = self.completion(7, self.first)
        two = self.completion(9, self.second, "technical")
        result = counts(self.start, [two, one, one], self.closed)
        self.assertEqual([result[k] for k in ("started", "n0", "n1", "n2")], [1, 1, 1, 1])
        self.assertEqual(counts(self.start, [one], self.first)["pending_first"], 1)
        before = counts(self.start, [one], self.first + timedelta(seconds=1))
        self.assertEqual((before["n0"], before["n1"], before["pending_second"]), (1, 1, 1))
        self.assertEqual(counts(self.start, [one, self.completion(7, self.second)], self.closed)["n2"], 0)
        self.assertEqual(counts(self.start, [one, self.completion(9, self.closed)], self.closed)["n2"], 0)
        late = self.completion(8, self.first + timedelta(seconds=1))
        self.assertEqual(counts(self.start, [late], self.closed)["n1"], 0)

    def test_third_does_not_replace_guided_or_unknown_second(self):
        for help_type in ("guided", "unknown"):
            events = [self.completion(1, self.first), self.completion(2, self.first + timedelta(days=1), help_type),
                      self.completion(3, self.second)]
            result = counts(self.start, events, self.closed)
            self.assertEqual(result["n2"], 0)
            self.assertEqual(result["unknown_second"], int(help_type == "unknown"))
