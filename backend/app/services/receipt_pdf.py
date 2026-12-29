"""Short-lived PDFium worker. No filenames, persistent copies or receipt logging."""
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import BoundedSemaphore

MAX_BYTES = 8 * 1024 * 1024
MAX_PAGES = 10
MAX_TEXT = 32_000
TIMEOUT = 40
CPU_SECONDS = 35
_SLOT = BoundedSemaphore(1)


def _ocr(page):
    import resource

    # Account for OCR children as well as PDFium in this worker.
    def spent(who):
        usage = resource.getrusage(who)
        return usage.ru_utime + usage.ru_stime

    remaining = CPU_SECONDS - spent(resource.RUSAGE_SELF) - spent(resource.RUSAGE_CHILDREN)
    if remaining <= 0:
        raise TimeoutError
    width, height = page.get_size()
    if not all(math.isfinite(d) and 1 <= d <= 100_000 for d in (width, height)):
        return ""
    scale = min(3, 3200 / max(width, height), math.sqrt(4_000_000 / (width * height)))
    if min(width, height) * scale < 32:
        return ""
    bitmap = page.render(scale=scale, grayscale=True, draw_annots=False)
    try:
        image = bitmap.to_pil()
        pixels = f"P5\n{image.width} {image.height}\n255\n".encode() + image.tobytes()
    finally:
        bitmap.close()
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "rus+eng", "--psm", "6"],
            input=pixels, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=min(5, remaining), check=True,
        )
    except subprocess.TimeoutExpired:
        raise TimeoutError from None
    except (OSError, subprocess.CalledProcessError):
        return ""
    return result.stdout.decode("utf-8", "ignore").strip()


def _extract(pdfium, data):
    pages = []
    native = ocr = 0
    with pdfium.PdfDocument(data) as doc:
        if not 1 <= len(doc) <= MAX_PAGES:
            return {"error": "pages"}
        for index in range(len(doc)):
            page = doc[index]
            try:
                layer = page.get_textpage()
                try:
                    if layer.count_chars() > MAX_TEXT:
                        return {"error": "text"}
                    value = layer.get_text_range().strip()
                finally:
                    layer.close()
                if value:
                    native += 1
                else:
                    value = _ocr(page)
                    ocr += bool(value)
                pages.append("\n".join(line.rstrip() for line in value.splitlines() if line.strip()))
            finally:
                page.close()
    text = "\n".join(filter(None, pages))
    if len(text) > MAX_TEXT:
        return {"error": "text"}
    return {"pages": len(pages), "native": native, "ocr": ocr, "text": text}


def _worker():
    import resource

    for kind, limit in (
        (resource.RLIMIT_AS, 512 * 1024 * 1024),
        (resource.RLIMIT_CPU, CPU_SECONDS), (resource.RLIMIT_NOFILE, 48),
        (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(kind, (limit, limit))
    try:
        import pypdfium2 as pdfium
    except (ImportError, OSError):
        return {"error": "dependency"}
    try:
        return _extract(pdfium, sys.stdin.buffer.read(MAX_BYTES + 1))
    except TimeoutError:
        return {"error": "timeout"}
    except Exception:
        return {"error": "invalid"}


def _inspect(data: bytes) -> dict:
    from .recognition import Unreadable
    from .recognition_image import Unavailable, Unsupported

    if len(data) > MAX_BYTES:
        raise Unsupported("Размер PDF не должен превышать 8 МиБ.")
    if not data.startswith(b"%PDF-"):
        raise Unsupported("Нужен PDF-файл чека.")
    if not _SLOT.acquire(blocking=False):
        raise Unavailable("Чтение PDF занято. Повторите через несколько секунд.")
    try:
        with subprocess.Popen(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd="/tmp", start_new_session=True,
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"},
        ) as child:
            try:
                output, _ = child.communicate(input=data, timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.communicate()
                raise Unavailable("Чтение PDF заняло слишком много времени.") from None
            if child.returncode or len(output) > 256_000:
                raise Unreadable("Не удалось безопасно прочитать PDF.")
            result = json.loads(output)
    except (OSError, json.JSONDecodeError):
        raise Unavailable("Модуль чтения PDF недоступен.") from None
    finally:
        _SLOT.release()
    error = result.get("error")
    if error == "dependency":
        raise Unavailable("Модуль чтения PDF не установлен.")
    if error == "timeout":
        raise Unavailable("Чтение PDF заняло слишком много времени.")
    if error == "pages":
        raise Unreadable("Допустим PDF от 1 до 10 страниц.")
    if error == "text":
        raise Unreadable("Допустимо до 32 000 знаков в чеке.")
    if error:
        raise Unreadable("PDF повреждён или защищён. Загрузите другой файл.")
    return result


def _complete(result: dict) -> str:
    from .recognition import Unreadable

    if result["native"] + result["ocr"] != result["pages"] or not result["text"].strip():
        raise Unreadable("Не все страницы PDF читаются. Загрузите другой файл или введите позиции вручную.")
    return result["text"]


def read_pdf(data: bytes) -> str:
    """Extract a draft locally. Call from the API thread pool, never on its event loop."""
    return _complete(_inspect(data))


if __name__ == "__main__":
    print(json.dumps(_worker(), ensure_ascii=False))
