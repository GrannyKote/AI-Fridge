"""Shared by the optional CPU worker and the main API. No application imports."""
import asyncio

from fastapi import HTTPException, Request

MAX_FILE = 960 * 1024
MAX_FORM = 1024 * 1024
MAX_SECONDS = 12
MAX_TEXT = 512
FORMATS = {
    "audio/webm": "matroska",
    "audio/ogg": "ogg",
    "audio/mp4": "mov",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
NO_STORE = {"Cache-Control": "no-store"}
ERRORS = {
    413: "Запишите фразу до 12 секунд и до 960 КиБ.",
    415: "Нужна аудиозапись WebM, Ogg, MP4 или WAV.",
    422: "Не удалось разобрать фразу. Повторите запись или введите текст.",
    429: "Распознавание занято. Повторите через несколько секунд.",
    503: "Локальное распознавание недоступно. Введите текст вручную.",
    504: "Распознавание заняло слишком много времени. Введите текст вручную.",
}


def failure(status: int) -> HTTPException:
    return HTTPException(status, ERRORS[status], headers=NO_STORE)


def mime(value: str | None) -> str:
    return (value or "").partition(";")[0].strip().lower()


async def bounded_body(request: Request, limit: int) -> bytes:
    length = request.headers.get("content-length")
    if length is not None and (not length.isdecimal() or len(length) > 10 or int(length) > limit):
        raise failure(413)
    data = bytearray()
    try:
        async with asyncio.timeout(8):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise failure(413)
                data.extend(chunk)
    except TimeoutError:
        raise failure(504) from None
    if not data:
        raise failure(422)
    return bytes(data)
