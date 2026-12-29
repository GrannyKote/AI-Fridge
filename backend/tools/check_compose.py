"""Called by compose-smoke.sh for a newly-created, disposable loopback stack."""
import json
import os
import re
import secrets
import sys
import time
import urllib.request
from pathlib import Path


def check(endpoint, mode):
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]+", endpoint) or mode not in ("base", "all"):
        raise ValueError("Expected disposable stack")
    origin = "http://" + endpoint
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def api(path, data=None, token=None, upload=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        payload = json.dumps(data).encode() if data is not None else None
        if upload:
            mime, raw = upload
            boundary = secrets.token_hex(24)
            headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
            payload = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="sample"\r\n'
                       f'Content-Type: {mime}\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode()
        req = urllib.request.Request(origin + "/api/" + path, data=payload, headers=headers)
        with opener.open(req, timeout=32) as response:
            return json.load(response)

    for attempt in range(20):
        try:
            with opener.open(origin + "/", timeout=4) as response:
                assert b'id="root"' in response.read()
            assert api("health")["status"] == "ok"
            break
        except OSError:
            if attempt == 19:
                raise
            time.sleep(1)
    user = api("auth/register", {"login": "smoke" + secrets.token_hex(5),
                                 "password": secrets.token_urlsafe(18)})
    group = f"groups/{user['groups'][0]['id']}/"
    assert api(group + "products", token=user["token"]) == []
    assert api(group + "recognition/status", token=user["token"])["appearance"] == (mode == "all")
    assert api(group + "speech/status", token=user["token"])["available"] == (mode == "all")
    print("OK: Caddy -> Nginx -> API -> PostgreSQL; empty test family; ML and speech flags:", mode)
    if os.getenv("PD_SMOKE_MEDIA") != "1":
        return
    # Use only generated fixtures. No user photos or recordings.
    sys.path[:0] = [str(Path(__file__).resolve().parents[1] / name) for name in ("tests", ".")]
    from test_receipt_photo_98 import jpeg
    token = user["token"]
    if mode == "all":
        from test_speech import synthetic_phrase
        speech = api(group + "speech", token=token, upload=("audio/wav", synthetic_phrase()))
        assert "картошки" in speech["text"].lower()
        print("OK: synthetic Russian speech -> nonempty draft with keyword")
    draft = api(group + "recognition/receipt", token=token, upload=("image/jpeg", jpeg(4)))
    assert draft["receipt_total"] == 221.80
    assert [(i["name"], i["quantity"], i["unit"], i["price"]) for i in draft["items"]] == [
        ("Молоко", 1800, "мл", 179.80), ("Рис", .3, "кг", 42)]
    assert api(group + "products", token=token) == []
    units = {u["name"]: u["id"] for u in api("units", token=token)}
    rows = [dict(name=i["name"], quantity=i["quantity"], unit_id=units[i["unit"]],
                 price=i["price"], category=category, best_before=None)
            for i, category in zip(draft["items"], ["Молочные", "Крупы и макароны"])]
    for replay in (False, True):
        result = api(group + "products/import", {"operation_id": draft["operation_id"], "items": rows}, token)
        assert result == {"added": 2, "replayed": replay}
        assert len(api(group + "products", token=token)) == 2
    print("OK: faint JPEG -> 2 rows, 221.80; preview is read-only; replay does not duplicate")


if __name__ == "__main__":
    check(*sys.argv[1:])
