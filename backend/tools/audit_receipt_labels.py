"""Read-only H1 audit. Report anonymous counts; never use labels to build predictions."""
import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import re


def fold(text):
    """H1 spelling: case, ё, whitespace and punctuation, retaining decimal fractions."""
    return " ".join(re.sub(r"\d+[.,]\d{2,}|[.,]",
                           lambda m: m[0].replace(",", ".") if len(m[0]) > 1 else "",
                           text.lower().replace("ё", "е")).split())


def strict(text):
    return " ".join(text.casefold().split())


def number(text):
    return Decimal(text.replace(",", "."))


def pairs(groups):
    return Counter((fold(line), fold(g["product"])) for g in groups
                   if fold(g["product"]) for line in g["lines"])


def check_indexes(doc, current=None):
    groups = doc["groups"]
    used = [i for g in groups for i in g["indexes"]] + doc["dropped"]
    if (any(type(i) is not int for i in used)
            or sorted(used) != list(range(doc.get("count", len(used))))):
        raise ValueError("incomplete or overlapping annotation")
    checked = []
    for group in groups:
        if not fold(group["product"]):
            continue
        ids = sorted(group["indexes"])
        if not ids or len(ids) != len(group["lines"]):
            raise ValueError("missing group evidence")
        if current is not None:
            checked.append(ids[-1] < len(current) and
                           [fold(current[i]) for i in ids] == [fold(s) for s in group["lines"]])
    return checked


def audit_labels(root, source=None):
    raw = root / "receipts/raw"
    gold = defaultdict(Counter)
    with (root / "md/gold.csv").open(encoding="utf-8", newline="") as handle:
        for stem, line, product in csv.reader(handle):
            gold[stem][fold(line), fold(product)] += 1
    stats = defaultdict(Counter)
    for path in (raw / "products").glob("*.json"):
        if path.is_symlink():
            raise ValueError("symlink")
        kinds = [ext for ext in ("jpg", "pdf") if (raw / (path.stem + "." + ext)).is_file()]
        if len(kinds) != 1:
            raise ValueError("missing or ambiguous original")
        doc = json.loads(path.read_bytes())
        groups = doc["groups"]
        count = sum(bool(fold(g["product"])) for g in groups)
        verified = check_indexes(doc, source(path.stem, doc) if source else None)
        c = stats[kinds[0]]
        c.update(documents=1, groups=len(groups), labels=count, empty=int(not count),
                 repaired=int(bool(doc.get("repaired"))), timestamped=int(bool(doc.get("labeled_at"))),
                 saved_lines=pairs(groups).total(), dropped=len(doc["dropped"]))
        if path.stem in gold:
            other = gold.pop(path.stem)
            c.update(csv_documents=1, csv_lines=other.total(),
                     csv_same=int(other == pairs(groups)), csv_pairs_same=(other & pairs(groups)).total())
        if source:
            c.update(stable_groups=sum(verified), stale_groups=len(verified)-sum(verified),
                     stable_docs=int(bool(verified) and all(verified)), stale_docs=int(not all(verified)))
    if not stats or gold:
        raise ValueError("missing documents or unattached CSV")
    return dict(stats)


# Independent reference for one native PDF layout only. Fail closed on partial tables.
HEADER = re.compile(r"(?m)^[ \t]*(\d{1,3})[.)][ \t]+")
MONEY = r"(\d{1,9}[.,]\d{2})"
FORMULA = re.compile(
    r"цена\s*[*×хx]\s*кол[-.]?\s*(?:во|ичество)?\s*[:.]?\s*" + MONEY
    + r"\s*(?:₽|р\.?)?\s*[*×хx]\s*(\d+(?:[.,]\d+)?)\s*([а-яё]+)?\.?\s*=\s*"
    + MONEY + r"(?!\d)", re.I)
PACK = re.compile(r"\s(\d+(?:[.,]\d+)?)\s*(кг|г|гр|мл|л)\.?$", re.I)


def reference(text):
    headers = list(HEADER.finditer(text))
    bills = list(FORMULA.finditer(text))
    totals = re.findall(r"итог[^\d]*" + MONEY + r"(?!\d)", text, re.I)
    if (not bills or len(bills) != len(headers) or len(totals) != 1
            or sum(number(b[4]) for b in bills) != number(totals[0])):
        raise ValueError("incomplete receipt or total disagreement")
    goods = []
    counts = Counter(documents=1, bills=len(bills))
    for i, (h, bill) in enumerate(zip(headers, bills)):
        if (i+1 != int(h[1]) or h.end() >= bill.start()
                or (i and h.start() < bills[i-1].end())):
            raise ValueError("missing or misordered item")
        desc = " ".join(text[h.end():bill.start()].split())
        desc = re.sub(r"^\[[МMмm][+-]?\]\s*", "", desc)
        rate, qty, unit, price = number(bill[1]), number(bill[2]), bill[3], number(bill[4])
        if not desc or qty <= 0 or (rate*qty).quantize(Decimal(".01"), rounding=ROUND_HALF_UP) != price:
            raise ValueError("invalid formula")
        if not unit and "достав" in desc.casefold():
            counts["deliveries"] += 1
            continue
        if unit not in ("шт", "кг") or (unit == "шт" and qty != int(qty)):
            raise ValueError("unsupported billing unit")
        if unit == "шт" and (pack := PACK.search(desc)):
            desc = desc[:pack.start()]
            qty *= number(pack[1])
            unit = pack[2].lower()
            if unit == "гр":
                unit = "г"
            counts["converted"] += 1
        if not desc or not qty:
            raise ValueError("empty pack")
        goods.append((desc, qty, unit, price))
    return goods, counts


def evaluate_native(text, predicted):
    expected, counts = reference(text)
    actual = [(r["name"], r["quantity"], r["unit"], r["price"]) for r in predicted]
    def multiset(rows, normalize):
        return Counter((normalize(name), Decimal(str(qty)) if qty is not None else None,
                        unit, Decimal(str(price)) if price is not None else None)
                       for name, qty, unit, price in rows)
    counts.update(expected=len(expected), predicted=len(actual))
    for key, norm in (("strict", strict), ("folded", fold)):
        ref, result = multiset(expected, norm), multiset(actual, norm)
        counts[key] = (ref & result).total()
        counts[key+"_documents"] = int(ref == result)
    return counts


def audit_native(raw):
    import pypdfium2 as pdf
    from app.services.recognition import Unreadable, preview
    from app.services.receipt_pdf import _extract, _complete

    counts = Counter()
    for path in raw.glob("*.pdf"):
        if path.is_symlink() or path.stat().st_size > 8*1024*1024:
            raise ValueError("unsupported PDF input")
        data = path.read_bytes()
        with pdf.PdfDocument(data) as doc:
            if len(doc) != 1 or not doc[0].get_textpage().count_chars():
                counts["outside_layout"] += 1
                continue
        text = _complete(_extract(pdf, data))
        try:
            rows = preview("receipt", text)["items"]
        except Unreadable:
            rows = []
        counts.update(evaluate_native(text, rows))
    if not counts["expected"]:
        raise ValueError("no native documents")
    return counts


def current_source(root):
    # Opt-in only: the operator supplies the trusted H1 code via PYTHONPATH.
    from receipts.colab_lines import ocr_pairs, ocr_file
    from receipts.drop import purchases
    def read(stem, doc):
        path = (ocr_file(doc["run"], stem, doc["result"]) if doc["source"] == "colab"
                else root / "receipts/lines" / (stem+".lines.txt"))
        if not path or not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("missing source")
        return [row.name for row in purchases(ocr_pairs(path))]
    return read


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--native", action="store_true")
    parser.add_argument("--indexes", action="store_true", help="Use installed, trusted H1 receipts package")
    args = parser.parse_args()
    try:
        result = {"labels": audit_labels(args.root, current_source(args.root) if args.indexes else None)}
        if args.native:
            result["native"] = audit_native(args.root/"receipts/raw")
    except Exception:
        raise SystemExit("Audit failed: check local inputs, environment and supported receipt layout.") from None
    print(json.dumps(result, sort_keys=True))
