"""Private previews only. No stock changes and no persistent OCR journal."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from ..dependencies import require_group_member
from ..services import appearance
from ..services.recognition import Unreadable, preview
from ..services.recognition_image import MAX_BYTES, Unavailable, Unsupported, read_image


router = APIRouter(prefix="/api/groups/{group_id}/recognition", tags=["recognition"],
                   dependencies=[Depends(require_group_member)])


@router.get("/status")
def status():
    return JSONResponse({"appearance": appearance.session() is not None}, headers={"Cache-Control": "no-store"})


@router.post("/{mode}", openapi_extra={"requestBody": {
    "required": True,
    "content": {"multipart/form-data": {"schema": {
        "type": "object", "properties": {
            "file": {"type": "string", "format": "binary"},
            "text": {"type": "string", "maxLength": 32000},
        },
        "oneOf": [{"required": ["file"]}, {"required": ["text"]}],
    }}},
}})
async def recognize(mode: Literal["qr", "barcode", "receipt", "expiry", "product", "appearance"],
                    request: Request):
    """Send a multipart form with one file (JPEG/PNG/WebP) OR one text field."""
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or len(length) > 12:
        raise HTTPException(411, "Нужен известный размер формы.")
    if int(length) > MAX_BYTES + 65536:
        raise HTTPException(413, "Размер файла не должен превышать 8 МиБ.")
    async with request.form(max_files=1, max_fields=1, max_part_size=128000) as form:
        file, text = form.get("file"), form.get("text")
        if (len(form.multi_items()) != 1 or
                not (isinstance(file, UploadFile) or isinstance(text, str))):
            raise HTTPException(422, "Передайте только файл или только текст.")
        if mode == "appearance" and not file:
            raise HTTPException(422, "Для распознавания по виду нужно фото одного продукта.")
        if file:
            data = await file.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "Размер файла не должен превышать 8 МиБ.")
    try:
        if file:
            text = await run_in_threadpool(read_image, mode, data)
        draft = preview(mode, text, photo=data if file else None)
    except Unsupported as exc:
        raise HTTPException(415, str(exc)) from exc
    except Unreadable as exc:
        raise HTTPException(422, str(exc)) from exc
    except Unavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return JSONResponse(draft, headers={"Cache-Control": "no-store"})
