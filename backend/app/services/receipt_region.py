"""Explicit frame proposal only. A proposal is not permission to crop."""
from http.client import HTTPConnection, HTTPException
import json
from math import isfinite
import os

from .receipt_bounds import prepare_frame


def valid(box):
    if not isinstance(box, (tuple, list)) or len(box) != 4:
        return False
    if not all(type(n) in (int, float) and 0 <= n <= 1 and isfinite(n) for n in box):
        return False
    top, right, bottom, left = box
    return bottom - top >= .05 and right - left >= .05


def crop(image, box):
    if not valid(box):
        raise ValueError("Invalid receipt region")
    top, right, bottom, left = box
    x0, x1 = round(left * image.width), round(right * image.width)
    y0, y1 = round(top * image.height), round(bottom * image.height)
    if min(x1-x0, y1-y0) < 32:
        raise ValueError("Receipt region too small")
    return image.crop((x0, y0, x1, y1))


def _exchange(frame=None):
    if os.environ.get("PD_RECEIPT_BOUNDS_ENABLED") != "1":
        return {}
    conn = HTTPConnection("ml", 8081, timeout=1 if frame is None else 5)
    try:
        if frame is None:
            conn.request("GET", "/v1/receipt-bounds")
        else:
            conn.request("POST", "/v1/receipt-bounds", body=frame,
                         headers={"Content-Type": "application/octet-stream"})
        response = conn.getresponse()
        if response.status == 200 and response.getheader("Content-Type") == "application/json":
            data = response.read(513)
            result = json.loads(data) if len(data) <= 512 else None
            if isinstance(result, dict):
                return result
    except (HTTPException, OSError, ValueError, RecursionError):
        pass
    finally:
        conn.close()
    return {}


def available():
    return _exchange().get("available") is True


def propose(image):
    box = _exchange(prepare_frame(image)).get("box")
    return box if valid(box) else None
