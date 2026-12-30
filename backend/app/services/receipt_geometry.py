"""Optional local receipt layout. Do not persist TSV, images, text or coordinates."""
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
import math
import os
import re
import subprocess

from PIL import ImageOps

from .recognition import _RECEIPT_SERVICE, _table_tail, preview, Unreadable


Box = tuple[float, float, float, float]  # normalized top, right, bottom, left
TIMEOUT = 10
MAX_TSV = 1_048_576


@dataclass(frozen=True)
class Line:
    text: str
    boxes: tuple[Box, ...]


@dataclass(frozen=True)
class GeometryResult:
    text: str
    lines: tuple[Line, ...] = ()


@dataclass(frozen=True)
class _Word:
    text: str
    x: int
    y: int
    right: int
    bottom: int
    confidence: float


def _tsv(image):
    buf = BytesIO()
    ImageOps.autocontrast(image).save(buf, format="PNG")
    env = {key: os.environ[key] for key in ("PATH", "LD_LIBRARY_PATH", "TESSDATA_PREFIX")
           if key in os.environ}
    env["OMP_THREAD_LIMIT"] = "1"
    proc = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", "rus+eng", "--psm", "6",
         "-c", "tessedit_create_tsv=1"],
        input=buf.getvalue(), capture_output=True, timeout=TIMEOUT, env=env,
    )
    if proc.returncode or b"Failed loading language" in proc.stderr or len(proc.stdout) > MAX_TSV:
        raise ValueError
    return proc.stdout.decode("utf-8")


def _rows(tsv, size):
    """Use only level-5 words, and never mix block-local line identifiers."""
    if len(tsv) > MAX_TSV:
        raise ValueError
    width, height = size
    groups = {}
    count = 0
    for line in tsv.split("\n"):
        if not line.startswith("5\t"):
            continue
        fields = line.rstrip("\r").split("\t")
        if len(fields) != 12:
            raise ValueError
        word = fields[11].strip()
        if not word:
            continue
        page, block, paragraph, number, index, x, y, w, h = map(int, fields[1:10])
        conf = float(fields[10])
        if (page != 1 or min(block, paragraph, number, index, w, h) < 1
                or x < 0 or y < 0 or x + w > width or y + h > height
                or not 0 <= conf <= 100 or not word.isprintable()):
            raise ValueError
        count += len(word) + 1
        if count > 32_001:
            raise ValueError
        groups.setdefault((block, paragraph, number), []).append(_Word(word, x, y, x+w, y+h, conf))
    if not 1 <= len(groups) <= 500:
        raise ValueError
    if any(sum(len(w.text)+1 for w in row) > 513 for row in groups.values()):
        raise ValueError
    return tuple(tuple(group) for group in groups.values())


def _rect(words):
    return (min(w.x for w in words), min(w.y for w in words),
            max(w.right for w in words), max(w.bottom for w in words))


def _project(image, row):
    """Invert Pillow's expanded rotation and paper crop, in continuous pixel space."""
    (width, height), angle, (ew, eh), (dx, dy) = image.info.get(
        "pd_geometry", (image.size, 0, image.size, (0, 0)))
    if (not 0 < width <= 2600 or not 0 < height <= 2600 or not -6 <= angle <= 6
            or not 0 <= dx <= ew - image.width or not 0 <= dy <= eh - image.height
            or max(ew, eh) > 2900):
        raise ValueError
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    left, top, right, bottom = _rect(row)
    corners = [(x + dx - ew/2, y + dy - eh/2) for x in (left, right) for y in (top, bottom)]
    xs = [(cosine*x - sine*y)/width + .5 for x, y in corners]
    ys = [(sine*x + cosine*y)/height + .5 for x, y in corners]
    box = max(0, min(ys)), min(1, max(xs)), min(1, max(ys)), max(0, min(xs))
    if not _valid_box(box):
        raise ValueError
    return box


def _valid_box(box):
    return (isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(x) in (int, float) and 0 <= x <= 1 for x in box)
            and box[0] < box[2] and box[3] < box[1])


def _key(text):
    return " ".join(text.split())


_AMOUNT = re.compile(r"=?\s*\d{1,7}[.,]\d{2}\s*(?:руб\.?|₽|р\.?)?", re.I)
_TITLE = re.compile(r"(?:\d{1,3}[.)] )?[а-яёa-z][а-яёa-z0-9 %.,«»()/-]{2,150}", re.I)


def _join(row1, row2, line1, line2):
    """Join at most two neighboring fragments. Do not cross a receipt header or tax."""
    (a, x), (b, y) = sorted(((row1, line1), (row2, line2)), key=lambda v: _rect(v[0])[0])
    if (not _TITLE.fullmatch(x.text) or not re.search(r"[а-яёa-z]{3}", x.text, re.I)
            or _RECEIPT_SERVICE.search(x.text) or re.search(r"\d[.,]\d\d$|\d{6}", x.text)
            or _RECEIPT_SERVICE.search(y.text) or len(x.text) + len(y.text) >= 511):
        return None
    if min(w.confidence for w in b) < 65 or max(w.confidence for w in a) < 65:
        return None
    table = _table_tail(y.text)
    if not ((table and table.start() == 0) or _AMOUNT.fullmatch(y.text)):
        return None
    left, top, right, bottom = _rect(a)
    nleft, ntop, _, nbottom = _rect(b)
    h, nh = bottom - top, nbottom - ntop
    if not .5 <= nh/h <= 2:
        return None
    # A detached price needs baseline overlap. A wrapped row below must additionally
    # contain all three figures, independently verified by the regular table parser.
    parallel = (nleft > right and min(bottom, nbottom) - max(top, ntop) >= .65 * min(h, nh))
    wrapped = (table and a is row1 and 0 <= ntop-bottom <= .65*h and nleft > left)
    if not parallel and not wrapped:
        return None
    return Line(x.text + " " + y.text, x.boxes + y.boxes)


def _rebuild(rows, lines):
    result = []
    i = 0
    while i < len(lines):
        joined = None
        if i+1 < len(lines):
            joined = _join(rows[i], rows[i+1], lines[i], lines[i+1])
        result.append(joined or lines[i])
        i += 2 if joined else 1
    return tuple(result)


def _draft(text):
    try:
        return preview("receipt", text)
    except Unreadable:
        return {"items": []}


def _better(primary, candidate):
    """Require a strict increase in priced rows and preserve every existing field."""
    old, new = _draft(primary), _draft(candidate)
    if old.get("receipt_total") != new.get("receipt_total"):
        return False
    before, after = old["items"], new["items"]
    priced = lambda items: sum(i["price"] is not None for i in items)
    if priced(after) <= priced(before):
        return False
    # Match multiplicities as well as names. A missing price may become known, never
    # the reverse. Prior printed prices, measures and discounts must all survive.
    remaining = list(after)
    for item in sorted(before, key=lambda i: i["price"] is None):
        fixed = {k: v for k, v in item.items() if k != "raw" and v is not None}
        for j, proposed in enumerate(remaining):
            if all(proposed.get(k) == v for k, v in fixed.items()):
                remaining.pop(j)
                break
        else:
            return False
    if old.get("receipt_total") is not None:
        from decimal import Decimal
        amounts = [Decimal(str(r["price"])) for r in after if r["price"] is not None]
        if len(amounts) != len(after) or sum(amounts) != Decimal(str(old["receipt_total"])):
            return False
    return True


def analyze(image, text: str, improve: bool = False) -> GeometryResult:
    """One optional pass on a prepared L frame. Any failure leaves OCR unchanged."""
    try:
        if (image.mode != "L" or min(image.size) < 32 or max(image.size) > 2900
                or image.width * image.height > 8_300_000 or len(text) > 32_000):
            return GeometryResult(text)
        rows = _rows(_tsv(image), image.size)
        lines = tuple(Line(" ".join(w.text for w in row), (_project(image, row),)) for row in rows)
        # Never replace another OCR engine's result or discard unreadable text.
        if improve and [_key(s) for s in text.splitlines() if s.strip()] == [s.text for s in lines]:
            revised = _rebuild(rows, lines)
            if revised != lines:
                candidate = "\n".join(s.text for s in revised)
                if _better(text, candidate):
                    return GeometryResult(candidate, revised)
        return GeometryResult(text, lines)
    except Exception:
        # The optional annotation path must not turn the main preview into an error.
        return GeometryResult(text)


def _local_to_photo(box, region):
    top, right, bottom, left = region
    return [round(top + box[0]*(bottom-top), 7), round(left + box[1]*(right-left), 7),
            round(top + box[2]*(bottom-top), 7), round(left + box[3]*(right-left), 7)]


def attach_boxes(draft: dict, result: GeometryResult, region=None) -> dict:
    """Bind unique, contiguous source lines only. Do not guess by item name or price."""
    if region is None:
        region = (0, 1, 1, 0)
    if not result.lines or not _valid_box(region):
        return draft
    by_start = {}
    for i, line in enumerate(result.lines):
        by_start.setdefault(_key(line.text), []).append(i)
    items = draft.get("items", ())
    claims = {}
    used = Counter()
    for index, item in enumerate(items):
        raw = item.get("raw") or ""
        keys = [_key(s) for s in raw.splitlines() if s.strip()]
        if not 1 <= len(keys) <= 12:
            continue
        starts = [i for i in by_start.get(keys[0], ())
                  if [_key(row.text) for row in result.lines[i:i+len(keys)]] == keys]
        if len(starts) == 1:
            span = range(starts[0], starts[0]+len(keys))
            used.update(span)
            claims[index] = span
    for index, span in claims.items():
        if any(used[i] != 1 for i in span):
            continue
        boxes = [_local_to_photo(box, region) for i in span for box in result.lines[i].boxes]
        if boxes and all(map(_valid_box, boxes)):
            items[index]["boxes"] = boxes
    return draft
