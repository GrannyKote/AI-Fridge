"""Offline aggregate-only check. Run with -B and the backend on PYTHONPATH."""
from collections import Counter
import json
from pathlib import Path
import sys

from app.services.recognition import Unreadable, preview
from app.services.receipt_pdf import MAX_BYTES, _complete, _inspect


def check(directory):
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
                continue
            try:
                draft = preview("receipt", text, photo=data)
            except Unreadable:
                stats["no_draft"] += 1
            else:
                stats["drafts"] += 1
                stats["items"] += len(draft["items"])
        except Exception:
            stats["errors"] += 1
    return dict(stats)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        raise SystemExit("Provide a local receipts/raw directory.")
    counts = check(Path(sys.argv[1]))
    print(json.dumps(counts, sort_keys=True))
    sys.exit(int(bool(counts["errors"]) or not counts["files"]))
