"""Offline before/after OCR evaluation. No DB, network, filenames or receipt text in output."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

from app.services import recognition_image as image
from app.services.recognition import Unreadable, preview


def row(item):
    name = " ".join(item["name"].lower().replace("ё", "е").split())
    unit = item["unit"]
    quantity = Decimal(str(item["quantity"]))
    price = Decimal(str(item["price"]))
    if not (name and unit and quantity.is_finite() and price.is_finite()
            and quantity > 0 and price >= 0):
        raise ValueError
    return name, quantity, unit, price


def truth(path):
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf8"))
    items = Counter(row(item) for item in data["items"])
    total = Decimal(str(data["total"]))
    if not items or not total.is_finite() or total < 0:
        raise ValueError
    return items, total


def score(draft, reference, stats):
    items = draft.get("items", [])
    stats["rows"] += len(items)
    stats["priced"] += sum(i.get("price") is not None for i in items)
    stats["quantified"] += sum(i.get("quantity") is not None for i in items)
    stats["totals_read"] += int(draft.get("receipt_total") is not None)
    if reference is None:
        return
    expected, total = reference
    actual = Counter()
    for item in items:
        if all(item.get(key) is not None for key in ("name", "quantity", "unit", "price")):
            try:
                actual[row(item)] += 1
            except (ArithmeticError, ValueError):
                continue
    stats["expected_rows"] += expected.total()
    stats["predicted_rows"] += len(items)
    stats["exact_rows"] += (expected & actual).total()
    stats["exact_totals"] += int(draft.get("receipt_total") is not None
                                 and Decimal(str(draft["receipt_total"])) == total)


def evaluate(files):
    seen = set()
    counts = Counter()
    versions = {"original": Counter(), "prepared": Counter()}
    for path in files:
        try:
            if path.stat().st_size > image.MAX_BYTES:
                raise ValueError
            data = path.read_bytes()
            digest = sha256(data).digest()
            if digest in seen:
                counts["duplicates"] += 1
                continue
            source = image._decode(data)
            reference = truth(path.with_suffix(path.suffix + ".json"))
        except (OSError, ArithmeticError, ValueError, AttributeError, KeyError, TypeError, image.Unsupported):
            counts["invalid_inputs"] += 1
            continue
        seen.add(digest)
        counts["images"] += 1
        counts["labelled"] += int(reference is not None)
        for key, stats in versions.items():
            try:
                candidate = source if key == "original" else image.prepare_receipt(source)
                draft = preview("receipt", image._ocr(candidate), photo=data)
            except (image.Unavailable, Unreadable):
                stats["unreadable"] += 1
                draft = {}
            score(draft, reference, stats)
    return {**counts, **versions}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Specify JPEG, PNG or WebP files. No directory traversal.")
    result = evaluate(map(Path, sys.argv[1:]))
    print(json.dumps(result, sort_keys=True))
    sys.exit(int(not result.get("images") or bool(result.get("invalid_inputs"))))
