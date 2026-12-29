from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from fastapi import HTTPException
from app.services.access import decision, settings, start_research


class AccessTests(TestCase):
    def setUp(self):
        self.start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.end = self.start + timedelta(hours=168)
        self.group = SimpleNamespace(data_mode="real", trial_start_at=self.start,
            trial_end_at=self.end, access_source="DIRECT", paid_until=None, research_first_cycle=None,
            pilot_withdrawn=False)
        schema = patch.object(settings, "db_schema", "diplom_all")
        schema.start()
        self.addCleanup(schema.stop)
        toggle = patch.object(settings, "commercial_access", True)
        toggle.start()
        self.addCleanup(toggle.stop)

    def test_boundary(self):
        self.assertEqual(decision(self.group, self.end - timedelta(seconds=1)), "trial")
        self.assertEqual(decision(self.group, self.end), "manual")
        self.assertEqual(decision(self.group, self.end + timedelta(seconds=1)), "manual")
        self.group.paid_until = self.end + timedelta(days=1)
        self.assertEqual(decision(self.group, self.end), "paid")
        self.assertEqual(decision(self.group, self.group.paid_until), "manual")
        self.group.data_mode = "demo"
        self.assertEqual(decision(self.group, self.group.paid_until), "free")

    def test_research_has_no_offer(self):
        self.group.access_source = "RESEARCH"
        self.group.research_first_cycle = self.start + timedelta(hours=162)
        until = self.group.research_first_cycle + timedelta(days=14)
        self.assertEqual(decision(self.group, until - timedelta(seconds=1)), "research")
        self.assertEqual(decision(self.group, until), "research")
        self.assertEqual(decision(self.group, until + timedelta(microseconds=1)), "research_ended")
        self.group.research_first_cycle = self.end
        self.assertEqual(decision(self.group, self.end), "research")

    def test_inclusive_last_instant_and_no_extra_time_from_late_first_cycle(self):
        tick = timedelta(microseconds=1)
        self.group.access_source = "RESEARCH"
        self.group.paid_until = self.start + timedelta(days=365)
        for first in (None, self.end + tick, self.start - tick):
            self.group.research_first_cycle = first
            self.assertEqual(decision(self.group, self.end), "research")
            self.assertEqual(decision(self.group, self.end + tick), "research_ended")
        for first in (self.start, self.end - tick, self.end):
            self.group.research_first_cycle = first
            last = first + timedelta(hours=336)
            self.assertEqual(decision(self.group, last), "research")
            self.assertEqual(decision(self.group, last + tick), "research_ended")
        self.assertEqual(last, self.start + timedelta(days=21))

    def test_preassigned_profile_requires_explicit_entry_and_does_not_restart(self):
        self.group.access_source = "RESEARCH"
        self.group.trial_start_at = self.group.trial_end_at = None
        self.assertEqual(decision(self.group, self.start), "research_pending")
        offset = timezone(timedelta(hours=3))
        self.assertEqual(start_research(self.group, self.start.astimezone(offset)), self.start)
        self.assertEqual(start_research(self.group, self.end), self.start)
        self.assertEqual(self.group.trial_end_at, self.end)
        self.group.pilot_withdrawn = True
        self.assertEqual(decision(self.group, self.start), "research_ended")
        with self.assertRaises(HTTPException):
            start_research(self.group, self.end)

    def test_no_implicit_pilot_for_other_modes(self):
        for source, mode in [("DIRECT", "real"), ("MARKETING", "real"),
                             ("RESEARCH", "demo"), ("RESEARCH", "legacy")]:
            self.group.access_source, self.group.data_mode = source, mode
            with self.assertRaises(HTTPException):
                start_research(self.group, self.start)
        with patch.object(settings, "commercial_access", False):
            self.group.access_source, self.group.data_mode = "DIRECT", "real"
            self.assertEqual(decision(self.group, self.end), "free")
        with patch.object(settings, "db_schema", "diplom_demo"):
            self.group.access_source = "RESEARCH"
            with self.assertRaises(HTTPException):
                start_research(self.group, self.start)
