"""Local on-call check. Reads only fixed PD120 lines from stdin; no datastore or network."""
import argparse
from io import StringIO
import logging
import sys

from app.error_monitor import CLIENT_CODES, ENDPOINT, LOG, SERVER_CODES, install_error_monitor


SIGNALS = {
    f"PD120_ALERT source={source} code={code}"
    for source, codes in (("frontend", CLIENT_CODES), ("backend", SERVER_CODES))
    for code in codes
}


def watch(lines, output):
    seen = set()
    for line in lines:
        signal = line.strip().removeprefix("ERROR:").strip()
        if signal in SIGNALS:
            seen.add(signal)
            print(f"ALERT {signal}", file=output, flush=True)
    return seen


def self_test():
    """Dedicated in-process ASGI app: no real routes, DB, port or production failure switch."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    install_error_monitor(app)

    @app.get("/synthetic")
    def fail():
        raise RuntimeError("synthetic-only@example.invalid")

    sample = StringIO()
    handler = logging.StreamHandler(sample)
    LOG.addHandler(handler)
    try:
        with TestClient(app) as client:
            front = client.post(ENDPOINT, headers={"Sec-Fetch-Site": "same-origin", "X-PD-Error": "runtime"})
            back = client.get("/synthetic")
    finally:
        LOG.removeHandler(handler)
        handler.close()
    lines = sample.getvalue().splitlines()
    expected = {"PD120_ALERT source=frontend code=runtime", "PD120_ALERT source=backend code=exception"}
    if front.status_code != 204 or back.status_code != 500 or len(lines) != 2 or set(lines) != expected:
        return 2
    return 0 if watch(lines, sys.stdout) == expected else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="Run isolated synthetic failures; 0 on success")
    if parser.parse_args().self_test:
        sys.exit(self_test())
    sys.exit(1 if watch(sys.stdin, sys.stdout) else 0)
