"""Local paired H1 evaluation. Never emit paths, receipt text, labels or per-image scores."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import monotonic

from PIL import Image, ImageOps

from tools import check_h1_receipts as h1


MODELS = {
    "ch_PP-OCRv5_det_mobile.onnx": "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae",
    "eslav_PP-OCRv5_rec_mobile.onnx": "08705d6721849b1347d26187f15a5e362c431963a2a62bfff4feac578c489aab",
}


def _offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise PermissionError("This evaluation is offline")


def _engine(folder):
    paths = []
    for name, digest in MODELS.items():
        path = folder / name
        if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Model mismatch")
        paths.append(str(path.resolve()))
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    return RapidOCR(params={
        "Global.use_cls": False, "Global.text_score": .4, "Global.log_level": "error",
        "Det.ocr_version": OCRVersion.PPOCRV5, "Rec.ocr_version": OCRVersion.PPOCRV5,
        "Det.model_type": ModelType.MOBILE, "Rec.model_type": ModelType.MOBILE,
        "Rec.lang_type": LangRec.ESLAV, "Det.model_path": paths[0], "Rec.model_path": paths[1],
        "EngineConfig.onnxruntime.intra_op_num_threads": 1,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })


def _lines(output):
    # Join fragments on one printed row without looking at receipt labels.
    if not output.txts:
        return ""
    parts = []
    for points, text in zip(output.boxes, output.txts, strict=True):
        x, y = zip(*points)
        parts.append(((min(y) + max(y)) / 2, min(x), max(y) - min(y), text))
    rows = []
    for part in sorted(parts):
        if rows:
            previous = rows[-1]
            center = sum(p[0] for p in previous) / len(previous)
            height = sum(p[2] for p in previous) / len(previous)
            if abs(part[0] - center) <= max(1, .6 * height):
                previous.append(part)
                continue
        rows.append([part])
    return "\n".join(" ".join(p[3] for p in sorted(row, key=lambda p: p[1])) for row in rows)


def _local(sample, jobs, engine):
    tesseract, paddle = [], []
    times = Counter()
    for path, labels in jobs:
        frame = _frame(path, None)
        start = monotonic()
        text = h1.image._ocr(frame)
        times["tesseract"] += monotonic() - start
        tesseract.append(score(text, labels))
        start = monotonic()
        output = engine(frame.convert("RGB"))
        text = _lines(output)
        times["paddle"] += monotonic() - start
        paddle.append(score(text, labels))
    report = summarize(sample, tesseract, paddle, False)
    report["seconds"] = {k: round(v, 2) for k, v in times.items()}
    return report


def score(text, labels):
    """Same token containment and draft parser as check_h1_receipts.measure."""
    stats = Counter(ocr_matches=h1.matches(labels, [h1.tokens(s) for s in text.splitlines()]))
    try:
        items = h1.preview("receipt", text)["items"]
    except h1.Unreadable:
        stats["no_draft"] = 1
        return stats
    names = [h1.tokens(i["name"]) for i in items]
    hits = h1.matches(labels, names)
    stats.update(drafts=1, rows=len(items), labelled_name_in_row=hits,
                 exact=(Counter(labels) & Counter(names)).total(),
                 any_hit=int(hits > 0), all_hit=int(hits == len(labels)),
                 both=sum(i["quantity"] is not None and i["price"] is not None for i in items))
    return stats


def archive_records(run, jobs):
    """Do not fall back to EasyOCR, saved labels or snippets for missing predictions."""
    frames = json.loads((run / "report.json").read_bytes())["engines"]["paddle"]
    records = frames["per_frame"]
    names = {path.stem + ".png" for path, _ in jobs}
    if (len(names) != len(jobs) or len(records) != len(jobs)
            or {row["name"] for row in records} != names):
        raise ValueError("Frame mismatch")
    result = {}
    for row in records:
        stem = Path(row["name"]).stem
        file = run / "paddle" / (stem + ".lines.txt")
        if not file.is_file() or file.is_symlink():
            raise ValueError("Missing lines")
        lines = []
        for raw in file.read_text(encoding="utf-8").splitlines():
            confidence, value = raw.split("\t", 1)
            if not 0 <= float(confidence) <= 1:
                raise ValueError("Invalid confidence")
            lines.append(value)
        if len(lines) != row["lines"] or lines[:8] != row["sample"]:
            raise ValueError("Archive and report disagree")
        result[stem] = "\n".join(lines)
    if sum(row["lines"] for row in records) != frames["lines"]:
        raise ValueError("Archive total mismatch")
    return result


def _frame(path, prepared):
    if prepared:
        source = prepared / (path.stem + ".png")
        if source.is_symlink() or not source.is_file():
            raise ValueError("Missing PNG")
        with Image.open(source, formats=["PNG"]) as im:
            if im.width * im.height > 16_000_000:
                raise ValueError("Oversized PNG")
            return im.convert("L")
    return ImageOps.autocontrast(h1.image.prepare_receipt(h1.image._decode(path.read_bytes())))


def _tesseract(task):
    (path, labels), prepared = task
    frame = _frame(path, prepared)
    started = monotonic()
    text = h1.image._ocr(frame)
    elapsed = monotonic() - started
    return score(text, labels), elapsed


def summarize(sample, tesseract, paddle, archived):
    if not len(tesseract) == len(paddle) == sample["evaluated"] or not tesseract:
        raise ValueError("Unpaired results")
    report = dict(sample=sample, mode="historical_png" if archived else "local_jpeg",
                  tesseract=Counter(), paddle=Counter(), paired=Counter())
    for a, b in zip(tesseract, paddle, strict=True):
        report["tesseract"].update(a)
        report["paddle"].update(b)
        for key in ("ocr_matches", "labelled_name_in_row"):
            winner = "tesseract" if a[key] > b[key] else "paddle" if b[key] > a[key] else "tie"
            report["paired"][key + "_" + winner] += 1
    return report


def evaluate(root, archive, workers, models=None):
    if bool(archive) == bool(models):
        raise ValueError("Choose exactly one engine source")
    engine = _engine(models) if models else None
    sample, jobs = h1.labelled_files(root / "receipts/raw")
    if sample["unique"] != 39 or len(jobs) != 39 or len({p.stem for p, _ in jobs}) != 39:
        raise ValueError("Expected exactly 39 distinct labelled inputs")
    if models:
        return _local(sample, jobs, engine)
    prepared = root / "receipts/prepared-2"
    saved = archive_records(archive, jobs)
    paddle = [score(saved[path.stem], labels) for path, labels in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_tesseract, [(job, prepared) for job in jobs]))
    return summarize(sample, [a for a, _ in results], paddle, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--archive", type=Path)
    mode.add_argument("--models", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    try:
        sys.addaudithook(_offline)
        output = evaluate(args.root, args.archive, args.workers, args.models)
    except Exception as error:
        raise SystemExit("No complete comparison: " + type(error).__name__) from None
    print(json.dumps(output, sort_keys=True))
