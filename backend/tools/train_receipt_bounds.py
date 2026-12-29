"""Offline H1 experiment. Keep all images in memory and report aggregates only."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import mean, median
import sys


SEED = 910
VIEWS = 32
EPOCHS = 24
HOLDOUT = 8


def group(stem):
    return stem.split(".", 1)[0]


def partition(labels, checkpoints):
    """Do not read image or annotation contents when selecting the control."""
    old = {group(path.stem.removeprefix("purchase-from-")) for path in checkpoints}
    groups = {group(path.stem) for path in labels}
    if len(checkpoints) != 2 or len(old) != 2 or not old <= groups:
        raise ValueError("Cannot identify the two previous training images")
    if len(groups) != 39 or len(labels) != len(groups):
        raise ValueError("Expected one annotation per original, 39 originals")

    def rank(key):
        return sha256(("pd-h1-910:" + key).encode()).digest()

    held = set(sorted(groups - old, key=rank)[:HOLDOUT])
    train = [p for p in sorted(labels) if group(p.stem) not in held]
    test = [p for p in sorted(labels) if group(p.stem) in held]
    return train, test


def read_rows(labels, prepared):
    from PIL import Image, ImageOps
    from app.services.receipt_bounds import prepare_frame

    rows = []
    for path in labels:
        label = json.loads(path.read_text(encoding="utf-8"))
        box = tuple(float(label[k]) for k in ("top", "right", "bottom", "left"))
        top, right, bottom, left = box
        if not (0 <= top < bottom <= 1 and 0 <= left < right <= 1):
            raise ValueError("Invalid H1 annotation")
        with Image.open(prepared / (path.stem + ".png")) as image:
            rows.append((prepare_frame(ImageOps.exif_transpose(image)), box))
    return rows


def variants(frame, box, rng):
    import numpy as np
    from PIL import Image

    image = Image.frombytes("L", (224, 224), frame)
    gray = np.asarray(image, dtype=np.float32) / 255
    yield gray, box
    for _ in range(VIEWS - 1):
        sx, sy = rng.uniform(.92, 1.08, 2)
        dx, dy = (1 - sx) / 2 + rng.uniform(-.05, .05), (1 - sy) / 2 + rng.uniform(-.05, .05)
        warp = (1 / sx, 0, -224 * dx / sx, 0, 1 / sy, -224 * dy / sy)
        moved = image.transform(image.size, Image.Transform.AFFINE, warp,
                                resample=Image.Resampling.BILINEAR, fillcolor=30)
        pixels = (np.asarray(moved, dtype=np.float32) / 255) * rng.uniform(.85, 1.15)
        target = np.asarray(box) * (sy, sx, sy, sx) + (dy, dx, dy, dx)
        target = np.clip(target, 0, 1)
        if target[2] <= target[0] or target[1] <= target[3]:
            yield gray, box
        else:
            yield np.clip(pixels, 0, 1), target


def features_for(model, rows):
    import numpy as np
    import torch

    rng = np.random.default_rng(SEED)
    center = torch.tensor([.485, .456, .406]).view(1, 3, 1, 1)
    scale = torch.tensor([.229, .224, .225]).view(1, 3, 1, 1)
    maps, targets = [], []
    with torch.no_grad():
        for frame, box in rows:
            pixels, boxes = zip(*variants(frame, box, rng))
            gray = torch.from_numpy(np.stack(pixels).astype(np.float32))[:, None]
            maps.append(model.features((gray - center) / scale))
            targets.append(torch.tensor(np.stack(boxes), dtype=torch.float32))
    return torch.cat(maps), torch.cat(targets)


def loss(pred, target):
    import torch
    import torch.nn.functional as F

    def area(top, right, bottom, left):
        return (right - left).relu() * (bottom - top).relu()

    t, r, b, l = pred.unbind(1)
    T, R, B, L = target.unbind(1)
    inter = area(torch.maximum(t, T), torch.minimum(r, R), torch.minimum(b, B), torch.maximum(l, L))
    union = area(t, r, b, l) + area(T, R, B, L) - inter
    return F.smooth_l1_loss(pred, target, beta=.05) + .2 * (1 - inter / union.clamp_min(1e-6)).mean()


def fit(model, rows, prior):
    import torch

    torch.manual_seed(SEED)
    model.eval()
    model.features.requires_grad_(False)
    maps, targets = features_for(model, rows)
    for head in (model.first, model.second):
        # Keep H1's two learned feature projections, discard single-image regression biases.
        with torch.no_grad():
            head.out.weight.zero_()
            head.out.bias.copy_(torch.logit(torch.tensor(prior), eps=.01))
        head.train()
        optimizer = torch.optim.AdamW(head.parameters(), lr=.001)
        schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, EPOCHS)
        for _ in range(EPOCHS):
            for idx in torch.randperm(len(maps)).split(32):
                optimizer.zero_grad(set_to_none=True)
                objective = loss(head(maps[idx]), targets[idx])
                objective.backward()
                optimizer.step()
            schedule.step()
    model.eval()


def freeze(model, output):
    import onnx
    import onnxruntime as ort
    import torch

    buf = io.BytesIO()
    torch.onnx.export(model, (torch.zeros(1, 3, 224, 224),), buf, input_names=["image"],
                      output_names=["bounds"], opset_version=17, dynamo=False)
    data = buf.getvalue()
    onnx.checker.check_model(data)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(data, opts, providers=["CPUExecutionProvider"])
    with output.open("xb") as stream:
        stream.write(data)
    print("ONNX bytes", len(data), "sha256", sha256(data).hexdigest(), flush=True)
    return session


def overlap(pred, target):
    if pred is None:
        return 0., 0.
    t, r, b, l = pred
    T, R, B, L = target
    inter = max(0, min(b, B) - max(t, T)) * max(0, min(r, R) - max(l, L))
    truth = (B - T) * (R - L)
    return inter / ((b - t) * (r - l) + truth - inter), inter / truth


def report(rows, original, trained, prior, session):
    import numpy as np
    import torch
    from app.services.receipt_bounds import predict_frame

    class Monitor:
        def run(self, keys, inputs):
            self.tensor = torch.from_numpy(inputs["image"])
            self.pred = session.run(keys, inputs)
            return self.pred

    monitor = Monitor()
    scores = {name: [] for name in ("full", "train_median", "old", "onnx")}
    errors = []
    with torch.no_grad():
        for frame, target in rows:
            if len(set(frame)) < 2:
                raise ValueError("Empty evaluation frame")
            prediction = predict_frame(frame, monitor)
            old = original(monitor.tensor)[0].tolist()
            errors.append(float(np.abs(monitor.pred[0] - trained(monitor.tensor).numpy()).max()))
            if old[2] - old[0] < .08 or old[1] - old[3] < .08:
                old = None
            for name, box in (("full", (0, 1, 1, 0)), ("train_median", prior),
                              ("old", old), ("onnx", prediction)):
                scores[name].append(overlap(box, target))
    for name, values in scores.items():
        iou, coverage = zip(*values)
        print(name, "n", len(values), "mean", round(mean(iou), 5), "median", round(median(iou), 5),
              ">=.5", sum(x >= .5 for x in iou), ">=.75", sum(x >= .75 for x in iou),
              "mean_coverage", round(mean(coverage), 5), "coverage>=.95", sum(x >= .95 for x in coverage))
    print("max_abs_onnx_error", max(errors))


def run(h1, output):
    import copy
    import torch
    from tools.export_receipt_bounds import load_heads

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    paths = sorted((h1 / "code/.model-cache").glob("purchase-from-*.pt"))
    labels = list((h1 / "receipts/raw/bounds").glob("*.json"))
    train, test = partition(labels, paths)
    prepared = h1 / "receipts/prepared"
    rows = read_rows(train, prepared)
    prior = tuple(median(axis) for axis in zip(*(box for _, box in rows)))
    original = load_heads(paths)
    trained = copy.deepcopy(original)
    fit(trained, rows, prior)
    session = freeze(trained, output)
    control = read_rows(test, prepared)
    if {x for x, _ in rows} & {x for x, _ in control}:
        raise ValueError("Duplicate frame across split")
    report(control, original, trained, prior, session)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--h1", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    run(args.h1, args.output)
