"""Single-object ImageNet suggestions. No downloads or external calls in the request path."""
from functools import lru_cache
from hashlib import sha256
import os
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps


MODEL_SHA256 = "c0c3f76d93fa3fd6580652a45618618a220fced18babf65774ed169de0432ad5"
MAX_MODEL_BYTES = 15_000_000
_LOCK = Lock()
# Zero-based ImageNet-1K indices from ONNX Model Zoo synset.txt, not a food-only softmax.
PRODUCTS = {
    936: "Капуста белокочанная", 937: "Брокколи", 938: "Цветная капуста",
    939: "Кабачок", 943: "Огурцы", 944: "Артишок", 945: "Сладкий перец",
    948: "Яблоко", 949: "Клубника", 950: "Апельсин", 951: "Лимон",
    952: "Инжир", 953: "Ананас", 954: "Банан", 957: "Гранат",
}


def verified(data):
    return sha256(data).hexdigest() == MODEL_SHA256


@lru_cache(maxsize=1)
def _load(path, mtime_ns, size):
    if size > MAX_MODEL_BYTES:
        return None
    with path.open("rb") as stream:
        data = stream.read(MAX_MODEL_BYTES + 1)
    if not verified(data):
        return None
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])


def session():
    value = os.environ.get("PD_APPEARANCE_MODEL")
    if not value:
        return None
    path = Path(value)
    try:
        stat = path.stat()
        with _LOCK:
            return _load(path, stat.st_mtime_ns, stat.st_size)
    except Exception:  # Optional runtime, including native ONNX provider initialization failures.
        return None


def _candidate(logits):
    import numpy as np

    scores = np.asarray(logits, dtype=np.float64).reshape(-1)
    if scores.size != 1000 or not np.isfinite(scores).all():
        return None
    best = int(scores.argmax())
    likelihoods = np.exp(scores - scores[best])
    probabilities = likelihoods / likelihoods.sum()
    margin = probabilities[best] - np.partition(probabilities, -2)[-2]
    if probabilities[best] < 0.55 or margin < 0.20:
        return None
    return PRODUCTS.get(best)


def classify(image, model):
    import numpy as np

    # A single central subject, as in ImageNet evaluation. Do not classify an empty frame.
    frame = ImageOps.fit(image, (256, 256), method=Image.Resampling.BILINEAR)
    pixels = np.asarray(frame.crop((16, 16, 240, 240)), dtype=np.float32) / 255.0
    if pixels.std(axis=(0, 1)).max() < 0.025:
        return None
    pixels -= [0.485, 0.456, 0.406]
    pixels /= [0.229, 0.224, 0.225]
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    logits = model.run(None, {model.get_inputs()[0].name: tensor})[0]
    return _candidate(logits)
