"""Offline paired JPEG check. Emits counters only. Run with backend on PYTHONPATH."""
import argparse
from collections import Counter
import json
from pathlib import Path

from app.services import recognition_image as image
from app.services.receipt_hybrid import _request, _score
from tools.check_h1_receipts import labelled_files
from tools.compare_h1_ocr import score


def check(folder):
    counts, jobs = labelled_files(folder)
    primary, hybrid = Counter(), Counter()
    selected = errors = 0
    for path, labels in jobs:
        try:
            frame = image.prepare_receipt(image._decode(path.read_bytes()))
            first = image._ocr(frame)
            second = _request(frame)
            replace = _score(second) > _score(first)
            base = score(first, labels)
            result = score(second if replace else first, labels)
        except Exception:
            errors += 1
            continue
        primary.update(base)
        hybrid.update(result)
        selected += replace
    return dict(files=len(jobs), labels=counts["labels"], selected=selected, errors=errors,
                primary=primary, hybrid=hybrid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error("directory required")
    result = check(args.directory)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(int(bool(result["errors"]) or not result["files"]))
