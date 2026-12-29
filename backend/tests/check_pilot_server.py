"""Real loopback smoke test, without a browser or a pre-existing API."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import tempfile
import time


HOST = "127.0.0.1"
COMMAND = Path(__file__).resolve().parents[1] / "tools/pilot-local.sh"


def request(port, path, *, body=None, headers=None, status=200):
    conn = HTTPConnection(HOST, port, timeout=4)
    try:
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body),
                     {"Content-Type": "application/json", **(headers or {})})
        result = conn.getresponse()
        assert result.status == status, (path, result.status)
        data = result.read()
        if result.getheader("Content-Type", "").startswith("application/json"):
            return json.loads(data)
        return data
    finally:
        conn.close()


@contextmanager
def running(port, password=None):
    with tempfile.TemporaryFile() as log:
        args = ["bash", COMMAND, "--port", str(port)]
        if password:
            args.append("--pilot")
        child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=log, stderr=log,
                                 env=dict(os.environ, VITE_API_URL="https://unused.invalid"))
        try:
            if password:
                child.stdin.write((password + "\n").encode())
            child.stdin.close()
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError("Local server stopped before readiness")
                try:
                    info = request(port, "/api/health/ready")
                    break
                except ConnectionRefusedError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Local server timeout")
            assert info["status"] == "ok" and info["wave"] == "dry_run"
            assert info["build"] == "local-dry-run" and info["revision"]
            yield info
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGTERM if password else signal.SIGINT)
                child.wait(timeout=30)
            log.seek(0)
            output = log.read()
            assert not password or password.encode() not in output
            assert b"postgresql://" not in output and b"JWT_SECRET=" not in output
        assert child.returncode == 0
        with socket.socket() as probe:
            assert probe.connect_ex((HOST, port)) != 0, "Port still in use after shutdown"


def check():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    password = secrets.token_urlsafe(24)
    account = {"login": "dryrun", "password": password}
    with running(port, password) as info:
        html = request(port, "/")
        asset = re.search(rb'src="(/assets/[^"]+\.js)"', html).group(1).decode()
        js = request(port, asset)
        assert js and js != html and b"unused.invalid" not in js
        nav = {"Accept": "text/html"}
        assert request(port, "/settings", headers=nav) == html
        assert request(port, "/sw.js") != html
        request(port, "/assets/no-such.js", headers=nav, status=404)
        request(port, "/api/no-such-route", headers=nav, status=404)
        assert request(port, "/api/health")["schema"] == "diplom_all"
        user = request(port, "/api/auth/login", body=account)
        group = user["groups"][0]["id"]
        headers = {"Authorization": "Bearer " + user["token"]}
        pilot = request(port, f"/api/groups/{group}/pilot", headers=headers)
        assert pilot["wave"] == "dry_run" and pilot["state"] == "invited"
        push = request(port, f"/api/groups/{group}/push", headers=headers)
        assert push == {"enabled": False, "public_key": None}
    with running(port) as fresh:
        assert fresh == info
        request(port, "/api/auth/register", body=account, status=201)
    print("OK", info["revision"], "web, SPA, API, dry_run, SIGTERM, clean restart, SIGINT")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    check()
