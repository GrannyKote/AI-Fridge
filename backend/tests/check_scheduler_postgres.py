"""OPS-JOBS: run from backend in a fresh interpreter; disposable PostgreSQL only."""
from contextlib import chdir
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
from select import select as wait_for_output
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from uuid import uuid4

import pgserver
from alembic import command
from alembic.config import Config
from sqlalchemy import event, select, text


def seed(session):
    from app.models import User, UserGroup, UserGroupUser, Meal
    from app.services.push import Subscription, MOSCOW

    now = datetime.now(timezone.utc)
    today = now.astimezone(MOSCOW).date()
    for case in ("due", "cancelled", "withdrawn", "expired", "attempted", "other", "research", "admin"):
        user = User(login="fixture_" + case, password="unused", is_admin=case == "admin",
                    admin_role="owner" if case == "admin" else None)
        group = UserGroup(name="private_fixture", data_mode="real", pilot_withdrawn=case == "withdrawn",
                          access_source="RESEARCH" if case == "research" else "DIRECT")
        session.add_all([user, group])
        session.flush()
        member = UserGroupUser(id_user_group=group.id, id_user=user.id)
        session.add(member)
        session.flush()
        for _ in range(2 if case == "due" else 1):
            session.add(Subscription(binding_id=uuid4().hex, group_id=group.id, user_id=user.id,
                                     member_id=member.id, endpoint_digest=uuid4().hex, sealed=b"never open",
                                     consented_at=now - timedelta(days=91 if case == "expired" else 1),
                                     attempt_day=today + timedelta(days=1) if case == "attempted" else None))
            portions = dict(remaining=2, best_before=str(today), daily=1)
            if case == "other":
                portions["allocations"] = [{"user_id": user.id + 1, "daily": 1}]
            session.add(Meal(group_id=group.id, planned_at=now.replace(tzinfo=None), original={},
                             current={}, version=1, cancelled=case == "cancelled",
                             consumption={"portions": portions}))


def snapshot():
    from app.database import SessionLocal
    from app.models import Meal
    from app.services.push import Subscription

    with SessionLocal() as db:
        return (db.execute(select(Subscription.__table__).order_by(Subscription.binding_id)).all(),
                db.execute(select(Meal.__table__).order_by(Meal.id)).all())


def check(root, server):
    uri = server.get_uri()
    if uri != f"postgresql://postgres:@/postgres?host={root}/db":
        raise RuntimeError("Expected a disposable socket")
    url = uri.replace("postgresql://", "postgresql+psycopg://")
    backend = Path(__file__).resolve().parents[1]
    os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all", TMPDIR=str(root),
                      JWT_SECRET=secrets.token_urlsafe(40), PUSH_ENABLED="false", PUSH_SEND_ENABLED="false",
                      PILOT_ENABLED="false", SCHEDULER_INTERVAL_SECONDS="60")
    with chdir(root):
        from app.config import settings
        from app import scheduler
    if settings.database_url != url or settings.db_schema != "diplom_all":
        raise RuntimeError("Expected the isolated database")
    from app.database import engine, SessionLocal
    child_env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(backend), *sys.path]),
                     PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=15000")
    cli = [sys.executable, "-B", "-m", "app.scheduler"]

    def run(mode, code, **extra):
        result = subprocess.run([*cli, mode], env=child_env | extra, cwd=root, timeout=25,
                                capture_output=True, text=True)
        assert result.returncode == code and not result.stderr, (mode, result.returncode)
        return json.loads(result.stdout) if result.stdout else None

    assert run("--health", 1) is None
    assert run("--once", 1) == dict(job="scheduler", dry_run=True, ready=False, error="check_failed")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT to_regnamespace('diplom_all')")) is None
    command.upgrade(Config("alembic.ini"), "head")
    assert run("--once", 0)["due"] == 0
    with SessionLocal.begin() as db:
        seed(db)
    before = snapshot()
    from app.services import push, push_dispatch
    real_candidates = scheduler.candidates

    def check_read_only(db, now):
        assert db.scalar(text("SHOW transaction_read_only")) == "on"
        return real_candidates(db, now)

    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", record)
    try:
        with patch.object(scheduler, "candidates", check_read_only), \
             patch.object(push, "cipher", side_effect=AssertionError), \
             patch.object(push_dispatch, "run", side_effect=AssertionError):
            assert scheduler.tick() == scheduler.tick() == 2
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert not any(word in s for s in statements for word in ("sealed", "endpoint_digest", "password"))
    expected = dict(job="scheduler", dry_run=True, ready=True, due=2)
    with patch.object(scheduler, "head_revision", return_value="different"):
        try:
            scheduler.tick()
        except RuntimeError as exc:
            assert str(exc) == "schema not ready"
        else:
            raise AssertionError("Stale revision was accepted")
    assert run("--once", 0) == expected
    assert run("--health", 1) is None  # one-off preview cannot fake a running service
    assert run("--send", 2)["ready"] is False
    assert run("--once", 2, SCHEDULER_INTERVAL_SECONDS="59")["ready"] is False
    assert run("--once", 2, SCHEDULER_INTERVAL_SECONDS="86401")["ready"] is False
    scheduler.HEARTBEAT.write_text(str(time.monotonic() - 125))
    assert run("--health", 1) is None
    with subprocess.Popen(cli, cwd=root, env=child_env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as child:
        try:
            assert wait_for_output([child.stdout], [], [], 25)[0]
            assert json.loads(child.stdout.readline()) == expected
            assert run("--health", 0) is None
        finally:
            child.terminate()
            child.wait(timeout=10)
        assert child.returncode == 0 and not child.stderr.read()
    assert not scheduler.HEARTBEAT.exists()
    assert snapshot() == before
    engine.dispose()
    print("OK: readiness, read-only projection, two devices, disabled cases, health, SIGTERM")


if __name__ == "__main__":
    if not __debug__ or any(k == "app" or k.startswith("app.") for k in sys.modules):
        raise RuntimeError("Fresh process with assertions required")
    for key in list(os.environ):
        if key.startswith(("PG", "PUSH_", "POSTGRES_")):
            del os.environ[key]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        server = pgserver.get_server(str(root / "db"))
        try:
            check(root, server)
        finally:
            server.cleanup()
