from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from app.services.access import decision, settings


class AccessTests(TestCase):
    def setUp(self):
        self.start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.end = self.start + timedelta(hours=168)
        self.group = SimpleNamespace(data_mode="real", trial_start_at=self.start,
            trial_end_at=self.end, access_source="DIRECT", paid_until=None, research_first_cycle=None)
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
        self.assertEqual(decision(self.group, until), "research_ended")
        self.group.research_first_cycle = self.end
        self.assertEqual(decision(self.group, self.end), "research_ended")
