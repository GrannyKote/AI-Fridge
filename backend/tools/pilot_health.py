"""Optional ADM-05 publisher for trusted jobs only, not an HTTP endpoint.

PD_HEALTH_DIR: dedicated absolute directory owned by the publisher (0750),
group-readable by API via a read-only mount. Never mount the backup vault.
After the complete isolated restore AND application checks, the scheduler
passes their combined exit code: python tools/pilot_health.py restore EXIT_CODE.
For push pipe only the JSON stdout of send_push.py --send into
python tools/pilot_health.py push. No dry runs or provider details are stored.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile


def publish(job, success, stats=None):
    root = Path(os.environ.get("PD_HEALTH_DIR", ""))
    if job not in ("backup", "restore", "push") or not root.is_absolute() or root.is_symlink():
        raise ValueError
    info = root.stat()
    if info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError
    data = dict(job=job, at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if job == "push":
        if not isinstance(stats, dict) or stats.get("dry_run") is not False or stats.get("disabled"):
            raise ValueError
        for key in ("accepted", "failed", "removed"):
            value = stats.get(key)
            if type(value) is not int or not 0 <= value <= 2**31-1:
                raise ValueError
            data[key] = value
        success = not data["failed"]
    data["status"] = "ok" if success else "failed"
    with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
        tmp = Path(out.name)
        try:
            json.dump(data, out)
            out.flush()
            os.fchmod(out.fileno(), 0o640)
            os.fsync(out.fileno())
            tmp.replace(root / (job + ".json"))
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="job", required=True)
    sub.add_parser("restore").add_argument("exit_code", type=int)
    sub.add_parser("push")
    args = parser.parse_args()
    try:
        if args.job == "restore":
            publish("restore", args.exit_code == 0)
        else:
            payload = sys.stdin.buffer.read(1025)
            if len(payload) > 1024:
                raise ValueError
            publish("push", None, json.loads(payload))
    except (ValueError, OSError, RecursionError):
        sys.exit("Health receipt unavailable")
