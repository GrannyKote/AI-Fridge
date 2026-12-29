"""Offline validation and preview scoring. Only the versioned synthetic fixture is read."""
import argparse
from contextlib import chdir
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


BACKEND = Path(__file__).resolve().parents[1]
FIXTURE = BACKEND / "tests/fixtures/receipt_amounts.json"
FIELDS = ("quantity", "unit", "price")
EXTRA = ("unit_price", "discount")
REQUIRED = {"id", "text", "item", *FIELDS, *EXTRA}
OPTIONAL = {"billed_quantity", "billed_unit", "pack_size", "discount_percent"}
UNITS = ("г", "кг", "мл", "л", "шт")
CENT = Decimal("0.01")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(value, *, money=False):
    pattern = r"(?:0|[1-9][0-9]{0,8})" + (r"\.[0-9]{2}" if money else r"(?:\.[0-9]{1,6})?")
    require(isinstance(value, str) and re.fullmatch(pattern, value), "invalid decimal")
    return Decimal(value)


def measure(value, unit):
    require(unit in UNITS, "unknown unit")
    amount = number(value)
    require(amount > 0 and (unit != "шт" or amount == int(amount)), "invalid quantity")
    return amount


def validate_row(row):
    require(isinstance(row, dict) and REQUIRED <= row.keys() <= REQUIRED | OPTIONAL, "schema")
    require(isinstance(row["id"], str) and re.fullmatch("[a-z][a-z0-9-]*", row["id"]), "id")
    require(isinstance(row["text"], str) and row["text"].strip(), "text")
    require((row["quantity"] is None) == (row["unit"] is None), "unpaired measure")
    qty = measure(row["quantity"], row["unit"]) if row["unit"] is not None else None
    price, rate, discount = (
        None if row[key] is None else number(row[key], money=True) for key in ("price", *EXTRA)
    )
    require(row["item"] is (qty is not None or price is not None), "item flag")
    billed = row.get("billed_quantity")
    unit = row.get("billed_unit")
    require((billed is None) == (unit is None), "unpaired billing measure")
    if billed is not None:
        billed = measure(billed, unit)
    if "pack_size" in row:
        size = measure(row["pack_size"], row["unit"])
        require(unit == "шт" and row["unit"] != "шт" and billed * size == qty, "pack arithmetic")
    elif billed is not None:
        require((billed, unit) == (qty, row["unit"]), "billing measure mismatch")
    if rate is None:
        require(discount is None and "discount_percent" not in row, "missing unit price")
        return
    require(billed is not None and price is not None, "incomplete formula")
    gross = (billed * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    if "discount_percent" in row:
        percent = number(row["discount_percent"])
        require(0 < percent <= 100 and discount is None, "invalid percentage")
        discount = (gross * percent / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    require(price == gross - (discount or 0), "line arithmetic")


def validate(rows):
    require(isinstance(rows, list) and rows, "expected nonempty array")
    ids, texts = set(), set()
    for index, row in enumerate(rows, 1):
        try:
            validate_row(row)
            text = row["text"].strip()
            require(row["id"] not in ids and text not in texts, "duplicate")
            ids.add(row["id"])
            texts.add(text)
        except ValueError as exc:
            raise ValueError(f"row {index}: {exc}") from exc
    return rows


def unique_keys(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate JSON key")
    return dict(pairs)


def load():
    return validate(json.loads(FIXTURE.read_text(encoding="utf-8"), object_pairs_hook=unique_keys))


def same(key, actual, expected):
    if expected is None or key == "unit":
        return actual == expected
    if type(actual) not in (int, float, Decimal):
        return False
    value = Decimal(str(actual))
    return value.is_finite() and value == Decimal(expected)


def evaluate(rows, predict):
    """Never pass gold fields to predict. A split/merged row cannot earn field credit."""
    pairs = [(row, predict(row["text"])) for row in rows]
    extras = [key for key in EXTRA if any(key in item for _, items in pairs for item in items)]
    fields = {key: dict(correct=0, expected=0, missing=0, wrong=0, spurious=0) for key in (*FIELDS, *extras)}
    failures = {}
    negatives = false_items = missed = multiple = 0
    for row, items in pairs:
        errors = []
        if not row["item"]:
            negatives += 1
            false_items += bool(items)
        elif not items:
            missed += 1
        multiple += len(items) > 1
        if len(items) != int(row["item"]):
            errors.append("count")
        for key, counts in fields.items():
            expected = row[key]
            if key in EXTRA and row["discount"] is None and row["item"]:
                # Optional rates on ordinary lines and percent-only discounts are not scored.
                # A made-up absolute discount on an undiscounted line is still an error.
                if key == "discount" and "discount_percent" not in row:
                    unexpected = sum(item.get(key) is not None for item in items)
                    counts["spurious"] += unexpected
                    if unexpected:
                        errors.append(key)
                continue
            if expected is None:
                unexpected = sum(item.get(key) is not None for item in items)
                counts["spurious"] += unexpected
                if unexpected:
                    errors.append(key)
                continue
            counts["expected"] += 1
            actual = items[0].get(key) if len(items) == 1 else None
            if same(key, actual, expected):
                counts["correct"] += 1
            else:
                counts["missing" if actual is None else "wrong"] += 1
                errors.append(key)
        if errors:
            failures[row["id"]] = errors
    return dict(cases=len(rows), exact=len(rows) - len(failures), negatives=negatives,
                false_items=false_items, missed=missed, multiple=multiple, fields=fields,
                unavailable=[key for key in EXTRA if key not in extras], failures=failures)


def preview_report(rows):
    # app.models imports settings and builds a lazy SQLAlchemy engine. Never use the project
    # cwd, dotenv, or inherited connection settings. No session, query, image or network call.
    sys.path.insert(0, str(BACKEND))
    try:
        with TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, {}, clear=True):
            from app.services.recognition import Unreadable, preview

            def predict(text):
                try:
                    return preview("receipt", text)["items"]
                except Unreadable:
                    return []

            return evaluate(rows, predict)
    finally:
        sys.path.pop(0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--validate-only", action="store_true")
    modes.add_argument("--strict", action="store_true", help="fail on any scored mismatch")
    modes.add_argument("--require-discounts", action="store_true", help="strict plus require both discount fields")
    args = parser.parse_args()
    rows = load()
    if args.validate_only:
        print(json.dumps({"valid": len(rows)}))
        return 0
    result = preview_report(rows)
    print(json.dumps(result, indent=2))
    return int((args.strict or args.require_discounts) and bool(result["failures"])
               or args.require_discounts and bool(result["unavailable"]))


if __name__ == "__main__":
    sys.exit(main())
