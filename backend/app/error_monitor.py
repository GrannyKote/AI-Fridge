"""PD-120: transport fixed error categories only. No database, identifiers or error text."""
import logging
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response


ENDPOINT = "/api/monitor/frontend"
CLIENT_CODES = frozenset({"runtime", "rejection", "render"})
SERVER_CODES = frozenset({"exception", "http_5xx"})
LOG = logging.getLogger("uvicorn.error.pd120")


class Alerts:
    """Bounded first occurrence per category and minute, independently for each worker."""

    def __init__(self, clock=monotonic):
        self.clock = clock
        self.next_allowed = {}
        self.lock = Lock()
        self.since = datetime.now(timezone.utc)
        self.counts = dict.fromkeys(sorted(CLIENT_CODES | SERVER_CODES), 0)

    def snapshot(self):
        with self.lock:
            return dict(errors_since=self.since, errors=self.counts.copy())

    def notify(self, code):
        if code not in CLIENT_CODES and code not in SERVER_CODES:
            return
        with self.lock:
            self.counts[code] = min(999999, self.counts[code] + 1)
            now = self.clock()
            if now < self.next_allowed.get(code, 0):
                return
            self.next_allowed[code] = now + 60
        source = "frontend" if code in CLIENT_CODES else "backend"
        # Never pass an exception, request, IP, path or user-controlled free text to logging.
        LOG.error("PD120_ALERT source=%s code=%s", source, code, exc_info=False)


def _exclude_monitor_access(record):
    # Uvicorn access records: (address, method, path_with_query, version, status).
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[4], int) and args[4] >= 500:
        return False
    return not (isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str)
                and args[2].partition("?")[0] == ENDPOINT)


class MonitorMiddleware:
    def __init__(self, app, alerts):
        self.app = app
        self.alerts = alerts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        status = None

        async def observe(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                if status >= 500:
                    self.alerts.notify("http_5xx")
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            if status is None or status < 500:
                self.alerts.notify("exception")
            if status is not None:
                # A partial stream cannot be replaced by a second response. Do not expose the cause.
                raise RuntimeError("PD120_STREAM_ABORTED") from None
            response = JSONResponse({"detail": "Внутренняя ошибка сервера"}, status_code=500)
            await response(scope, receive, send)


def install_error_monitor(app: FastAPI):
    alerts = Alerts()
    app.state.error_alerts = alerts
    logging.getLogger("uvicorn.access").addFilter(_exclude_monitor_access)
    app.add_middleware(MonitorMiddleware, alerts=alerts)

    @app.post(ENDPOINT, include_in_schema=False)
    async def frontend_error(request: Request):
        headers = request.headers
        codes = headers.getlist("x-pd-error")
        if (headers.get("sec-fetch-site") != "same-origin" or request.scope["query_string"]
                or headers.get("content-length", "0") != "0" or "transfer-encoding" in headers
                or len(codes) != 1 or codes[0] not in CLIENT_CODES):
            return Response(status_code=400)
        alerts.notify(codes[0])
        return Response(status_code=204)
