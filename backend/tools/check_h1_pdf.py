"""Offline aggregate-only check. Run with -B and the backend on PYTHONPATH."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from app.services.recognition import Unreadable, preview
from app.services.receipt_pdf import MAX_BYTES, _complete, _inspect
from app.services.receipt_dictionary import suggest_name
from tools.check_h1_receipts import matches, tokens


def coverage(path, text, items):
    """Only used for post-hoc scoring. Never align OCR, feed the parser or suggest via gold."""
    label = path.parent / "products" / (path.stem + ".json")
    if label.parent.is_symlink() or label.is_symlink() or not label.is_file():
        raise ValueError("Missing local labels")
    groups = json.loads(label.read_bytes())["groups"]
    labels = [name for group in groups if (name := tokens(group["product"]))]
    names = [tokens(item["name"]) for item in items]
    hits = matches(labels, names)
    return Counter(groups=len(groups), labels=len(labels), hits=hits,
                   ocr_hits=matches(labels, [tokens(line) for line in text.splitlines()]),
                   any_hit=int(hits > 0), all_hit=int(hits == len(labels) and hits > 0),
                   exact=(Counter(labels) & Counter(names)).total(),
                   both=sum(i["quantity"] is not None and i["price"] is not None for i in items),
                   hints=sum(bool(suggest_name(i["name"])) for i in items))


def check(directory, labelled=False):
    stats = Counter(dict(files=0, pages=0, native_files=0, native_pages=0, ocr_pages=0,
                         empty_files=0, empty_pages=0, drafts=0, items=0,
                         partial_files=0, no_draft=0, errors=0))
    for path in directory.rglob("*"):
        if path.suffix.lower() != ".pdf" or path.is_symlink() or not path.is_file():
            continue
        stats["files"] += 1
        try:
            with path.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            result = _inspect(data)
            stats["pages"] += result["pages"]
            stats["native_files"] += bool(result["native"])
            stats["native_pages"] += result["native"]
            stats["ocr_pages"] += result["ocr"]
            stats["empty_pages"] += result["pages"] - result["native"] - result["ocr"]
            try:
                text = _complete(result)
            except Unreadable:
                stats["partial_files" if result["text"] else "empty_files"] += 1
                if labelled:
                    stats.update(coverage(path, "", []))
                continue
            try:
                draft = preview("receipt", text, photo=data)
            except Unreadable:
                stats["no_draft"] += 1
                if labelled:
                    stats.update(coverage(path, text, []))
            else:
                stats["drafts"] += 1
                stats["items"] += len(draft["items"])
                if labelled:
                    stats.update(coverage(path, text, draft["items"]))
        except Exception:
            stats["errors"] += 1
    return dict(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--labelled", action="store_true")
    args = parser.parse_args()
    if not args.directory.is_dir():
        raise SystemExit("Provide a local receipts/raw directory.")
    counts = check(args.directory, labelled=args.labelled)
    print(json.dumps(counts, sort_keys=True))
    sys.exit(int(bool(counts["errors"]) or not counts["files"]))
