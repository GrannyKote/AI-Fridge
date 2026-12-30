"""Read-only paired H1 comparison. Emit counters only, never OCR or filenames."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from app.services import recognition_image as image
from app.services.receipt_geometry import analyze, attach_boxes
from app.services.recognition import preview, Unreadable
from tools.check_h1_receipts import labelled_files, matches, tokens


def _measure(text, labels, data, layout=None):
    try:
        draft = preview("receipt", text, photo=data)
    except Unreadable:
        return Counter(no_draft=1)
    if layout:
        attach_boxes(draft, layout)
    items = draft["items"]
    names = [tokens(item["name"]) for item in items]
    stats = Counter(
        drafts=1, rows=len(items), hits=matches(labels, names),
        exact=(Counter(labels) & Counter(names)).total(),
        priced=sum(item["price"] is not None for item in items),
        both=sum(item["price"] is not None and item["quantity"] is not None for item in items),
    )
    if layout:
        stats["boxed"] = sum(bool(item.get("boxes")) for item in items)
        stats["boxed_drafts"] = int(bool(stats["boxed"]))
        stats["boxes"] = sum(len(item.get("boxes", ())) for item in items)
    return stats


def _pair(job):
    path, labels = job
    data = path.read_bytes()
    prepared = image.prepare_receipt(image._decode(data))
    text = image._ocr(prepared)
    result = analyze(prepared, text, improve=True)
    before = _measure(text, labels, data)
    after = _measure(result.text, labels, data, result)
    return before, after, Counter(changed=int(result.text != text), lines=len(result.lines),
                                  unbound_pass=int(not result.lines))


def evaluate(folder, workers=2):
    sample, jobs = labelled_files(folder)
    old, new, diagnostics = Counter(), Counter(), Counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for before, after, stats in pool.map(_pair, jobs):
            old.update(before)
            new.update(after)
            diagnostics.update(stats)
            delta = after["hits"] - before["hits"]
            diagnostics["gained" if delta > 0 else "lost" if delta < 0 else "same"] += 1
    return {"sample": {key: sample[key] for key in ("jpeg", "duplicates", "evaluated", "labels")},
            "baseline": old, "geometry": new, "paired": diagnostics}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=2)
    args = parser.parse_args()
    try:
        result = evaluate(args.raw, args.workers)
    except Exception:
        raise SystemExit("Comparison aborted: check input, dependencies and OCR.") from None
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(int(not result["sample"]["evaluated"] or result["paired"]["unbound_pass"] > 0))
