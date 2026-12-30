"""Private previews only. No stock changes and no persistent OCR journal."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from ..dependencies import require_group_member
from ..services import appearance, receipt_region
from ..services.recognition import Unreadable, preview
from ..services.recognition_image import MAX_BYTES, Unavailable, Unsupported, read_image
from ..services.receipt_pdf import read_pdf
from ..services.receipt_dictionary import base_names, suggest_name
from ..services.receipt_semantics import candidates, context_candidates, retail_candidates
from ..services.receipt_metrics import metrics


router = APIRouter(prefix="/api/groups/{group_id}/recognition", tags=["recognition"],
                   dependencies=[Depends(require_group_member)])


@router.get("/status")
def status():
    result = {"appearance": appearance.session() is not None}
    if receipt_region.available():
        result["receipt_bounds"] = True
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.post("/{mode}", openapi_extra={"requestBody": {
    "required": True,
    "content": {"multipart/form-data": {"schema": {
        "type": "object", "properties": {
            "file": {"type": "string", "format": "binary"},
            "text": {"type": "string", "maxLength": 32000},
            "crop": {"type": "string", "maxLength": 128, "description": "Receipt photo only: [top,right,bottom,left]"},
        },
        "oneOf": [{"required": ["file"]}, {"required": ["text"]}],
    }}},
}})
async def recognize(mode: Literal["qr", "barcode", "receipt", "expiry", "product", "appearance", "bounds"],
                    request: Request, boxes: bool = False):
    """Send JPEG/PNG/WebP, a PDF receipt, or one text field."""
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or len(length) > 12:
        raise HTTPException(411, "Нужен известный размер формы.")
    if int(length) > MAX_BYTES + 65536:
        raise HTTPException(413, "Размер файла не должен превышать 8 МиБ.")
    is_pdf = False
    region = None
    async with request.form(max_files=1, max_fields=1, max_part_size=128000) as form:
        file, text = form.get("file"), form.get("text")
        if "crop" in form:
            value = form["crop"]
            if mode != "receipt" or not isinstance(file, UploadFile) or not isinstance(value, str) or len(value) > 128:
                raise HTTPException(422, "Область доступна только для фотографии чека.")
            try:
                region = json.loads(value)
            except ValueError:
                pass
            if not receipt_region.valid(region):
                raise HTTPException(422, "Некорректные границы области.")
        if (len(form.multi_items()) != (2 if region else 1) or not (
                isinstance(file, UploadFile) and text is None or file is None and isinstance(text, str))):
            raise HTTPException(422, "Передайте только файл или только текст.")
        if mode == "appearance" and not file:
            raise HTTPException(422, "Для распознавания по виду нужно фото одного продукта.")
        if mode == "bounds" and not file:
            raise HTTPException(422, "Для выделения области нужно фото чека.")
        if file:
            data = await file.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "Размер файла не должен превышать 8 МиБ.")
            is_pdf = data.startswith(b"%PDF-") or (file.content_type or "").partition(";")[0].lower() == "application/pdf"
            if is_pdf and (mode != "receipt" or region):
                raise HTTPException(415, "PDF можно выбрать только для кассового чека.")
            if is_pdf and not data.startswith(b"%PDF-"):
                raise HTTPException(415, "Выберите читаемый PDF с чеком.")
    measured = ("pdf" if is_pdf else "photo") if mode == "receipt" and file else None
    completed = None
    geometry = None
    try:
        if is_pdf:
            text = await run_in_threadpool(read_pdf, data)
        elif mode == "bounds":
            box = await run_in_threadpool(read_image, mode, data)
            return JSONResponse({"box": box}, headers={"Cache-Control": "no-store"})
        elif boxes and mode == "receipt" and file:
            geometry = await run_in_threadpool(read_image, mode, data, region, boxes=True)
            text = geometry.text
        elif region:
            text = await run_in_threadpool(read_image, mode, data, region)
        elif file:
            text = await run_in_threadpool(read_image, mode, data)
        draft = preview(mode, text, photo=data if file else None)
        if mode == "receipt":
            if geometry is not None:
                from ..services.receipt_geometry import attach_boxes
                attach_boxes(draft, geometry, region=region)
            draft["base_names"] = base_names()
            for item in draft["items"]:
                if suggestion := suggest_name(item["name"]):
                    item["suggested_name"] = suggestion
                alternatives = [name for name in candidates(item["name"]) if name != suggestion]
                if not alternatives and not suggestion:
                    alternatives = context_candidates(item["name"])
                if not alternatives and not suggestion:
                    alternatives = retail_candidates(item["name"])
                if alternatives:
                    item["suggested_names"] = alternatives
        if is_pdf:
            draft["source"] = "pdf"
        elif region:
            draft["warning"] = "Прочитана только выделенная часть. Проверьте, не пропущены ли товары и итог."
        completed = draft
    except Unsupported as exc:
        raise HTTPException(415, str(exc)) from exc
    except Unreadable as exc:
        raise HTTPException(422, str(exc)) from exc
    except Unavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    finally:
        if measured:
            metrics.record(measured, completed)
    return JSONResponse(draft, headers={"Cache-Control": "no-store"})
