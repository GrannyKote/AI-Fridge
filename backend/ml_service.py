"""Internal, bounded MobileNet inference. No database or application settings."""
import asyncio
from contextlib import asynccontextmanager
from threading import BoundedSemaphore

from fastapi import FastAPI, HTTPException, Request
from PIL import Image

from app.services import appearance, receipt_bounds


@asynccontextmanager
async def lifespan(app):
    app.state.model = appearance.local_session()
    app.state.bounds = receipt_bounds.local_session()
    yield
    app.state.model = None
    app.state.bounds = None


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
_slot = BoundedSemaphore(1)


@app.get("/health")
async def health():
    if app.state.model is None:
        raise HTTPException(503, "Model unavailable")
    return {"ready": True}


async def _read(request, size=appearance.FRAME_BYTES):
    frame = bytearray()
    async for chunk in request.stream():
        if len(frame) + len(chunk) > size:
            raise HTTPException(413, "Frame too large")
        frame.extend(chunk)
    if len(frame) != size:
        raise HTTPException(422, "Invalid frame size")
    return bytes(frame)


def _infer(frame, model):
    # The slot stays held until the native call finishes, even on client timeout.
    if not _slot.acquire(blocking=False):
        raise HTTPException(503, "Model busy")
    try:
        crop = Image.frombytes("RGB", (appearance.FRAME_SIZE, appearance.FRAME_SIZE), frame)
        return appearance.classify_crop(crop, model)
    finally:
        _slot.release()


@app.post("/v1/appearance")
async def classify(request: Request):
    if app.state.model is None:
        raise HTTPException(503, "Model unavailable")
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Expected RGB frame")
    if request.headers.get("content-length") != str(appearance.FRAME_BYTES):
        raise HTTPException(413, "Expected a fixed-size RGB frame")
    try:
        frame = await asyncio.wait_for(_read(request), timeout=1)
    except TimeoutError:
        raise HTTPException(408, "Frame timeout") from None
    try:
        name = await asyncio.wait_for(asyncio.to_thread(_infer, frame, app.state.model), timeout=3)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Model unavailable") from None
    return {"name": name}


@app.get("/v1/receipt-bounds")
async def bounds_status():
    return {"available": app.state.bounds is not None}


def _infer_bounds(frame, model):
    if not _slot.acquire(blocking=False):
        raise HTTPException(503, "Model busy")
    try:
        return receipt_bounds.predict_frame(frame, model)
    finally:
        _slot.release()


@app.post("/v1/receipt-bounds")
async def bounds(request: Request):
    if app.state.bounds is None:
        raise HTTPException(503, "Model unavailable")
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(415, "Expected grayscale frame")
    if request.headers.get("content-length") != str(receipt_bounds.FRAME_BYTES):
        raise HTTPException(413, "Expected a fixed-size grayscale frame")
    try:
        frame = await asyncio.wait_for(_read(request, receipt_bounds.FRAME_BYTES), 1)
        box = await asyncio.wait_for(asyncio.to_thread(_infer_bounds, frame, app.state.bounds), 3)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Model unavailable") from None
    return {"box": box}
