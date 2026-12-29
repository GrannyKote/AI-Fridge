"""No database or application settings needed for the scheduler lifecycle."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import scheduler


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(scheduler, "HEARTBEAT", Path(folder) / "ready"))

    def test_heartbeat_and_private_failure(self):
        with redirect_stdout(StringIO()) as output, patch.object(
                scheduler, "tick", side_effect=[5, RuntimeError("not for logs"), 0]):
            self.assertTrue(scheduler.cycle(heartbeat=True))
            self.assertTrue(scheduler.healthy(60))
            self.assertFalse(scheduler.cycle(heartbeat=True))
            self.assertFalse(scheduler.healthy(60))
            self.assertTrue(scheduler.cycle(heartbeat=True))
            self.assertTrue(scheduler.healthy(60))
        self.assertEqual([json.loads(line) for line in output.getvalue().splitlines()], [
            dict(job="scheduler", dry_run=True, ready=True, due=5),
            dict(job="scheduler", dry_run=True, ready=False, error="check_failed"),
            dict(job="scheduler", dry_run=True, ready=True, due=0),
        ])

    def test_stale_future_and_broken_heartbeat(self):
        with patch.object(scheduler.time, "monotonic", return_value=200):
            for raw, expected in (("80", True), ("79", False), ("201", False), ("bad", False)):
                scheduler.HEARTBEAT.write_text(raw)
                self.assertEqual(scheduler.healthy(60), expected)

    def test_interval_limits(self):
        with patch.dict(os.environ, clear=True):
            self.assertEqual(scheduler.interval(), 900)
            for value in ("60", "86400"):
                os.environ["SCHEDULER_INTERVAL_SECONDS"] = value
                self.assertEqual(scheduler.interval(), int(value))
            for value in ("", "0", "-1", "59", "86401", "1.2", "60s"):
                os.environ["SCHEDULER_INTERVAL_SECONDS"] = value
                with self.assertRaises(ValueError):
                    scheduler.interval()


if __name__ == "__main__":
    unittest.main()
