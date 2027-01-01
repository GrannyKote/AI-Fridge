"""Exercise the operational backup command on two disposable pgserver clusters."""
from contextlib import ExitStack, chdir
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import pgserver
import psycopg
from psycopg import sql
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def seed(client):
    from app.database import SessionLocal
    from assign_pilot import assign

    gram = next(u["id"] for u in client.get("/api/units").json() if u["name"] == "г")
    place = client.get("/api/places").json()[0]["id"]
    accounts = []
    for name, amount in (("Рис", 350), ("Гречка", 750)):
        credentials = dict(login="drill" + secrets.token_hex(5), password=secrets.token_urlsafe(18))
        account = client.post("/api/auth/register", json=credentials).raise_for_status().json()
        gid = account["groups"][0]["id"]
        path = f"/api/groups/{gid}"
        headers = {"Authorization": "Bearer " + account["token"]}
        with SessionLocal.begin() as db:
            assign(db, gid, wave="dry_run", build="restore-test", now=datetime.now(timezone.utc), apply=True)
        pilot = path + "/pilot"
        invitation = client.get(pilot, headers=headers).raise_for_status().json()
        assert invitation["state"] == "invited"
        confirmed = client.post(pilot + "/consent", headers=headers, json=dict(
            version=invitation["version"], terms_digest=invitation["terms_digest"],
            accepted=True, eligible=True, research=True, optional=[])).raise_for_status().json()
        assert confirmed["state"] == "consented"
        assert client.post(pilot + "/start", headers=headers, json={}).json()["state"] == "active"
        item = client.post(path + "/purchases", headers=headers, json=dict(
            name=name, category="Крупы и макароны", unit_id=gram, quantity=amount)
        ).raise_for_status().json()
        client.post(path + "/purchase/checkout", headers=headers, json=dict(
            operation_id=secrets.token_hex(16), items=[dict(
                id=item["id"], storage_place_id=place, quantity=amount, price=100,
                best_before="2099-01-01")])).raise_for_status()
        accounts.append((credentials, gid, name, amount))

    return accounts


def check_profiles(client, accounts, withdrawn):
    auth = {}
    for credentials, gid, name, amount in accounts + accounts[:1]:
        user = client.post("/api/auth/login", json=credentials).raise_for_status().json()
        assert [g["id"] for g in user["groups"]] == [gid]
        headers = auth[gid] = {"Authorization": "Bearer " + user["token"]}
        path = f"/api/groups/{gid}"
        rows = client.get(path + "/products", headers=headers).raise_for_status().json()
        assert [(r["name"], r["remaining"]) for r in rows] == [(name, amount)]
        state = client.get(path + "/pilot", headers=headers).raise_for_status().json()["state"]
        assert state == ("withdrawn" if gid in withdrawn else "active")
        if gid in withdrawn:
            assert client.post(path + "/pilot/start", json={}, headers=headers).status_code == 403
        other = next(row[1] for row in accounts if row[1] != gid)
        for endpoint in ("products", "pilot"):
            assert client.get(f"/api/groups/{other}/{endpoint}", headers=headers).status_code == 403
        denied = client.post(f"/api/groups/{other}/pilot/withdraw", headers=headers, json={})
        assert denied.status_code == 403
    return auth


def withdraw(client, gid, headers):
    path = f"/api/groups/{gid}/pilot/withdraw"
    for _ in range(2):
        assert client.post(path, headers=headers, json={}).raise_for_status().json()["state"] == "withdrawn"


def verify_restored(destination, accounts, receipt):
    """No listener. Replay a confirmed late withdrawal before enabling the restored pilot."""
    from app import main
    from app.config import settings
    from app.database import get_session
    from app.pilot_models import Enrollment, PilotEvent
    from app.services.pilot import cohorts

    active, late = (a[1] for a in accounts)
    engine = create_engine(f"postgresql+psycopg://postgres@/postgres?host={destination}")
    sessions = sessionmaker(engine, autoflush=False, expire_on_commit=False)

    def restored():
        with sessions() as session:
            yield session

    try:
        with patch.object(main, "engine", engine), patch.dict(
                main.app.dependency_overrides, {get_session: restored}), TestClient(main.app) as client:
            with patch.object(settings, "pilot_enabled", False):
                # Only synthetic accounts. In a real drill a missing receipt blocks release.
                assert receipt and receipt["group_id"] == late
                user = client.post("/api/auth/login", json=accounts[1][0]).raise_for_status().json()
                assert [g["id"] for g in user["groups"]] == [late]
                headers = {"Authorization": "Bearer " + user["token"]}
                previous = client.get(f"/api/groups/{late}/pilot", headers=headers).raise_for_status().json()
                assert previous["state"] == "ended"
                assert all(previous[key] == receipt[key] for key in ("started_at", "wave", "build", "version"))
                withdraw(client, late, headers)
                with sessions() as db:
                    assert db.query(Enrollment.group_id).all() == [(active,)]
                    assert db.query(PilotEvent.group_id).distinct().all() == [(active,)]
                    row, = cohorts(db)["cohorts"]
                    assert (row["started"], row["withdrawn_started"]) == (1, 1)
            auth = check_profiles(client, accounts, {late})
            withdraw(client, active, auth[active])
            check_profiles(client, accounts, {late, active})
            with sessions() as db:
                row, = cohorts(db)["cohorts"]
                assert (row["started"], row["withdrawn_started"]) == (0, 2)
    finally:
        engine.dispose()


def snapshot(db):
    """Compare actual data including duplicate rows and sequence positions."""
    objects = db.execute("""
        SELECT relname, relkind FROM pg_class
        WHERE relnamespace = 'diplom_all'::regnamespace AND relkind IN ('r','S')
    """).fetchall()
    rows = {}
    for name, kind in objects:
        query = ("SELECT last_value,is_called FROM {}" if kind == "S" else
                 "SELECT to_jsonb(t)::text FROM {} t ORDER BY 1")
        rows[name] = db.execute(sql.SQL(query).format(sql.Identifier("diplom_all", name))).fetchall()
    return rows


def drill(root, stack):
    bindir = Path(pgserver.__file__).parent / "pginstall/bin"
    for key in list(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    source, destination, vault = (root / name for name in ("source", "destination", "vault"))
    vault.mkdir(mode=0o700)
    for path in (source, destination):
        path.mkdir()
        cluster = pgserver.get_server(str(path))
        stack.callback(cluster.cleanup)
        if cluster.get_uri() != f"postgresql://postgres:@/postgres?host={path}":
            raise RuntimeError("Expected disposable PostgreSQL on a private Unix socket")
    url = f"postgresql+psycopg://postgres@/postgres?host={source}"
    os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                      JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false", PILOT_ENABLED="true",
                      APP_BUILD="restore-test", PILOT_BUILD="restore-test", PILOT_WAVE="dry_run",
                      PILOT_VERSION="draft-local", PILOT_TERMS="Синтетическая репетиция",
                      PILOT_LIVE_APPROVED="false", PUSH_ENABLED="false", PUSH_SEND_ENABLED="false")
    with chdir(root):
        from app.config import settings
    if settings.database_url != url or settings.db_schema != "diplom_all":
        raise RuntimeError("Expected the disposable source")
    command.upgrade(Config("alembic.ini"), "head")
    from app.main import app
    with TestClient(app) as client:
        accounts = seed(client)
        families = [a[1] for a in accounts]
        check_profiles(client, accounts, set())
    with psycopg.connect(host=str(source), dbname="postgres", user="postgres") as db:
        before = snapshot(db)
        assert len(set(families)) == len(before["user_group"]) == 2
        assert len(before["purchase_event"]) >= 2 and len(before["stock_action"]) == 2
        assert len(before["pilot_event"]) >= 2 and len(before["pilot_enrollment"]) == 2
        assert len(before["pilot_document_set"]) == 1 and len(before["pilot_decision"]) == 16
        assert not before["pilot_withdrawals"]
        revision, = db.execute("SELECT version_num FROM diplom_all.alembic_version").fetchone()

    env = dict(PATH=f"{bindir}:/usr/bin:/bin", HOME=str(root), PGHOST=str(source),
               PGPORT="5432", PGUSER="postgres", PGDATABASE="postgres")
    job = [sys.executable, "-B", "tools/pilot_backup.py", vault]
    result = subprocess.run(job, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    archive = vault / result.stdout.strip()
    assert archive.stat().st_mode & 0o777 == 0o700
    assert (archive / "database.dump").stat().st_mode & 0o777 == 0o600
    def expect_failure(**override):
        bad = subprocess.run(job, env=env | override, capture_output=True, timeout=10)
        assert bad.returncode != 0 and list(vault.iterdir()) == [archive]

    expect_failure(PGHOST="")
    expect_failure(PGDATABASE="missing_db")
    expect_failure(PGDATABASE="postgresql:///postgres")
    vault.chmod(0o750)
    expect_failure()
    vault.chmod(0o700)
    lock = os.open(vault, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        expect_failure()
    finally:
        os.close(lock)
    subprocess.run(["sha256sum", "--check", "SHA256SUMS"], cwd=archive, env=env, check=True)

    # The archive already exists when family B withdraws on the source.
    with TestClient(app) as client:
        auth = check_profiles(client, accounts, set())
        late = families[1]
        enrollment = client.get(f"/api/groups/{late}/pilot", headers=auth[late]).raise_for_status().json()
        withdraw(client, late, auth[late])
        check_profiles(client, accounts, {late})
        receipt = {k: enrollment[k] for k in ("started_at", "wave", "build", "version")}
        receipt["group_id"] = late

    started = datetime.now(timezone.utc)
    clock = time.monotonic()
    with psycopg.connect(host=str(destination), dbname="postgres", user="postgres") as db:
        assert db.execute("SELECT to_regnamespace('diplom_all')").fetchone() == (None,)
        subprocess.run(["pg_restore", "--no-password", "--single-transaction", "--no-owner",
                        "--no-privileges", "--dbname=postgres", archive / "database.dump"],
                       env=env | {"PGHOST": str(destination)}, check=True)
        elapsed = time.monotonic() - clock
        after = snapshot(db)
        assert before.keys() == after.keys()
        for name, rows in before.items():
            assert rows == after[name], name
        verify_restored(destination, accounts, receipt)
        final = snapshot(db)
        assert not final["pilot_event"] and not final["pilot_enrollment"]
        assert final["pilot_document_set"] == before["pilot_document_set"]
        assert len(final["pilot_decision"]) == 20  # Two mandatory permissions per participant revoked.
        assert final["purchase_event"] == before["purchase_event"]
        assert final["stock_action"] == before["stock_action"]
        assert db.execute("SELECT started_count FROM diplom_all.pilot_withdrawals").fetchall() == [(2,)]
    with psycopg.connect(host=str(source), dbname="postgres", user="postgres") as db:
        assert db.execute("SELECT group_id FROM diplom_all.pilot_enrollment").fetchall() == [(families[0],)]
        assert db.execute("SELECT started_count FROM diplom_all.pilot_withdrawals").fetchall() == [(1,)]
    print(f"OK: started={started.isoformat()} restore={elapsed:.3f}s revision={revision} "
          f"families=2 purchase_events={len(before['purchase_event'])} objects={len(before)} "
          f"archive_consents=2 archive_events={len(before['pilot_event'])} "
          f"late_withdrawal=1 new_withdrawal=1 verified={datetime.now(timezone.utc).isoformat()}")


if __name__ == "__main__":
    if not __debug__ or any(k == "app" or k.startswith("app.") for k in sys.modules):
        raise RuntimeError("Run in a clean process with assertions enabled")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        drill(Path(tmp).resolve(), cleanup)
