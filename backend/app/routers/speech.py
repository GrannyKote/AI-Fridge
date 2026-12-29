"""Private, non-persistent preview. No remote fallback, stock changes or history."""
import asyncio
from http.client import HTTPConnection, HTTPException as TransportError
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from ..dependencies import require_group_member
from ..services.speech_contract import (
    ERRORS, FORMATS, MAX_FILE, MAX_FORM, MAX_TEXT, NO_STORE, bounded_body, failure, mime,
)

router = APIRouter(prefix="/api/groups/{group_id}/speech", tags=["speech"],
                   dependencies=[Depends(require_group_member)])


def _worker(data: bytes | None = None, kind: str = "") -> dict:
    # Fixed private destination. No proxy variables, redirects, cookies or retries.
    conn = HTTPConnection("whisper", 8090, timeout=1)
    try:
        if data is None:
            conn.request("GET", "/health")
        else:
            conn.request("POST", "/transcribe", data, {"Content-Type": kind})
            conn.sock.settimeout(18)
        response = conn.getresponse()
        if response.status != 200:
            raise failure(response.status if response.status in ERRORS else 503)
        raw = response.read(8193)
        if len(raw) > 8192:
            raise failure(503)
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise failure(503)
        return result
    except TimeoutError:
        raise failure(504) from None
    except (OSError, TransportError, ValueError, RecursionError):
        raise failure(503) from None
    finally:
        conn.close()


@router.get("/status")
async def status():
    available = False
    if os.getenv("PD_WHISPER_ENABLED") == "1":
        try:
            async with asyncio.timeout(1.5):
                available = (await asyncio.to_thread(_worker)).get("available") is True
        except (HTTPException, TimeoutError):
            pass
    return JSONResponse({"available": available}, headers=NO_STORE)


async def _upload(request: Request) -> tuple[bytes, str]:
    if mime(request.headers.get("content-type")) != "multipart/form-data":
        raise failure(415)
    raw = await bounded_body(request, MAX_FORM)

    async def stream():
        yield raw
        yield b""

    parser = MultiPartParser(request.headers, stream(), max_files=1, max_fields=0)
    # No rollover to disk even when a client omits Content-Length.
    parser.spool_max_size = MAX_FORM + 1
    try:
        form = await parser.parse()
    except Exception:
        raise failure(422) from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile) or not file.size:
            raise failure(422)
        kind = mime(file.content_type)
        if kind not in FORMATS:
            raise failure(415)
        if file.size > MAX_FILE:
            raise failure(413)
        return await file.read(), kind
    finally:
        await form.close()


@router.post("", openapi_extra={"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["file"],
                                      "properties": {"file": {"type": "string", "format": "binary"}}}}
}}})
async def speech(request: Request):
    if os.getenv("PD_WHISPER_ENABLED") != "1":
        raise failure(503)
    data, kind = await _upload(request)
    try:
        async with asyncio.timeout(20):
            text = (await asyncio.to_thread(_worker, data, kind)).get("text")
    except TimeoutError:
        raise failure(504) from None
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise failure(422)
    return JSONResponse({"text": text.strip()}, headers=NO_STORE)
