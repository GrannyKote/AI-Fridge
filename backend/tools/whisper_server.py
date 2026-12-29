"""Private CPU worker. No database, family data, audio files or model downloads."""
import asyncio
from contextlib import asynccontextmanager
from hashlib import file_digest
from io import BytesIO
from pathlib import Path
from threading import Lock

import av
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.services.speech_contract import (
    FORMATS, MAX_FILE, MAX_SECONDS, MAX_TEXT, NO_STORE, bounded_body, failure, mime,
)

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
WEIGHTS = {
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
RATE = 16_000
SLOT = Lock()


def load_model(root: Path):
    from faster_whisper import WhisperModel

    location = root if (root / "model.bin").is_file() else root / "snapshots" / REVISION
    for name, expected in WEIGHTS.items():
        with (location / name).open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != expected:
                raise RuntimeError(f"Invalid Whisper small weights: {name}")
    return WhisperModel(str(location), device="cpu", compute_type="int8",
                        cpu_threads=2, num_workers=1, local_files_only=True)


def decode(data: bytes, kind: str) -> np.ndarray:
    """Cap decoded samples, not container metadata. Accept only one audio stream."""
    format_name = FORMATS.get(kind)
    if not format_name:
        raise failure(415)
    chunks = []
    count = 0

    def append(frames):
        nonlocal count
        for frame in frames:
            count += frame.samples
            if count > RATE * MAX_SECONDS:
                raise failure(413)
            chunks.append(frame.to_ndarray().reshape(-1))

    try:
        # BytesIO is the only source. Do not resolve media URLs or external tracks.
        with av.open(BytesIO(data), format=format_name, options={"protocol_whitelist": "pipe"}) as container:
            if len(container.streams) != 1 or len(container.streams.audio) != 1:
                raise failure(415)
            codec = container.streams.audio[0].codec_context
            if (codec.name not in {"aac", "opus", "vorbis", "pcm_s16le", "pcm_s24le", "pcm_f32le"}
                    or codec.channels not in (1, 2) or not 8000 <= codec.sample_rate <= 48000):
                raise failure(415)
            codec.thread_count = 1
            converter = av.AudioResampler(format="flt", layout="mono", rate=RATE)
            for frame in container.decode(audio=0):
                append(converter.resample(frame))
            append(converter.resample(None))
    except (av.FFmpegError, ValueError, OverflowError, EOFError):
        raise failure(415) from None
    if count < RATE // 4:
        raise failure(422)
    samples = np.concatenate(chunks)
    if not np.isfinite(samples).all() or np.max(np.abs(samples)) < 0.003:
        raise failure(422)
    return samples


def recognize(model, data: bytes, kind: str) -> str:
    # The worker keeps the slot until native code returns, even if HTTP timed out.
    if not SLOT.acquire(blocking=False):
        raise failure(429)
    try:
        samples = decode(data, kind)
        segments, _ = model.transcribe(
            samples, language="ru", task="transcribe", beam_size=1, temperature=0.0,
            condition_on_previous_text=False, max_new_tokens=96,
            vad_filter=True, vad_parameters={"min_speech_duration_ms": 150},
        )
        text = " ".join(" ".join(part.text for part in segments).split())
        if not text or len(text) > MAX_TEXT or not any(char.isalnum() for char in text):
            raise failure(422)
        return text
    except HTTPException:
        raise
    except Exception:
        # Never expose decoded content, model exceptions or decoder diagnostics.
        raise failure(503) from None
    finally:
        SLOT.release()


@asynccontextmanager
async def lifespan(app):
    av.logging.set_level(av.logging.PANIC)
    app.state.model = load_model(Path("/model"))
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health():
    return JSONResponse({"available": getattr(app.state, "model", None) is not None}, headers=NO_STORE)


@app.post("/transcribe")
async def transcribe(request: Request):
    kind = mime(request.headers.get("content-type"))
    if kind not in FORMATS:
        raise failure(415)
    if SLOT.locked():
        raise failure(429)
    data = await bounded_body(request, MAX_FILE)
    try:
        async with asyncio.timeout(16):
            text = await asyncio.to_thread(recognize, app.state.model, data, kind)
    except TimeoutError:
        raise failure(504) from None
    return JSONResponse({"text": text}, headers=NO_STORE)
