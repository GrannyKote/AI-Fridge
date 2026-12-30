"""Read-only H1 alignment proposals; no images, gold.csv, names or OCR text exported."""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import sys

if __package__:
    from .audit_receipt_labels import check_indexes, current_source, fold
else:
    from audit_receipt_labels import check_indexes, current_source, fold


def align(doc, current):
    """Use full contiguous sequences only, checking every overlap before proposing."""
    checks = iter(check_indexes(doc, current))
    lines = tuple(map(fold, current))
    owners = defaultdict(set)
    matches = []
    for number, group in enumerate(doc["groups"], 1):
        old = sorted(group["indexes"])
        if not fold(group["product"]):
            matches.append(("empty", None))
            continue
        stable = next(checks)
        seq = tuple(map(fold, group["lines"]))
        windows = []
        if all(seq):
            for start in range(len(lines) - len(seq) + 1):
                if lines[start:start + len(seq)] == seq:
                    window = list(range(start, start + len(seq)))
                    windows.append(window)
                    for index in window:
                        owners[index].add(number)
        if stable:
            for index in old:
                owners[index].add(number)
            status = "stable" if windows == [old] else "stable_review"
        elif not windows:
            status = "not_found"
        elif len(windows) > 1:
            status = "ambiguous"
        else:
            status = "proposed"
        matches.append((status, windows[0] if status == "proposed" else None))

    # Even a competing ambiguous group vetoes a move. Never resolve by elimination.
    for status, window in matches:
        if window and any(len(owners[i]) != 1 for i in window):
            yield "conflict", None
        else:
            yield status, window


def audit(root, source):
    root = root.resolve(strict=True)
    raw = root / "receipts/raw"
    folder = raw / "products"
    if not folder.resolve().is_relative_to(root):
        raise ValueError
    stats = defaultdict(Counter)
    queue, proposals = [], []
    for document, path in enumerate(sorted(folder.glob("*.json")), 1):
        kinds = [ext for ext in ("jpg", "pdf") if (raw / (path.stem + "." + ext)).is_file()]
        if path.is_symlink() or not path.is_file() or len(kinds) != 1:
            raise ValueError
        doc = json.loads(path.read_bytes())
        current = source(path.stem, doc)
        counts = Counter()
        for number, (status, window) in enumerate(align(doc, current), 1):
            counts[status] += 1
            key = {"document": document, "group": number}
            if status == "proposed":
                proposals.append({**key, "indexes": window})
            elif status != "stable":
                queue.append({**key, "reason": status})
        groups = len(doc["groups"])
        labels = groups - counts["empty"]
        stable = counts["stable"] + counts["stable_review"]
        stale = labels - stable
        for bucket in (kinds[0], "total"):
            stats[bucket].update(counts)
            stats[bucket].update(
                documents=1, groups=groups, labels=labels, stable_groups=stable, stale_groups=stale,
                stable_docs=int(bool(labels) and not stale), stale_docs=int(bool(stale)),
                no_labels_docs=int(not labels), proposed_docs=int(bool(counts["proposed"])),
                unresolved_docs=int(stale > counts["proposed"]),
                review_docs=int(groups > counts["stable"] + counts["proposed"]),
                review_groups=groups - counts["stable"] - counts["proposed"],
            )
    if not stats:
        raise ValueError
    for counts in stats.values():
        for key in ("stable", "stable_review", "empty", "not_found", "ambiguous", "conflict", "proposed"):
            counts.setdefault(key, 0)
    return dict(stats), {"version": 1, "proposals": proposals, "review": queue}


def export_private(path, root, data):
    """Exclusive creation in a private local directory, never inside H1 or a worktree."""
    parent = path.parent.resolve(strict=True)
    if (path.suffix != ".json" or parent.is_relative_to(root.resolve())
            or any(os.path.lexists(p / ".git") for p in (parent, *parent.parents))):
        raise ValueError
    payload = json.dumps(data, sort_keys=True, indent=2) + "\n"
    directory = os.open(parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
    finally:
        os.close(directory)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="trusted H1 root; supply its code directory on PYTHONPATH")
    parser.add_argument("--export", type=Path, help="new private JSON outside Git and H1; never overwrite")
    args = parser.parse_args(argv)
    try:
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            root = args.root.resolve(strict=True)
            sys.dont_write_bytecode = True
            from receipts import colab_lines, drop
            if any(not Path(module.__file__).resolve().is_relative_to(root / "code")
                   for module in (colab_lines, drop)):
                raise ValueError
            stats, data = audit(root, current_source(root))
            if args.export:
                export_private(args.export, root, data)
    except Exception:
        print("Проверка не выполнена. Проверьте входы, версию H1 и права каталога.", file=sys.stderr)
        return 2
    print(json.dumps(stats, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
