"""One local CPU worker. Binary Unix socket, no HTTP, no database, no receipt files."""
from hashlib import sha256
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import sys

from PIL import Image


SOCKET = Path("/run/pd-ocr/ocr.sock")
MODELS = {
    "ch_PP-OCRv5_det_mobile.onnx": "4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae",
    "eslav_PP-OCRv5_rec_mobile.onnx": "08705d6721849b1347d26187f15a5e362c431963a2a62bfff4feac578c489aab",
}


def _offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
        raise PermissionError


def load_engine(folder):
    paths = []
    for name, digest in MODELS.items():
        path = folder / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 16 * 1024**2
                or sha256(path.read_bytes()).hexdigest() != digest):
            raise ValueError("Invalid model")
        paths.append(str(path.resolve()))
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
    engine = RapidOCR(params={
        "Global.use_cls": False, "Global.text_score": .4, "Global.log_level": "error",
        "Det.ocr_version": OCRVersion.PPOCRV5, "Rec.ocr_version": OCRVersion.PPOCRV5,
        "Det.model_type": ModelType.MOBILE, "Rec.model_type": ModelType.MOBILE,
        "Rec.lang_type": LangRec.ESLAV, "Det.model_path": paths[0], "Rec.model_path": paths[1],
        "EngineConfig.onnxruntime.intra_op_num_threads": 1,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
    })
    # Resolve both lazy sessions before advertising readiness.
    engine._load_det_model()
    engine._load_rec_model()
    return engine


def lines(output):
    """Same 0.6-height grouping as the H1 benchmark, without any label dependency."""
    if not output.txts:
        return ""
    if len(output.txts) > 1000:
        raise ValueError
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


def _read(conn, n):
    data = bytearray(n)
    view = memoryview(data)
    while view:
        received = conn.recv_into(view)
        if not received:
            raise EOFError
        view = view[received:]
    return data


def handle(conn, engine):
    conn.settimeout(3)
    width, height = struct.unpack("!II", _read(conn, 8))
    if not 32 <= min(width, height) <= max(width, height) <= 2900 or width * height > 8_300_000:
        raise ValueError
    pixels = _read(conn, width * height)
    frame = Image.frombytes("L", (width, height), bytes(pixels))
    text = lines(engine(frame.convert("RGB")))
    if len(text) > 32000 or len(text.splitlines()) > 500 or any(len(s) > 512 for s in text.splitlines()):
        raise ValueError
    payload = text.encode("utf-8")
    conn.sendall(struct.pack("!I", len(payload)) + payload)


def serve(engine):
    if SOCKET.exists():
        if not stat.S_ISSOCK(SOCKET.lstat().st_mode):
            raise ValueError
        SOCKET.unlink()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(SOCKET))
        SOCKET.chmod(0o660)
        server.listen(1)
        while True:
            conn, _ = server.accept()
            with conn:
                signal.alarm(22)
                try:
                    handle(conn, engine)
                except Exception:
                    # Fail closed by closing this socket; never log input, output or errors.
                    pass
                finally:
                    signal.alarm(0)


if __name__ == "__main__":
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    sys.addaudithook(_offline)
    serve(load_engine(Path("/models")))
