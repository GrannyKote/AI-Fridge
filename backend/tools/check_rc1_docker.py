"""RC1: run once against a labelled, empty 0053 Compose project. See docs/79_RC1_DOCKER.md."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir
from datetime import datetime, timezone
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch


class Refused(Exception):
    """Only fixed messages are safe to display. Never print HTTP or Docker payloads."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def query(docker, postgres, sql):
    return docker("exec", postgres, "psql", "-XAt", "-U", "postgres", "-d", "diplom", "-c", sql)


def preflight(project, docker):
    require(re.fullmatch(r"pdrc1-[0-9a-f]{16}", project), "Expected a fresh pdrc1 project")
    services = {"postgres", "backend", "frontend", "caddy", "ml", "ocr"}
    ids = docker("ps", "-aq", "--no-trunc", "--filter", "label=com.docker.compose.project=" + project,
                 "--filter", "label=org.produktydoma.rc1=" + project).splitlines()
    require(len(ids) == len(services), "Expected six disposable containers")
    # Inspect only routing and mount metadata, never Config.Env.
    template = ('{{.Id}} {{index .Config.Labels "com.docker.compose.service"}} {{.State.Running}} '
                '{{json .NetworkSettings.Ports}} {{range .Mounts}}{{.Name}},{{end}}')
    containers = {}
    volume = project + "_postgres_data"
    for line in docker("inspect", "--format", template, *ids).splitlines():
        container_id, service, running, raw, *mounts = line.split()
        require(service in services and running == "true", "Unexpected or inactive service")
        containers[service] = container_id
        published = {k: v for k, v in json.loads(raw).items() if v}
        if service == "caddy":
            require(set(published) == {"80/tcp"} and len(published["80/tcp"]) == 1, "Unexpected ports")
            binding = published["80/tcp"][0]
            port = int(binding["HostPort"])
            require(binding["HostIp"] == "127.0.0.1" and 1024 <= port <= 65535, "Not loopback")
        else:
            require(not published, "Published internal service")
        if service == "postgres":
            require(mounts == [volume + ","], "Unexpected database mount")
    require(set(containers) == services, "Incomplete stack")
    fmt = '{{index .Labels "org.produktydoma.rc1"}} {{.CreatedAt}}'
    label, created = docker("volume", "inspect", "--format", fmt, volume).split()
    age = datetime.now(timezone.utc) - datetime.fromisoformat(created.replace("Z", "+00:00"))
    require(label == project and -60 <= age.total_seconds() < 1800, "Not a new RC1 volume")
    flags = """import os
e = os.environ
print(all(e.get(k) == 'false' for k in ('PILOT_ENABLED','PILOT_LIVE_APPROVED','PUSH_ENABLED','PUSH_SEND_ENABLED'))
      and e.get('PD_HYBRID_OCR') == '1' and e.get('POSTGRES_HOST') == 'postgres'
      and not e.get('DATABASE_URL'))"""
    require(docker("exec", containers["backend"], "python", "-B", "-c", flags) == "True",
            "Unsafe backend configuration")
    sql = ('SELECT version_num, (SELECT count(*) FROM diplom_all."user"), '
           '(SELECT count(*) FROM diplom_all.pantry_import) FROM diplom_all.alembic_version')
    state = query(docker, containers["postgres"], sql)
    require(state == "0053|0|0", "Expected empty 0053 database; do not reuse this stack")
    return port, containers["backend"], containers["postgres"]


def check(port, backend, postgres, docker):
    base = Path(__file__).resolve().parents[1]
    # The fixture module also imports application models. Never load local settings.
    with TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, {}, clear=True):
        sys.path[:0] = [str(base / "tests"), str(base)]
        try:
            from test_receipt_photo_98 import jpeg
        finally:
            del sys.path[:2]

    photo = jpeg(4)
    probe = """from app.services.appearance import _exchange
from app.services.receipt_hybrid import _request
from PIL import Image
from io import BytesIO
import sys
print(_exchange(bytes(range(256))*588) == {'name': None},
      bool(_request(Image.open(BytesIO(sys.stdin.buffer.read())).convert('L')).strip()))"""
    require(docker("exec", "-i", backend, "python", "-B", "-c", probe, data=photo) == "True True",
            "ML or OCR round trip failed")
    print("OK: six services, empty 0053, ML and OCR socket")
    token = None

    def api(path, data=None, *, upload=False, status=200):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        body = None if data is None else json.dumps(data).encode()
        if upload:
            boundary = secrets.token_hex(16)
            headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="rc.jpg"\r\n'
                    'Content-Type: image/jpeg\r\n\r\n').encode() + photo + f'\r\n--{boundary}--\r\n'.encode()
        # No proxy, redirects, external URLs or credentials supplied by the caller.
        conn = HTTPConnection("127.0.0.1", port, timeout=60)
        try:
            conn.request("POST" if body else "GET", path, body, headers)
            response = conn.getresponse()
            require(response.status == status, f"Expected HTTP {status}, got {response.status}")
            raw = response.read()
            return raw if path == "/" else json.loads(raw)
        finally:
            conn.close()

    require(b'id="root"' in api("/") and api("/api/health")["status"] == "ok", "UI/API unavailable")
    user = api("/api/auth/register", dict(login="rc" + secrets.token_hex(6),
                                          password=secrets.token_urlsafe(20)), status=201)
    token = user["token"]
    group = f"/api/groups/{user['groups'][0]['id']}/"
    products, actions = group + "products", group + "stock-actions"
    require(api(group + "recognition/status")["appearance"], "ML unavailable")
    recognize = group + "recognition/receipt"
    draft = api(recognize, upload=True)
    expected = [("Молоко", 1800, "мл", 179.80), ("Рис", 0.3, "кг", 42)]
    require(draft["receipt_total"] == 221.80 and [
        (r["name"], r["quantity"], r["unit"], r["price"]) for r in draft["items"]
    ] == expected, "Unexpected JPEG recognition")
    require(api(products) == api(actions) == [], "Preview wrote stock")
    units = {u["name"]: u["id"] for u in api("/api/units")}
    rows = [dict(name=r["name"], quantity=r["quantity"], price=r["price"], unit_id=units[r["unit"]],
                 category=category, best_before=None)
            for r, category in zip(draft["items"], ("Молочные", "Крупы и макароны"))]
    payload = dict(operation_id=draft["operation_id"], items=rows, receipt=True)

    def submit(status=200, **extra):
        return api(products + "/import", {**payload, **extra}, status=status)

    def stock():
        require(sorted((r["name"], r["remaining"], r["unit"], r["price"]) for r in api(products)) == expected,
                "Incorrect stock")

    for replay in (False, True):
        require(submit() == dict(added=2, replayed=replay), "Incorrect replay")
        stock()
    original, = api(actions)
    require(len(original["lines"]) == 2 and all(r["receipt"] for r in original["lines"]), "Not a receipt")
    print("OK: synthetic JPEG 221.80, read-only preview, two items, one action, replay")

    def undo(action, status=200):
        api(f"{actions}/{action}/undo", {}, status=status)

    first = original["id"]
    undo(first)
    undo(first, 409)
    require(api(recognize, upload=True)["operation_id"] == payload["operation_id"], "Changed receipt identity")
    require(submit(409)["detail"] == dict(code="receipt_undone", action_id=first), "Incorrect conflict")
    submit(409, restore_action_id=first + 1)
    require(api(products) == [], "Unconfirmed restore")
    barrier = Barrier(2)

    def restore(_):
        barrier.wait(timeout=10)
        return submit(restore_action_id=first)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(restore, range(2)))
    require(sorted(results, key=lambda r: r["replayed"]) == [dict(added=2, replayed=b) for b in (False, True)],
            "Concurrent restore was not idempotent")
    stock()
    latest, old = api(actions)
    require(old["id"] == first and old["undone_at"] and not latest["undone_at"], "Incorrect action history")
    undo(latest["id"])
    submit(409, restore_action_id=first)
    require(api(products) == [], "Stale restore changed stock")
    require(submit(restore_action_id=latest["id"]) == dict(added=2, replayed=False), "Latest restore failed")
    stock()
    link = query(docker, postgres, """
        SELECT count(*), count(a.id) FILTER (WHERE a.undone_at IS NULL AND
          a.id = (SELECT max(id) FROM diplom_all.stock_action))
        FROM diplom_all.pantry_import i LEFT JOIN diplom_all.stock_action a
          ON a.id = i.receipt_action_id AND a.group_id = i.group_id""")
    require(link == "1|1", "Import is not linked to the latest active action")
    print("OK: undo, 409 receipt_undone, atomic concurrent restore, stale action blocked, 0053 link")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--project", required=True)
    args.add_argument("--desktop", action="store_true", help="Windows Docker Desktop from WSL")
    options = args.parse_args()
    cli = ["docker.exe", "--context", "desktop-linux"] if options.desktop else ["docker", "--context", "default"]

    def docker(*cmd, data=None):
        result = subprocess.run([*cli, *cmd], input=data, capture_output=True, check=True, timeout=45)
        return result.stdout.decode().strip()

    try:
        port, backend, postgres = preflight(options.project, docker)
        check(port, backend, postgres, docker)
    except Refused as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit("RC1 smoke failed: " + type(exc).__name__)


if __name__ == "__main__":
    main()
