"""Optional CPU suggestion for the purchase list, not a paper detector or automatic crop."""
from hashlib import sha256
from math import isfinite
import os
from pathlib import Path

from PIL import Image


FRAME_SIZE = 224
FRAME_BYTES = FRAME_SIZE ** 2
MODEL_SHA256 = "a002ae4156a02ce4504c0941a0d2a3252fa22dce513c95ff49b5daa67f3f36c8"
LEGACY_SHA256 = "14b940eee975260e87036a5e8dc709ade87f7fb31616b8d358fca345360611a4"
MAX_MODEL_BYTES = 6_000_000
Box = tuple[float, float, float, float]


def local_session():
    """Load once at worker startup. Invalid/missing weights disable only this capability."""
    value = os.environ.get("PD_RECEIPT_BOUNDS_MODEL")
    if not value:
        return None
    try:
        with Path(value).open("rb") as source:
            data = source.read(MAX_MODEL_BYTES + 1)
        if len(data) > MAX_MODEL_BYTES or sha256(data).hexdigest() not in (MODEL_SHA256, LEGACY_SHA256):
            return None
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = opts.inter_op_num_threads = 1
        return ort.InferenceSession(data, opts, providers=["CPUExecutionProvider"])
    except Exception:  # Native optional runtime may fail before constructing a session.
        return None


def prepare_frame(image: Image.Image) -> bytes:
    """Caller supplies an already oriented image. Preserve the whole field of view."""
    return image.convert("L").resize((FRAME_SIZE, FRAME_SIZE), Image.Resampling.BOX).tobytes()


def predict_frame(frame: bytes, model) -> Box | None:
    """Return normalized (top, right, bottom, left). Runtime errors propagate to the worker."""
    if len(frame) != FRAME_BYTES:
        raise ValueError("Expected a 224x224 grayscale frame")
    if model is None:
        return None
    import numpy as np

    pixels = np.frombuffer(frame, dtype=np.uint8).reshape(FRAME_SIZE, FRAME_SIZE)
    if pixels.min() == pixels.max():
        return None
    gray = pixels.astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
    tensor = ((gray - mean) / std)[None]
    output = model.run(["bounds"], {"image": tensor})[0]
    if output.shape != (1, 4):
        return None
    top, right, bottom, left = box = tuple(float(v) for v in output[0])
    if not all(isfinite(v) and 0 <= v <= 1 for v in box):
        return None
    if bottom - top < 0.08 or right - left < 0.08:
        return None
    return box


def predict_box(image: Image.Image, model) -> Box | None:
    return predict_frame(prepare_frame(image), model)
