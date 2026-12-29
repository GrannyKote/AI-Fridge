"""Read-only purchase previews. Never open a URL from a code or submit a receipt."""
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from uuid import uuid4

from .receipt_names import parse_line
from .units import scale


class Unreadable(ValueError):
    pass


def _fiscal(code):
    # Only the compact fiscal payload. Do not fetch details from an OFD or the tax service.
    fields = {
        "t": r"[0-9]{8}T[0-9]{4}(?:[0-9]{2})?",
        "s": r"[0-9]{1,10}(?:[.,][0-9]{1,2})?",
        "fn": r"[0-9]{16}", "i": r"[0-9]{1,10}", "fp": r"[0-9]{1,10}", "n": "[1-4]",
    }
    params = {}
    for part in code.split("&"):
        key, _, value = part.partition("=")
        if key not in fields or key in params or not re.fullmatch(fields[key], value):
            raise Unreadable("Ожидается фискальный QR кассового чека, а не ссылка.")
        params[key] = value
    if params.keys() != fields.keys():
        raise Unreadable("В QR не хватает реквизитов чека.")
    stamp = params["t"]
    try:
        when = datetime.strptime(stamp, "%Y%m%dT%H%M%S" if len(stamp) == 15 else "%Y%m%dT%H%M")
    except ValueError as exc:
        raise Unreadable("В QR некорректная дата или время.") from exc
    identity = ":".join(params[key] for key in ("fn", "i", "fp")).encode("ascii")
    return {"date": when.date().isoformat(), "total": float(params["s"].replace(",", "."))}, identity


def _barcode(text):
    code = text.replace(" ", "")
    if len(code) not in (8, 12, 13) or not re.fullmatch("[0-9]+", code):
        raise Unreadable("Нужен штрихкод EAN-8, EAN-13 или UPC-A.")
    checksum = sum(int(n) * (3 if i % 2 else 1) for i, n in enumerate(reversed(code)))
    if checksum % 10 or not int(code):
        raise Unreadable("Не сходится контрольная цифра штрихкода.")
    # ZXing emits an EAN-13 with leading zero for UPC-A. Match manual scans too.
    return code[1:] if len(code) == 13 and code[0] == "0" else code


_EXPIRY = re.compile(
    r"\b(?:год(?:ен|на|но|ны)\s+до|употребить\s+до|срок\s+годности\s+до|"
    r"best\s+before|use\s+by|exp(?:iry)?)\b[\s.:\-]*"
    r"(\d{4}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2}[./-](?:\d{4}|\d{2}))\b", re.I,
)


def _expiry(text):
    dates = set()
    for token in _EXPIRY.findall(text):
        try:
            if re.match(r"^\d{4}-", token):
                value = date.fromisoformat(token)
            else:
                d, m, y = re.split(r"[./-]", token)
                value = date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(d))
        except ValueError as exc:
            raise Unreadable("Некорректная дата после отметки срока годности.") from exc
        dates.add(value.isoformat())
    if len(dates) != 1:
        raise Unreadable("Нужна одна явная дата «Годен до ДД.ММ.ГГГГ» или «EXP ГГГГ-ММ-ДД».")
    return dates.pop()


# Adapt the service-line filtering and separate price rows from ml/receipts/recognize.py.
# Keep package parsing identical to the household alias preview.
_SERVICE = re.compile(
    r"^(?:итог\w*|сумма|оплат\w*|к оплате|касс\w*|приход|чек|безнал\w*|наличн\w*|"
    r"карт[аой]+|скидк\w*|сдача|ндс|налог\w*|ооо|ао|ип|магазин|инн|ккт|рн|фн|фд|фпд?|офд|"
    r"фискальн\w*|смена|сайт|адрес|терминал|телефон|дата|время|покупатель|продавец|"
    r"спасибо|бонус\w*|состав|изготов\w*|хранить|годен|масса нетто|пищевая ценность)\b|"
    r"https?://|www\.|@|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{1,2}:\d{2}\b", re.I,
)
_MONEY = r"\d{1,9}(?:[.,]\d{1,2})?"
_MULTIPLY = re.compile(
    rf"\s*[xх*×]\s*({_MONEY})(?:\s*=\s*({_MONEY}))?\s*(?:₽|руб\.?)?$", re.I,
)
_PRICE = re.compile(rf"(?:\s+|\s*=\s*)({_MONEY})\s*(?:₽|руб\.?)?$", re.I)


def _price(token):
    return Decimal(token.replace(",", "."))


def _item(raw, label):
    text = re.sub(r"^\d{1,3}[.)]\s+", "", raw)
    if _SERVICE.search(text):
        return None
    price = None
    formula = None if label else _MULTIPLY.search(text)
    if formula:
        text = text[:formula.start()]
    elif not label and (money := _PRICE.search(text)):
        price = _price(money[1])
        text = text[:money.start()]
    name, amount = parse_line(text)
    if formula and not amount and (count := re.search(r"\s+\d{1,6}(?:[.,]\d{1,3})?$", text)):
        # Without a printed unit there is no safe distinction between kg, count and price.
        name, _ = parse_line(text[:count.start()])
        if formula[2]:
            price = _price(formula[2])
    if not re.search("[а-яёa-z]{2}", name):
        return None
    quantity = unit = None
    if amount:
        base, factor = scale(amount["unit"])
        unit = ({"г": "кг", "мл": "л"}[base] if factor == 1000 else base)
        quantity = amount["quantity"] / factor
        if formula:
            price = (_price(formula[2]) if formula[2] else
                     (quantity * _price(formula[1])).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))
    # Receipt headings and OCR noise without a price or measured quantity are not purchases.
    if not label and not amount and price is None:
        return None
    return dict(name=name.capitalize(), raw=raw,
                quantity=float(quantity) if quantity is not None else None,
                unit=unit, price=float(price) if price is not None else None)


def _items(text, label):
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        if (lines and re.match(r"^\d", line) and not re.match(r"^\d+[.)]\s+\D", line)
                and not _SERVICE.search(line) and len(lines[-1]) + len(line) < 512
                and re.search(r"[а-яёa-z]{2}", lines[-1], re.I)
                and not _PRICE.search(lines[-1]) and not _SERVICE.search(lines[-1])):
            lines[-1] += " " + line
        else:
            lines.append(line)
    items = [item for line in lines if (item := _item(line, label))]
    if not items:
        raise Unreadable("Не удалось прочитать позиции. Укажите название и количество вручную.")
    return items


def preview(mode, text, *, photo=None):
    lines = text.splitlines()
    if len(text) > 32000 or len(lines) > 500 or any(len(s) > 512 for s in lines):
        raise Unreadable("Допустимо до 500 строк по 512 знаков и до 32 000 знаков всего.")
    text = text.strip()
    if not text:
        raise Unreadable("Нет читаемого текста. Приблизьте маркировку или введите данные вручную.")
    result = dict(mode=mode, operation_id="receipt_" + uuid4().hex, source="photo" if photo else "file",
                  code=None, best_before=None, receipt=None, items=[])
    if mode == "qr":
        receipt, identity = _fiscal(text)
        result.update(code=text, receipt=receipt, operation_id="receipt_" + sha256(identity).hexdigest()[:32],
                      warning="Только реквизиты QR. Подлинность не проверялась. Для товаров нужно фото чека.")
    elif mode == "barcode":
        result.update(source="barcode", code=_barcode(text),
                      warning="Считан только код. Проверьте привязку к продукту и количество.")
    elif mode == "expiry":
        result.update(source="label", best_before=_expiry(text),
                      warning="Сверьте дату с упаковкой. Это не подтверждение безопасности продукта.")
    elif mode == "product":
        result.update(source="label", items=_items(text, True),
                      warning="Прочитан только текст этикетки. Внешний вид продукта не распознаётся.")
    elif mode == "appearance" and photo:
        result.update(items=[dict(name=text, raw=text, quantity=None, unit=None, price=None)],
                      warning="Предположение по виду одного продукта. Модель знает лишь часть фруктов "
                              "и овощей. Проверьте название и укажите количество вручную.")
    elif mode == "receipt":
        if photo:
            result["operation_id"] = "receipt_" + sha256(photo).hexdigest()[:32]
        result.update(items=_items(text, False),
                      warning="Проверьте все строки, количество и стоимость. Возможны пропуски и ошибки.")
    else:
        raise Unreadable("Неизвестный режим распознавания.")
    return result
