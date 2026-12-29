"""Optional second opinion for paper receipts only."""
from decimal import Decimal
import os
import socket
import struct
import time

from PIL import ImageOps

from .recognition import preview, Unreadable


def _score(text):
    try:
        draft = preview("receipt", text)
    except Unreadable:
        return (False, 0, 0)
    rows = draft["items"]
    priced = [r for r in rows if r["price"] is not None]
    complete = sum(bool(r["quantity"] and r["unit"]) for r in priced)
    total = draft.get("receipt_total")
    matched = bool(priced and len(priced) == len(rows) and total is not None and
                   sum(Decimal(str(r["price"])) for r in priced) == Decimal(str(total)))
    return matched, complete, len(priced)


def _request(image):
    w, h = image.size
    if image.mode != "L" or min(w, h) < 32 or max(w, h) > 2900 or w*h > 8_300_000:
        raise ValueError
    deadline = time.monotonic() + 15
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(.5)
        conn.connect(os.getenv("PD_OCR_SOCKET", "/run/pd-ocr/ocr.sock"))
        conn.settimeout(2)
        conn.sendall(struct.pack("!II", w, h) + ImageOps.autocontrast(image).tobytes())

        def read(n):
            data = bytearray()
            while len(data) < n:
                conn.settimeout(deadline - time.monotonic())
                chunk = conn.recv(n - len(data))
                if not chunk:
                    raise EOFError
                data.extend(chunk)
            return data

        length, = struct.unpack("!I", read(4))
        if not 0 < length <= 128000:
            raise ValueError
        return read(length).decode("utf-8")


def recognize(image, primary: str) -> str:
    if os.getenv("PD_HYBRID_OCR") != "1":
        return primary
    try:
        alternative = _request(image)
        if _score(alternative) > _score(primary):
            return alternative
    except Exception:
        pass
    return primary
