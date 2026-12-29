"""Periodic, read-only readiness and prepared-meal projection. No delivery mode."""
from datetime import datetime, timezone
from itertools import groupby
import json
import logging
import os
from pathlib import Path
import signal
import sys
from tempfile import NamedTemporaryFile
from threading import Event
import time


HEARTBEAT = Path(os.environ.get("TMPDIR") or "/tmp") / "ai-fridge-scheduler.ready"
GRACE = 60


def interval():
    value = os.environ.get("SCHEDULER_INTERVAL_SECONDS", "900")
    if not value.isascii() or not value.isdecimal() or not 60 <= int(value) <= 86400:
        raise ValueError("invalid interval")
    return int(value)


def healthy(period):
    try:
        age = time.monotonic() - float(HEARTBEAT.read_text(encoding="ascii"))
        return 0 <= age <= period + GRACE
    except (ValueError, OSError):
        return False


def mark_ready():
    with NamedTemporaryFile(mode="w", dir=HEARTBEAT.parent, delete=False) as marker:
        marker.write(str(time.monotonic()))
    Path(marker.name).replace(HEARTBEAT)


def head_revision():
    from alembic.script import ScriptDirectory

    # Read migration metadata only, never run env.py or upgrade the database.
    directory = Path(__file__).resolve().parents[1] / "alembic"
    head = ScriptDirectory(str(directory)).get_current_head()
    if not head:
        raise RuntimeError("missing revision")
    return head


def candidates(db, now):
    """One count per current binding, not per meal. Research is not configured here."""
    from sqlalchemy import and_, func, or_, select
    from .models import Meal, User, UserGroup, UserGroupUser
    from .services.push import LIFETIME, MOSCOW, Subscription as Sub
    from .services.push_dispatch import due

    today = now.astimezone(MOSCOW).date()
    # Group before the meal join. Never select endpoint_digest, sealed or login fields.
    eligible = (
        select(Sub.group_id, Sub.user_id, func.count().label("devices"))
        .join(UserGroup, UserGroup.id == Sub.group_id)
        .join(User, User.id == Sub.user_id)
        .join(UserGroupUser, and_(UserGroupUser.id == Sub.member_id,
                                  UserGroupUser.id_user_group == Sub.group_id,
                                  UserGroupUser.id_user == Sub.user_id))
        .where(UserGroup.data_mode == "real", UserGroup.access_source == "DIRECT",
               UserGroup.pilot_withdrawn.is_(False), User.is_admin.is_not(True),
               Sub.enrollment_id.is_(None), Sub.consented_at > now - LIFETIME,
               Sub.consented_at <= now, or_(Sub.attempt_day.is_(None), Sub.attempt_day < today))
        .group_by(Sub.group_id, Sub.user_id).subquery()
    )
    e = eligible.c
    query = (
        select(e.group_id, e.user_id, e.devices, Meal.consumption["portions"])
        .join(Meal, Meal.group_id == e.group_id)
        .where(Meal.cancelled.is_(False), Meal.consumption.is_not(None))
        .order_by(e.group_id, e.user_id)
        .execution_options(yield_per=256)
    )
    count = 0
    with db.execute(query) as rows:
        for (_, uid, devices), meals in groupby(rows, key=lambda row: row[:3]):
            if any(due(row[3], uid, today) for row in meals):
                count += devices
    return count


def tick():
    from sqlalchemy import text
    from .config import settings
    from .database import SessionLocal

    if (settings.db_schema != "diplom_all" or settings.push_enabled
            or settings.push_send_enabled or settings.pilot_enabled):
        raise RuntimeError("unsupported configuration")
    expected = head_revision()
    with SessionLocal() as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '15s'"))
        revision = db.execute(text("SELECT version_num FROM diplom_all.alembic_version")).scalar_one()
        if revision != expected:
            raise RuntimeError("schema not ready")
        return candidates(db, datetime.now(timezone.utc))


def cycle(*, heartbeat):
    try:
        count = tick()
        if heartbeat:
            mark_ready()
        status = {"ready": True, "due": count}
    except Exception:
        if heartbeat:
            HEARTBEAT.unlink(missing_ok=True)
        status = {"ready": False, "error": "check_failed"}
    print(json.dumps({"job": "scheduler", "dry_run": True, **status}), flush=True)
    return status["ready"]


def main(args):
    logging.disable(logging.CRITICAL)
    try:
        period = interval()
        if args == ["--health"]:
            return 0 if healthy(period) else 1
        if args not in ([], ["--once"]) or not (
                os.environ.get("POSTGRES_HOST") or os.environ.get("DATABASE_URL")):
            raise ValueError("explicit target required")
        if args:
            return 0 if cycle(heartbeat=False) else 1
        stop = Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: stop.set())
        HEARTBEAT.unlink(missing_ok=True)
        try:
            while not stop.is_set():
                cycle(heartbeat=True)
                stop.wait(period)
        finally:
            HEARTBEAT.unlink(missing_ok=True)
        return 0
    except Exception:
        print('{"job":"scheduler","dry_run":true,"ready":false,"error":"scheduler_unavailable"}',
              flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
