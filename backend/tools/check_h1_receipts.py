"""Read H1 raw/products in place; output only anonymous aggregate diagnostics."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re

from app.services import recognition_image as image
from app.services.recognition import preview, Unreadable


def tokens(text):
    return tuple(re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё", "е")))


def matches(labels, texts):
    """Maximum one-to-one containment of whole token sequences, never substrings."""
    edges = []
    for name in labels:
        edges.append([i for i, words in enumerate(texts)
                      if any(words[j:j+len(name)] == name for j in range(len(words)-len(name)+1))])
    assigned = {}

    def assign(label, visited):
        for i in edges[label]:
            if i in visited:
                continue
            visited.add(i)
            if i not in assigned or assign(assigned[i], visited):
                assigned[i] = label
                return True
        return False

    return sum(assign(i, set()) for i in range(len(labels)))


def labelled_files(folder):
    counts = Counter()
    unique = {}
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.is_symlink():
            continue
        if path.suffix.lower() == ".pdf":
            counts["pdf_excluded"] += 1
        if path.suffix.lower() not in (".jpg", ".jpeg"):
            continue
        counts["jpeg"] += 1
        if path.stat().st_size > image.MAX_BYTES:
            counts["oversize"] += 1
            continue
        digest = sha256(path.read_bytes()).digest()
        label = folder / "products" / (path.stem + ".json")
        if label.is_file() and not label.is_symlink():
            unique.setdefault(digest, []).append((path, label))
        else:
            unique.setdefault(digest, [])
    counts["unique"] = len(unique)
    counts["duplicates"] = counts["jpeg"] - counts["oversize"] - len(unique)
    jobs = []
    for options in unique.values():
        if len(options) != 1:
            counts["missing_or_conflicting_labels"] += 1
            continue
        path, label = options[0]
        groups = json.loads(label.read_bytes())["groups"]
        names = [value for group in groups if (value := tokens(group["product"]))]
        for group in groups:
            name = tokens(group["product"])
            if name and group.get("lines"):
                counts["with_saved_lines"] += 1
                counts["multiline"] += int(len(group["lines"]) > 1)
                counts["name_in_saved_group"] += matches([name], [tokens(" ".join(group["lines"]))])
        counts["groups"] += len(groups)
        counts["blank"] += len(groups)-len(names)
        counts["labels"] += len(names)
        if names:
            jobs.append((path, names))
    counts["evaluated"] = len(jobs)
    return counts, jobs


def measure(data, frame, labels):
    try:
        text = image._ocr(frame)
    except image.Unavailable:
        return Counter(ocr_error=1)
    stats = Counter(ocr_matches=matches(labels, [tokens(s) for s in text.splitlines()]))
    try:
        draft = preview("receipt", text, photo=data)
    except Unreadable:
        stats["no_draft"] = 1
        return stats
    items = draft["items"]
    names = [tokens(i["name"]) for i in items]
    hits = matches(labels, names)
    stats.update(drafts=1, rows=len(items), labelled_name_in_row=hits,
                 exact=(Counter(labels) & Counter(names)).total(),
                 any_hit=int(hits > 0), all_hit=int(hits == len(labels)),
                 priced=sum(i["price"] is not None for i in items),
                 quantified=sum(i["quantity"] is not None for i in items),
                 both=sum(i["quantity"] is not None and i["price"] is not None for i in items),
                 totals=int(draft.get("receipt_total") is not None))
    return stats


def pair(job):
    path, labels = job
    data = path.read_bytes()
    source = image._decode(data)
    prepared = image.prepare_receipt(source)
    before = measure(data, source, labels)
    after = measure(data, prepared, labels)
    return before, after, source.size != prepared.size or source.tobytes() != prepared.tobytes()


def evaluate(folder, workers):
    counts, jobs = labelled_files(folder)
    before, after = Counter(), Counter()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for original, prepared, changed in pool.map(pair, jobs):
            counts["changed_pixels"] += int(changed)
            delta = prepared["labelled_name_in_row"] - original["labelled_name_in_row"]
            counts["gained" if delta > 0 else "lost" if delta < 0 else "same"] += 1
            before.update(original)
            after.update(prepared)
    return {"sample": counts, "original": before, "prepared": after}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    try:
        report = evaluate(args.raw, args.workers)
    except Exception:
        raise SystemExit("Check H1 directory, product labels, image format and OCR installation.") from None
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(int(not report["sample"]["evaluated"] or
                         any(report[key]["ocr_error"] for key in ("original", "prepared"))))
