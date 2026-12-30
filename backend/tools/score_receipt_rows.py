"""Score full text receipts offline. No names, IDs, paths or raw rows in reports."""
import argparse
from collections import Counter, defaultdict, deque
from contextlib import chdir, redirect_stderr, redirect_stdout
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unicodedata
from unittest.mock import patch


BACKEND = Path(__file__).resolve().parents[1]
FIXTURE = BACKEND / "tests/fixtures/receipt_rows.json"
FIELDS = ("name", "quantity", "unit", "price")
UNITS = ("шт", "г", "кг", "мл", "л")
SPLITS = ("train", "dev", "test")


def require(condition):
    if not condition:
        raise ValueError("invalid receipt data")


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def decimal(value, money=False):
    suffix = r"\.[0-9]{2}" if money else r"(?:\.[0-9]{1,6})?"
    require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,8})" + suffix, value))
    return Decimal(value)


def name(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def validate(documents, *, private=False):
    require(isinstance(documents, list) and documents)
    ids = set()
    keys = {"id", "text", "items", "total"} | ({"review"} if private else set())
    for doc in documents:
        require(isinstance(doc, dict) and doc.keys() == keys)
        require(not private or doc["review"] == "verified")
        require(isinstance(doc["id"], str) and doc["id"].strip() and doc["id"] not in ids)
        ids.add(doc["id"])
        text = doc["text"]
        require(isinstance(text, str) and text.strip() and len(text) <= 32000)
        require(len(text.splitlines()) <= 500 and all(len(s) <= 512 for s in text.splitlines()))
        require(isinstance(doc["items"], list) and 0 < len(doc["items"]) <= 500)
        total = Decimal(0)
        for item in doc["items"]:
            require(isinstance(item, dict) and item.keys() == set(FIELDS) and name(item["name"]))
            quantity = decimal(item["quantity"])
            require(item["unit"] in UNITS and quantity > 0)
            require(item["unit"] != "шт" or quantity == int(quantity))
            total += decimal(item["price"], money=True)
        require(total == decimal(doc["total"], money=True))
    return documents


def load(path=None):
    if path is None:
        file = FIXTURE
    else:
        file = Path(path).resolve(strict=True)
        require(file.is_file() and file.suffix == ".json" and not file.is_relative_to(BACKEND.parent))
    return validate(json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=unique),
                    private=path is not None)


def normalized(value):
    return name(unicodedata.normalize("NFKC", value)).replace("ё", "е")


def partition(documents):
    """Assign complete receipts, independently of labels, order, IDs and corpus size."""
    parts = {key: [] for key in SPLITS}
    ids, texts = set(), set()
    for doc in documents:
        identity, text = normalized(doc["id"]), normalized(doc["text"])
        # Reject duplicates globally before scoring even a single split.
        require(identity and text and identity not in ids and text not in texts)
        ids.add(identity)
        texts.add(text)
        digest = sha256(("receipt-rows-v1:" + text).encode("utf-8")).digest()
        bucket = int.from_bytes(digest, "big") % 100
        split = "train" if bucket < 70 else "dev" if bucket < 85 else "test"
        parts[split].append(doc)
    return parts


def canonical(row, *, gold=False):
    def numeric(value):
        if gold:
            return Decimal(value)
        if type(value) not in (int, float, Decimal):
            return None
        result = Decimal(str(value))
        return result if result.is_finite() else None

    unit = row.get("unit")
    return (name(row.get("name")), numeric(row.get("quantity")),
            unit if isinstance(unit, str) else None, numeric(row.get("price")))


def diagnostics(missing, extra):
    """Explain residuals only. Do not change exact TP/FP/FN or match across receipts.

    Prefer same names, then most equal fields. For changed names require all three
    numeric/unit fields. Break ties by original input order; no fuzzy name lookup.
    """
    candidates = defaultdict(list)
    for i, expected in enumerate(missing):
        for j, actual in enumerate(extra):
            diff = tuple(k for k in range(4) if expected[k] != actual[k])
            if 0 not in diff or diff == (0,):
                candidates[(0 in diff, len(diff))].append((i, j, diff))
    seen_gold, seen_pred, fields = set(), set(), Counter()
    for priority in sorted(candidates):
        for i, j, diff in candidates[priority]:
            if i in seen_gold or j in seen_pred:
                continue
            seen_gold.add(i)
            seen_pred.add(j)
            fields.update(FIELDS[k] for k in diff)
    return len(seen_gold), fields


def score(documents, predict):
    counts, fields = Counter(), Counter()
    for doc in documents:
        # Only text is exposed to the prediction function. Match occurrences, not a set.
        predicted = [canonical(row) for row in predict(doc["text"])]
        expected = [canonical(row, gold=True) for row in doc["items"]]
        slots = defaultdict(deque)
        for i, row in enumerate(expected):
            slots[row].append(i)
        used, extra = set(), []
        for row in predicted:
            if slots[row]:
                used.add(slots[row].popleft())
            else:
                extra.append(row)
        missing = [row for i, row in enumerate(expected) if i not in used]
        repeated = Counter(predicted)
        required = Counter(expected)
        counts["duplicate_excess"] += sum(max(0, n - max(1, required[row]))
                                           for row, n in repeated.items())
        matched, errors = diagnostics(missing, extra)
        fields.update(errors)
        counts.update(documents=1, exact_documents=int(not missing and not extra),
                      expected=len(expected), predicted=len(predicted), tp=len(used),
                      fp=len(extra), fn=len(missing), field_error_rows=matched,
                      missing=len(missing) - matched, extra=len(extra) - matched)
    tp = counts["tp"]
    counts["precision"] = tp / counts["predicted"] if counts["predicted"] else 0.0
    counts["recall"] = tp / counts["expected"] if counts["expected"] else 0.0
    return {**counts, "field_errors": {key: fields[key] for key in FIELDS}}


def run(documents):
    # Import only after switching to an empty cwd: app settings normally look for dotenv.
    sys.path.insert(0, str(BACKEND))
    try:
        with TemporaryDirectory() as tmp, chdir(tmp), patch.dict(os.environ, {}, clear=True):
            from app.services.recognition import Unreadable, preview

            def predict(text):
                try:
                    return preview("receipt", text)["items"]
                except Unreadable:
                    return []

            return score(documents, predict)
    finally:
        sys.path.pop(0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, help="verified private JSON outside repository")
    parser.add_argument("--split", choices=SPLITS, help="score one deterministic document split only")
    parser.add_argument("--strict", action="store_true", help="fail on any non-exact receipt")
    args = parser.parse_args(argv)
    try:
        documents = load(args.gold)
        if args.split:
            parts = partition(documents)
            documents = parts[args.split]
            require(documents)
        if args.gold is None:
            result = run(documents)
        else:
            # A local parser's incidental debug prints must not escape the private run.
            with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
                result = run(documents)
    except Exception:
        # Do not disclose even an exception message: it may contain a path or receipt data.
        print("Ошибка чтения, проверки эталона или запуска preview.", file=sys.stderr)
        return 2
    if args.split:
        result = {**result, "split": args.split,
                  "split_documents": {key: len(part) for key, part in parts.items()}}
    print(json.dumps(result, indent=2))
    return int(args.strict and bool(result["fp"] or result["fn"]))


if __name__ == "__main__":
    sys.exit(main())
