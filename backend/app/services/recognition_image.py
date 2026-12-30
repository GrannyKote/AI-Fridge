"""Bounded offline decoding. Neither file names nor image metadata reach the OCR engine."""
import os
import subprocess
from io import BytesIO
from threading import BoundedSemaphore

from PIL import Image, ImageOps

from . import appearance, receipt_region
from .recognition import Unreadable
from .receipt_photo import prepare_receipt
from .receipt_hybrid import recognize


MAX_BYTES = 8 * 1024 * 1024
_SLOTS = BoundedSemaphore(2)


class Unavailable(RuntimeError):
    pass


class Unsupported(Exception):
    pass


def _decode(data, *, rgb=False):
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as source:
            if source.width * source.height > 16_000_000 or getattr(source, "is_animated", False):
                raise Unsupported("Нужен один кадр до 16 мегапикселей.")
            source.thumbnail((2600, 2600))
            image = ImageOps.exif_transpose(source).convert("RGB" if rgb else "L")
            image.info.clear()
            return image
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError) as exc:
        raise Unsupported("Нужна читаемая фотография JPEG, PNG или WebP.") from exc


def _codes(image, mode):
    try:
        import zxingcpp as zx
    except (ImportError, OSError) as exc:
        raise Unavailable("Сканер кодов не установлен. Введите код вручную.") from exc
    fmt = zx.BarcodeFormat
    formats = [fmt.QRCode] if mode == "qr" else [fmt.EAN8, fmt.EAN13, fmt.UPCA]
    try:
        codes = {r.text for r in zx.read_barcodes(image, formats=formats) if r.valid}
    except (RuntimeError, ValueError) as exc:
        raise Unreadable("Ошибка чтения кода. Введите его вручную.") from exc
    if len(codes) != 1:
        raise Unreadable("В кадре должен быть один чёткий код выбранного типа.")
    return codes.pop()


def _ocr(image):
    stream = BytesIO()
    ImageOps.autocontrast(image).save(stream, format="PNG")
    env = {k: os.environ[k] for k in ("PATH", "LD_LIBRARY_PATH", "TESSDATA_PREFIX") if k in os.environ}
    env["OMP_THREAD_LIMIT"] = "1"
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "rus+eng", "--psm", "6"],
            input=stream.getvalue(), capture_output=True, timeout=15, env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise Unavailable("Распознавание заняло слишком много времени. Сфотографируйте крупнее.") from exc
    except OSError as exc:
        raise Unavailable("OCR недоступен. Установите Tesseract или введите текст вручную.") from exc
    if result.returncode or b"Failed loading language" in result.stderr:
        raise Unavailable("Ошибка OCR. Проверьте Tesseract и языки rus, eng или введите текст вручную.")
    return result.stdout.decode("utf-8", errors="replace")


def read_image(mode, data, region=None, *, boxes=False):
    if not _SLOTS.acquire(blocking=False):
        raise Unavailable("Распознавание занято. Повторите через несколько секунд.")
    try:
        if mode == "appearance":
            model = appearance.session()
            if model is None:
                raise Unavailable("Локальная модель не установлена. Используйте фото этикетки или ручной ввод.")
            image = _decode(data, rgb=True)
            try:
                candidate = appearance.classify(image, model)
            except Exception as exc:  # Native ONNX errors are not necessarily RuntimeError.
                raise Unavailable("Локальная модель недоступна. Используйте ручной ввод.") from exc
            if not candidate:
                raise Unreadable("Нет уверенного совпадения. Снимите один фрукт или овощ крупнее.")
            return candidate
        image = _decode(data)
        if mode == "bounds":
            box = receipt_region.propose(image)
            if not box:
                raise Unreadable("Не удалось выделить товары. Распознайте весь снимок.")
            return box
        if mode == "receipt":
            if region is not None:
                try:
                    image = receipt_region.crop(image, region)
                except ValueError:
                    raise Unreadable("Проверьте размер выделенной области.") from None
            image = prepare_receipt(image)
            text = recognize(image, _ocr(image))
            if boxes:
                from .receipt_geometry import analyze
                return analyze(image, text)
            return text
        return _codes(image, mode) if mode in ("qr", "barcode") else _ocr(image)
    finally:
        _SLOTS.release()
