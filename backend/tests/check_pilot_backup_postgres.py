"""Exercise the operational backup command on two disposable pgserver clusters."""
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

import pgserver
import psycopg
from psycopg import sql
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


def seed(client):
    gram = next(u["id"] for u in client.get("/api/units").json() if u["name"] == "г")
    place = client.get("/api/places").json()[0]["id"]
    accounts = []
    for name, amount in (("Рис", 350), ("Гречка", 750)):
        credentials = dict(login="drill" + secrets.token_hex(5), password=secrets.token_urlsafe(18))
        account = client.post("/api/auth/register", json=credentials).raise_for_status().json()
        gid = account["groups"][0]["id"]
        path = f"/api/groups/{gid}"
        headers = {"Authorization": "Bearer " + account["token"]}
        item = client.post(path + "/purchases", headers=headers, json=dict(
            name=name, category="Крупы и макароны", unit_id=gram, quantity=amount)
        ).raise_for_status().json()
        client.post(path + "/purchase/checkout", headers=headers, json=dict(
            operation_id=secrets.token_hex(16), items=[dict(
                id=item["id"], storage_place_id=place, quantity=amount, price=100,
                best_before="2099-01-01")])).raise_for_status()
        accounts.append((credentials, gid, name, amount))

    for credentials, gid, name, amount in accounts + accounts[:1]:
        user = client.post("/api/auth/login", json=credentials).raise_for_status().json()
        assert [g["id"] for g in user["groups"]] == [gid]
        rows = client.get(f"/api/groups/{gid}/products", headers={
            "Authorization": "Bearer " + user["token"]}).raise_for_status().json()
        assert [(r["name"], r["remaining"]) for r in rows] == [(name, amount)]
    return [a[1] for a in accounts]


def seed_pilot(db, active, withdrawn):
    """Backup fixture only. Consent/withdrawal workflows have their own API tests."""
    db.execute("SET LOCAL search_path = diplom_all")
    db.execute("""UPDATE user_group SET access_source='RESEARCH', pilot_assigned_wave='dry_run',
                  pilot_withdrawn=(id=%s) WHERE id IN (%s, %s)""", (withdrawn, active, withdrawn))
    db.execute("""
        INSERT INTO pilot_enrollment
            (group_id,user_id,wave,build,version,terms_digest,consent_at,started_at)
        SELECT id_user_group,id_user,'dry_run','test','v1',repeat('0',64),
               now()-interval '2 hours',now()-interval '1 hour'
        FROM user_group_user WHERE id_user_group=%s
    """, (active,))
    db.execute("""
        INSERT INTO pilot_event (group_id,kind,source_id,cycle_id,at,assistance)
        SELECT group_id,'cycle_completed',cycle_id,cycle_id,created_at,'none'
        FROM stock_action WHERE group_id=%s AND kind='purchase'
    """, (active,))
    db.execute("""INSERT INTO pilot_withdrawals (wave,build,version,started_count)
                  VALUES ('dry_run','test','v1',1)""")
    db.commit()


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
                      JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false", PILOT_ENABLED="false")
    from app.config import settings
    if settings.database_url != url or settings.db_schema != "diplom_all":
        raise RuntimeError("Expected the disposable source")
    command.upgrade(Config("alembic.ini"), "head")
    from app.main import app
    with TestClient(app) as client:
        families = seed(client)
    with psycopg.connect(host=str(source), dbname="postgres", user="postgres") as db:
        seed_pilot(db, *families)
        before = snapshot(db)
        assert len(set(families)) == len(before["user_group"]) == 2
        assert len(before["purchase_event"]) >= 2 and len(before["stock_action"]) == 2
        assert len(before["pilot_event"]) == len(before["pilot_enrollment"]) == 1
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
        assert db.execute("SELECT group_id FROM diplom_all.pilot_enrollment").fetchall() == [(families[0],)]
        assert db.execute("SELECT id FROM diplom_all.user_group WHERE pilot_withdrawn").fetchall() == [(families[1],)]
        assert db.execute("SELECT started_count FROM diplom_all.pilot_withdrawals").fetchall() == [(1,)]
    print(f"OK: started={started.isoformat()} restore={elapsed:.3f}s revision={revision} "
          f"families=2 purchase_events={len(before['purchase_event'])} objects={len(before)} "
          f"consents=1 pilot_events=1 withdrawals=1 verified={datetime.now(timezone.utc).isoformat()}")


if __name__ == "__main__":
    if not __debug__ or any(k == "app" or k.startswith("app.") for k in sys.modules):
        raise RuntimeError("Run in a clean process with assertions enabled")
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
        drill(Path(tmp).resolve(), cleanup)
