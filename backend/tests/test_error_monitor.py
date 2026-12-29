from io import StringIO
import logging
import unittest
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.error_monitor import Alerts, ENDPOINT, LOG, install_error_monitor
from error_watch import self_test, watch


HEADERS = {"sec-fetch-site": "same-origin", "x-pd-error": "runtime"}
MARKER = "fixture@example.invalid"


class ErrorMonitorTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        install_error_monitor(app)

        @app.post("/synthetic/{value}")
        def fail(value: str):
            raise ValueError(MARKER + value)

        @app.get("/fail/{status}")
        def handled(status: int):
            raise HTTPException(status, MARKER)

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_exception_replaced_and_5xx_counted_once(self):
        with self.assertLogs(LOG, level="ERROR") as captured:
            response = self.client.post("/synthetic/private?token=secret", json={"name": MARKER},
                                        headers={"authorization": "Bearer synthetic"})
            self.assertEqual(response.status_code, 500)
            self.assertNotIn(MARKER, response.text)
            self.assertEqual(self.client.get("/fail/503").status_code, 503)
            self.assertEqual(self.client.get("/fail/404").status_code, 404)
        self.assertEqual([r.getMessage() for r in captured.records], [
            "PD120_ALERT source=backend code=exception",
            "PD120_ALERT source=backend code=http_5xx",
        ])
        self.assertTrue(all(not record.exc_info and not record.stack_info for record in captured.records))

    def test_frontend_only_fixed_codes_no_data_and_no_cross_site(self):
        with self.assertNoLogs(LOG):
            invalid = [
                {"headers": {**HEADERS, "x-pd-error": MARKER}},
                {"headers": {**HEADERS, "x-pd-error": "exception"}},
                {"headers": {**HEADERS, "sec-fetch-site": "cross-site"}},
                {"headers": HEADERS, "params": {"data": MARKER}},
                {"headers": HEADERS, "json": {"data": MARKER}},
                {"headers": {"x-pd-error": "render"}},
            ]
            for kwargs in invalid:
                response = self.client.post(ENDPOINT, **kwargs)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.content, b"")
        with self.assertLogs(LOG, level="ERROR") as captured:
            for code in ("runtime", "runtime", "rejection", "render"):
                response = self.client.post(ENDPOINT, headers={**HEADERS, "x-pd-error": code})
                self.assertEqual(response.status_code, 204)
        self.assertEqual([r.getMessage() for r in captured.records], [
            f"PD120_ALERT source=frontend code={code}" for code in ("runtime", "rejection", "render")
        ])

    def test_throttle_is_bounded_and_resets(self):
        alerts = Alerts(clock=iter([0, 59.99, 60]).__next__)
        with self.assertLogs(LOG, level="ERROR") as captured:
            for code in ("runtime", "runtime", MARKER, "runtime"):
                alerts.notify(code)
        self.assertEqual(len(captured.records), 2)
        self.assertEqual(alerts.next_allowed, {"runtime": 120})

    def test_uvicorn_access_log_excludes_event_and_rejected_query(self):
        logger = logging.getLogger("uvicorn.access")
        with self.assertLogs(logger, level="INFO") as captured:
            logger.info('%s - "%s %s HTTP/%s" %d', MARKER, "POST", "/failed/" + MARKER, "1.1", 503)
            for path in (ENDPOINT, ENDPOINT + "?name=" + MARKER, "/ordinary"):
                logger.info('%s - "%s %s HTTP/%s" %d', MARKER, "POST", path, "1.1", 204)
        self.assertEqual(len(captured.records), 1)
        self.assertEqual(captured.records[0].args[2], "/ordinary")

    def test_watcher_does_not_forward_untrusted_text(self):
        signal = "PD120_ALERT source=frontend code=rejection"
        output = StringIO()
        self.assertEqual(watch([MARKER, "ERROR:    " + signal, signal + " " + MARKER], output), {signal})
        self.assertEqual(output.getvalue(), "ALERT " + signal + "\n")
        with patch("sys.stdout", new_callable=StringIO) as out:
            self.assertEqual(self_test(), 0)
            self.assertNotIn(MARKER, out.getvalue())
            self.assertEqual(len(out.getvalue().splitlines()), 2)
