"""Create a checked, private PostgreSQL archive. No implicit app configuration."""
import argparse
from contextlib import ExitStack
import fcntl
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


def connection():
    keys = ("PGHOST", "PGPORT", "PGUSER", "PGDATABASE")
    if not all(os.environ.get(k) for k in keys):
        raise ValueError("Specify PGHOST, PGPORT, PGUSER and PGDATABASE")
    env = {k: os.environ[k] for k in keys}
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", env["PGDATABASE"]):
        raise ValueError("Expected a database name, not a connection string")
    if not env["PGPORT"].isdigit() or not 1 <= int(env["PGPORT"]) <= 65535:
        raise ValueError("Invalid PGPORT")
    if not env["PGHOST"].startswith("/"):
        env.update(PGSSLMODE="verify-full", PGGSSENCMODE="disable")
    for key in ("PATH", "HOME", "PGPASSFILE", "PGSSLROOTCERT"):
        if key in os.environ:
            env[key] = os.environ[key]
    return dict(env, PGCONNECT_TIMEOUT="10", LC_ALL="C")


def backup(root):
    env = connection()
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise ValueError("Use an existing absolute private directory")
    with ExitStack() as stack:
        lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, lock)
        info = os.fstat(lock)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Expected a private directory owned by the backup account")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with tempfile.TemporaryDirectory(prefix=".pending-", dir=root) as tmp:
            work = Path(tmp)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            target = root / ("pilot-" + stamp)
            archive = work / "database.dump"
            for args in (
                ["pg_dump", "--no-password", "--format=custom", "--lock-wait-timeout=30s",
                 "--file", archive, "--dbname", env["PGDATABASE"]],
                ["pg_restore", "--file", os.devnull, archive],
            ):
                subprocess.run(args, env=env, check=True, timeout=3600, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with archive.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            with (work / "SHA256SUMS").open("x") as check:
                check.write(f"{digest}  database.dump\n")
                check.flush()
                os.fsync(check.fileno())
            pending = os.open(work, os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, pending)
            os.fsync(pending)
            work.rename(target)
            os.fsync(lock)
            return target.name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    success = False
    try:
        print(backup(args.directory))
        success = True
    except subprocess.CalledProcessError as exc:
        print(f"Backup failed: {exc.cmd[0]} exit {exc.returncode}", file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Backup failed: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)
    finally:
        if os.environ.get("PD_HEALTH_DIR"):
            try:
                from pilot_health import publish
                publish("backup", success)
            except (ImportError, OSError, ValueError):
                print("Health receipt unavailable", file=sys.stderr)
