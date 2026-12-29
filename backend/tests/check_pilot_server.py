"""Real loopback smoke test, without a browser or a pre-existing API."""
from contextlib import contextmanager
from functools import partial
from http.client import HTTPConnection, HTTPSConnection
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import ssl
import subprocess
import tempfile
import time


HOST = "127.0.0.1"
COMMAND = Path(__file__).resolve().parents[1] / "tools/pilot-local.sh"


def send(port, path, *, body=None, headers=None, status=200, context=None):
    conn = (HTTPSConnection(HOST, port, timeout=4, context=context) if context
            else HTTPConnection(HOST, port, timeout=4))
    try:
        conn.request("GET" if body is None else "POST", path,
                     body if body is None or isinstance(body, bytes) else json.dumps(body),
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
def running(port, password=None, *, https=False):
    with tempfile.TemporaryFile() as log:
        args = ["bash", COMMAND, "--port", str(port)]
        if password:
            args.append("--pilot")
        if https:
            args.append("--https")
        certificate = None
        request = send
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
                if https and certificate is None:
                    lines = os.pread(log.fileno(), 1_000_000, 0).decode()
                    match = re.search(r"^Certificate: (.+)\n", lines, re.M)
                    if not match:
                        time.sleep(0.2)
                        continue
                    certificate = Path(match[1])
                    assert certificate.stat().st_mode & 0o077 == 0
                    assert not certificate.with_suffix(".key").exists()
                    request = partial(send, context=ssl.create_default_context(cafile=certificate))
                try:
                    info = request(port, "/api/health/ready")
                    break
                except ConnectionRefusedError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Local server timeout")
            assert info["status"] == "ok" and info["wave"] == "dry_run"
            assert re.fullmatch("local-dry-run-[0-9a-f]{16}", info["build"])
            assert info["revision"] and info["schema"] == "diplom_all" and info["https"] == https
            yield info, request, certificate
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGTERM if password else signal.SIGINT)
                child.wait(timeout=30)
            log.seek(0)
            output = log.read()
            assert not password or password.encode() not in output
            assert b"postgresql://" not in output and b"JWT_SECRET=" not in output
        assert child.returncode == 0
        if certificate:
            assert not certificate.parent.exists()
        with socket.socket() as probe:
            assert probe.connect_ex((HOST, port)) != 0, "Port still in use after shutdown"


def check():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    password = secrets.token_urlsafe(24)
    account = {"login": "dryrun", "password": password}
    with running(port, password, https=True) as (info, request, certificate):
        try:
            send(port, "/api/health/ready", context=ssl.create_default_context())
        except ssl.SSLCertVerificationError:
            pass
        else:
            raise AssertionError("The ephemeral certificate must not be globally trusted")
        result = subprocess.check_output(["curl", "--disable", "--noproxy", "*", "--cacert",
                                          certificate, "--max-time", "5", "-fsS",
                                          f"https://{HOST}:{port}/api/health/ready"])
        assert json.loads(result) == info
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
        assert pilot["build"] == info["build"]
        push = request(port, f"/api/groups/{group}/push", headers=headers)
        assert push == {"enabled": False, "public_key": None}
        request(port, "/api/monitor/frontend", body=b"", status=204, headers={
            "Sec-Fetch-Site": "same-origin", "X-PD-Error": "render"})
        alerts = (certificate.parent / "alerts.log").read_text()
        assert "PD120_ALERT source=frontend code=render" in alerts
        assert password not in alerts and user["token"] not in alerts
    with running(port) as (fresh, request, _):
        assert fresh["revision"] == info["revision"]
        request(port, "/api/auth/register", body=account, status=201)
    print("OK", info["revision"], info["build"], "HTTPS, curl, alerts, dry_run, SPA, HTTP restart, stop")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    check()
