"""Single-object ImageNet suggestions: local by default or an explicit internal worker."""
from functools import lru_cache
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
from threading import Lock

from PIL import Image, ImageOps


MODEL_SHA256 = "c0c3f76d93fa3fd6580652a45618618a220fced18babf65774ed169de0432ad5"
MAX_MODEL_BYTES = 15_000_000
_LOCK = Lock()
_REMOTE = object()
_ADDRESS = ("ml", 8081)
FRAME_SIZE = 224
FRAME_BYTES = FRAME_SIZE * FRAME_SIZE * 3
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


def local_session():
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


def _exchange(frame=None):
    # Fixed destination, no proxy, redirects, retries, request metadata or household IDs.
    conn = HTTPConnection(*_ADDRESS, timeout=1 if frame is None else 5)
    try:
        if frame is None:
            conn.request("GET", "/health")
        else:
            conn.request("POST", "/v1/appearance", body=frame,
                         headers={"Content-Type": "application/octet-stream"})
        response = conn.getresponse()
        if response.status != 200 or response.getheader("Content-Type") != "application/json":
            raise RuntimeError("ML service unavailable")
        data = response.read(513)
        if len(data) > 512:
            raise RuntimeError("Oversized ML response")
        return json.loads(data.decode("utf-8"))
    finally:
        conn.close()


def session():
    mode = os.environ.get("PD_APPEARANCE_MODE", "local")
    if mode == "local":
        return local_session()
    if mode == "service":
        try:
            if _exchange() == {"ready": True}:
                return _REMOTE
        except (HTTPException, OSError, RuntimeError, ValueError):
            pass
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
    # Only the exact center crop used for inference crosses the internal network.
    frame = ImageOps.fit(image, (256, 256), method=Image.Resampling.BILINEAR)
    crop = frame.crop((16, 16, 240, 240))
    if model is _REMOTE:
        result = _exchange(crop.convert("RGB").tobytes())
        if (not isinstance(result, dict) or set(result) != {"name"}
                or result["name"] is not None and result["name"] not in PRODUCTS.values()):
            raise RuntimeError("Unexpected ML response")
        return result["name"]
    return classify_crop(crop, model)


def classify_crop(crop, model):
    import numpy as np

    pixels = np.asarray(crop, dtype=np.float32) / 255.0
    if pixels.std(axis=(0, 1)).max() < 0.025:
        return None
    pixels -= [0.485, 0.456, 0.406]
    pixels /= [0.229, 0.224, 0.225]
    tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])
    logits = model.run(None, {model.get_inputs()[0].name: tensor})[0]
    return _candidate(logits)
