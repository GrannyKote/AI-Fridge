"""ADM-05: data from this worker and isolated, read-only job receipts."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat

from fastapi import APIRouter, Request

from ..admin_access import admin_guard
from ..config import settings
from ..services import push
from ..services.receipt_metrics import metrics

router = APIRouter(prefix="/api/admin", dependencies=[admin_guard])
POLICY = {"service_health": ("health", None, "operator")}


def _receipt(job, now):
    root = Path(os.getenv("PD_HEALTH_DIR", ""))
    if not root.is_absolute():
        return None
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if os.fstat(directory).st_mode & 0o022:
                return None
            fd = os.open(job + ".json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o022 or info.st_size > 512:
                    return None
                data = json.loads(os.read(fd, 513).decode("ascii"))
            finally:
                os.close(fd)
        finally:
            os.close(directory)
        keys = {"accepted", "failed", "removed"} if job == "push" else set()
        if not isinstance(data, dict) or set(data) != keys | {"status", "at", "job"}:
            return None
        if data["job"] != job or data["status"] not in ("ok", "failed"):
            return None
        at = datetime.strptime(data["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if at > now or any(type(data[k]) is not int or not 0 <= data[k] <= 2**31-1 for k in keys):
            return None
        if keys and bool(data["failed"]) != (data["status"] == "failed"):
            return None
        return dict(status=data["status"], at=at, **{k: data[k] for k in keys})
    except (OSError, ValueError, TypeError, OverflowError):
        return None


def health_summary(request: Request):
    now = datetime.now(timezone.utc)
    return dict(checked_at=now, api="ok", backup=_receipt("backup", now),
                restore=_receipt("restore", now), push=_receipt("push", now),
                push_enabled=push.enabled(), push_send_enabled=settings.push_send_enabled)


@router.get("/health")
def service_health(request: Request):
    return {**health_summary(request), **request.app.state.error_alerts.snapshot(),
            "receipts": metrics.snapshot()}
