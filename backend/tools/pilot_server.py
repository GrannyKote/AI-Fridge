"""Disposable loopback-only pilot rehearsal. Never accept a DSN or external build."""
import argparse
from contextlib import chdir, closing
from datetime import datetime, timezone
import getpass
from hashlib import sha256
import logging
import os
from pathlib import Path
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile

import pgserver
import uvicorn
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteError
from starlette.middleware.trustedhost import TrustedHostMiddleware

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend/app"
HOST = "127.0.0.1"


def build_id(dist):
    """Identify the JS and API actually staged, including uncommitted changes."""
    digest = sha256()
    for root, pattern in ((dist, "*"), (BACKEND / "app", "*.py"),
                          (BACKEND / "alembic", "*.py"), (BACKEND / "tools", "pilot_server.py")):
        for path in sorted(root.rglob(pattern)):
            if path.is_file() and not path.is_symlink():
                digest.update(path.relative_to(root).as_posix().encode() + b"\0")
                digest.update(sha256(path.read_bytes()).digest())
    return "local-dry-run-" + digest.hexdigest()[:16]


def local_tls(work):
    cert, key = work / "loopback.crt", work / "loopback.key"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
        "-addext", "basicConstraints=critical,CA:FALSE", "-addext", "extendedKeyUsage=serverAuth",
        "-out", cert, "-keyout", key,
    ], check=True, timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
       stderr=subprocess.DEVNULL)
    return {"ssl_certfile": str(cert), "ssl_keyfile": str(key)}


def build(work):
    # No npm lifecycle scripts, project .env files or writes to the shared dist.
    web = work / "web"
    web.mkdir()
    for name in ("index.html", "package.json", "vite.config.js"):
        shutil.copyfile(FRONTEND / name, web / name)
    for name in ("public", "src"):
        shutil.copytree(FRONTEND / name, web / name, ignore=shutil.ignore_patterns(".env*"))
    (web / "node_modules").symlink_to(FRONTEND / "node_modules", target_is_directory=True)
    subprocess.run(["node", "node_modules/vite/bin/vite.js", "build", "--logLevel", "error"],
                   cwd=web, check=True, timeout=180, stdin=subprocess.DEVNULL)
    dist = web / "dist"
    if not (dist / "index.html").is_file() or not list((dist / "assets").glob("*.js")):
        raise RuntimeError("Missing web build")
    return dist


class Web(StaticFiles):
    async def get_response(self, path, scope):
        if path.split("/", 1)[0] == "api":
            raise HTTPException(404)
        try:
            return await super().get_response(path, scope)
        except StarletteError as error:
            if (error.status_code != 404 or Path(path).suffix or path.startswith("assets/")
                    or "text/html" not in Request(scope).headers.get("accept", "")):
                raise
            return await super().get_response("index.html", scope)


def invite(app, password, version):
    from app.database import SessionLocal
    from assign_pilot import assign

    with TestClient(app, base_url=f"http://{HOST}") as client:
        user = client.post("/api/auth/register", json={"login": "dryrun", "password": password})
        user.raise_for_status()
        with SessionLocal.begin() as db:
            assign(db, user.json()["groups"][0]["id"], wave="dry_run", build=version,
                   now=datetime.now(timezone.utc), apply=True)


def serve(work, sock, cluster, dist, password, https):
    uri = cluster.get_uri()
    if uri != f"postgresql://postgres:@/postgres?host={work}/db":
        raise RuntimeError("Expected private pgserver socket")
    url = uri.replace("postgresql://", "postgresql+psycopg://")
    version = build_id(dist)
    os.environ.update(DATABASE_URL=url, POSTGRES_HOST="", DB_SCHEMA="diplom_all",
                      JWT_SECRET=secrets.token_urlsafe(48), COMMERCIAL_ACCESS="false",
                      APP_BUILD=version, PILOT_BUILD=version, PILOT_WAVE="dry_run",
                      PILOT_ENABLED="true", PILOT_LIVE_APPROVED="false",
                      PUSH_ENABLED="false", PUSH_SEND_ENABLED="false",
                      PILOT_VERSION="draft-local", CORS_ORIGIN_REGEX="^$", CORS_ORIGINS="[]",
                      PILOT_TERMS="Только репетиция с вымышленными данными. Не вводите личные данные.")
    from app.config import settings
    if (settings.database_url != url or settings.db_schema != "diplom_all"
            or settings.pilot_live_approved or settings.push_enabled
            or getattr(settings, "push_send_enabled", False)):
        raise RuntimeError("Unsafe local configuration")
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    command.upgrade(cfg, "head")
    from app.database import engine
    from app.main import app
    from app.services.pilot import pilot_enabled

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])

    @app.get("/api/health/ready", include_in_schema=False)
    def ready():
        with engine.connect() as db:
            current = db.scalar(text("SELECT version_num FROM diplom_all.alembic_version"))
        if not pilot_enabled() or current != head or not (dist / "index.html").is_file():
            raise HTTPException(503)
        return {"status": "ok", "revision": current, "schema": settings.db_schema,
                "wave": "dry_run", "build": version, "https": https}

    app.mount("/", Web(directory=dist, html=True))
    try:
        run_api(app, ready, work, sock, password, https, version, head)
    finally:
        engine.dispose()


def run_api(app, ready, work, sock, password, https, version, head):
    if password:
        invite(app, password, version)
    ready()
    tls = local_tls(work) if https else {}
    config = uvicorn.Config(app, proxy_headers=False, access_log=False, **tls,
                            log_level="warning", timeout_graceful_shutdown=3)
    config.load()
    if https:
        Path(tls["ssl_keyfile"]).unlink()
        print(f"Certificate: {tls['ssl_certfile']}", flush=True)
    scheme = "https" if https else "http"
    print(f"Alerts: {work / 'alerts.log'}", flush=True)
    print(f"Local dry_run: {scheme}://{HOST}:{sock.getsockname()[1]} "
          f"(revision {head}, build {version})", flush=True)
    log = logging.getLogger("uvicorn.error.pd120")
    with closing(logging.FileHandler(work / "alerts.log", mode="x", encoding="utf8")) as alerts:
        alerts.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        log.addHandler(alerts)
        try:
            uvicorn.Server(config).run(sockets=[sock])
        finally:
            log.removeHandler(alerts)


def main(*, container=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18439)
    parser.add_argument("--https", action="store_true", help="One-day certificate for 127.0.0.1")
    parser.add_argument("--pilot", action="store_true", help="Invite the synthetic dryrun profile")
    args = parser.parse_args()
    if container and args.https:
        parser.error("HTTPS rehearsal is loopback-only, not a container listener")
    if not 1024 <= args.port <= 65535:
        parser.error("Choose a local port between 1024 and 65535")
    if any(k == "app" or k.startswith("app.") for k in sys.modules):
        raise RuntimeError("Expected fresh interpreter")
    if container and not Path("/.dockerenv").is_file():
        raise RuntimeError("Expected the dedicated rehearsal container")
    password = None
    if args.pilot:
        password = (getpass.getpass("Одноразовый пароль dryrun: ") if sys.stdin.isatty()
                    else sys.stdin.readline().rstrip("\r\n"))
        if not 12 <= len(password) <= 128:
            parser.error("Expected a disposable password of 12–128 characters")
    path = os.environ["PATH"]
    os.environ.clear()
    os.environ.update(PATH=path, LANG="C.UTF-8")
    os.umask(0o077)
    with socket.socket() as sock, tempfile.TemporaryDirectory(prefix="pd-local-") as tmp:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0" if container else HOST, args.port))
        work = Path(tmp).resolve()
        os.environ["HOME"] = str(work)
        with chdir(work):
            dist = Path("/srv/static") if container else build(work)
            cluster = pgserver.get_server(str(work / "db"))
            try:
                serve(work, sock, cluster, dist, password, args.https)
            finally:
                cluster.cleanup()


def run(*, container=False):
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        main(container=container)
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        sys.exit(f"Local rehearsal stopped: {type(exc).__name__}")


if __name__ == "__main__":
    run()
