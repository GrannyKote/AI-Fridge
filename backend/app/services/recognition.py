"""Read-only purchase previews. Never open a URL from a code or submit a receipt."""
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from uuid import uuid4

from .receipt_names import alias_key, parse_line
from .receipt_formulas import discount_line, line_discount
from .receipt_tables import rebuild_tables
from .receipt_title import clean_title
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
    r"спасибо|бонус\w*|состав|изготов\w*|хранить|годен|масса нетто|пищевая ценность|"
    r"в т\.?\s*ч\.?\s*ндс|полный расч[её]т|цена|количество|наименование)\b|"
    r"https?://|www\.|@|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{1,2}:\d{2}\b", re.I,
)
_RECEIPT_SERVICE = re.compile(
    _SERVICE.pattern + r"|^(?:в том числе ндс|без ндс|подытог|промежуточный итог|всего к оплате|предоплата|"
    r"оплачено|электронными|банковской картой|ваша скидка|суммарная скидка|"
    r"всего позиций|возврат прихода|система налогообложения|плат[её]ж|"
    r"код авторизации|авторизация|доставка|услуга|принято|начислено баллов|"
    r"сумм[аы] по чеку|электронн\w* чек|в т\.? ч\.? [нh]д[сc]|[нh]д[сc]|vat)\b"
    r"|^[^\w]*\b(?:итого|сдача|[нh]д[сc]|оплата|кассир|чек|скидка|инн|фн|фд|ккт)\b"
    # OCR may leave a separator, section code or isolated glyph before a fiscal field.
    r"|^[^а-яёa-z]*(?:(?:[а-яёa-z]|сбп|терм|секция|сумма|в т\.? ч\.?)\b[^а-яёa-z]+)?"
    r"(?:[нh]д[сc](?=\b|\d)|(?:без [нh]д[сc]|и[тt][оo]г[оo]?|сумма (?:оплаты|ндс)|"
    r"расч[её]та|скидка|"
    r"безналичными|наличными|оплата картой|к оплате|сдача|кассир|фискальный признак)\b)"
    r"|^(?:ставка [нh]д[сc]|зач[её]т предоплаты|оператор фискальных данных|"
    r"банковская карта|(?:вес|масса) (?:нетто|брутто)|баланс баллов|"
    r"(?:начислено|списано|остаток|баланс) (?:баллов|бонусов)|баллы к списанию)\b"
    r"|^(?:(?:ваша )?экономия|всего(?: товаров| позиций)?|позиций|позиции|позиция №|"
    r"товаров|округление|внесено|накоплено|к[еэ]шб[еэ]к|оплатили картой)"
    r"\s*[:=]?\s*[+−-]?\s*\d[\d .,]*(?:₽|р\.?|руб\.?|шт\.?|%)?$"
    r"|^(?:код товара|артикул|арт\.?|шк|штрихкод|sku|plu)\s*[:№#-]?\s*[a-zа-я-]*\d[\w-]*$", re.I,
)
_MONEY = r"\d{1,9}(?:[.,]\d{1,2})?"
_RUB = r"(?:₽|руб(?:лей|ля|ль)?\.?|р\.?)"
_RECEIPT_HEADING = re.compile(r"итого\b(?: к оплате\b)?\s*[:=]?", re.I)
_RECEIPT_SUM = re.compile(
    rf"=?\s*({_MONEY}|\d{{1,3}}(?: \d{{3}}){{1,2}}[.,]\d{{2}})\s*{_RUB}?", re.I,
)
_TOTAL = rf"(?:\s*=\s*|\s+)({_MONEY})\s*{_RUB}?"
_MULTIPLY = re.compile(
    rf"\s*[xх*×]\s*({_MONEY})\s*{_RUB}?(?:{_TOTAL})?$", re.I,
)
_PRICE = re.compile(rf"(?:\s+|\s*=\s*)({_MONEY})\s*{_RUB}?$", re.I)
# An unmarked integer before × may be the pack count (2 × 500 мл).
# Only a decimal price or an explicit currency switches to price-first parsing.
_PRICE_FIRST = re.compile(
    rf"\s+(\d{{1,9}}[.,]\d{{1,2}}|\d{{1,9}}(?=\s*{_RUB}))\s*{_RUB}?\s*[xх*×]\s*"
    rf"(\d{{1,6}}(?:[.,]\d{{1,6}})?\s*[а-яёa-z]+\.?)(?:{_TOTAL})?$", re.I,
)
_AMBIGUOUS_PIECES = re.compile(
    rf"\s+\d{{1,9}}\s*[xх*×]\s*\d{{1,6}}\s*(?:шт|штук[аи]?|pcs)\.?{_TOTAL}$",
    re.I,
)
_COLUMNS = re.compile(rf"\s+(\d{{1,9}}[.,]\d{{2}})\s+({_MONEY})\s*{_RUB}?$", re.I)
_TABLE = re.compile(
    rf"(?:^|\s)(\d{{1,5}}(?:[.,]\d{{1,3}})?)\s+(\d{{1,9}}[.,]\d{{2}})\s+"
    rf"(\d{{1,9}}[.,]\d{{2}})\s*{_RUB}?$", re.I,
)
_SEPARATE_TOTAL = re.compile(rf"=\s*{_MONEY}\s*{_RUB}?", re.I)
_TAX_TAIL = re.compile(
    rf"(?<=\d)\s+(?:(?:в т\.? ч\.? )?(?:[нh]д[сc]|vat)\s*\d{{1,2}}\s*%"
    rf"(?:\s*[:=]?\s*\d{{1,9}}[.,]\d{{2}}\s*{_RUB}?)?|без ндс)$"
    # Damaged tax rate after a complete amount (e.g. a percent sign read as 9).
    r"|(?<=\d[.,]\d\d)\s+[нh]д[сc]\s+\d{1,6}$", re.I,
)
_TILL_TAIL = re.compile(r"(?<=\d[.,]\d\d)\s+(?:[абвabc]|\*{1,3})$", re.I)
_DETACHED = re.compile(rf"=\s*\d{{1,9}}[.,]\d{{2}}\s*{_RUB}?", re.I)
_CONTINUATION = re.compile(
    r"^(?:[а-яё]{2,}(?:ое|ее|ые|ие|ый|ий|ая|яя|ого|его|ой|ых|их)|с |без |из )\b"
)


def _wrapped_description(previous, line):
    """A lowercase qualifier followed by both a measure and a printed price."""
    if (not _CONTINUATION.match(line) or not re.fullmatch(
            r"(?:\d{1,3}[.)] )?[А-ЯЁ][а-яёА-ЯЁ-]{1,35}(?: [а-яёА-ЯЁ-]{2,35}){0,3}", previous)):
        return False
    money = _PRICE.search(line)
    if not money or not re.fullmatch(r"\d+[.,]\d{2}", money[1]):
        return False
    qualifier, measure = parse_line(line[:money.start()])
    return bool(qualifier and measure and not re.search(r"\d", qualifier))


_GROUPED = re.compile(
    rf"(?P<gap>\s*=\s*|\s+)(?P<amount>[1-9]\d{{0,2}}(?:[ \u00a0\u202f]\d{{3}}){{1,2}}[.,]\d{{2}})"
    rf"(?P<end>\s*{_RUB}?\s*)$", re.I,
)


def _group_price(raw, *, total=None):
    """Do not mistake a bare count followed by a price for a thousands group."""
    match = _GROUPED.search(raw)
    if not match:
        return raw
    digits = "".join(match["amount"].split())
    if ("=" in match["gap"] or re.search("[\u00a0\u202f]", match["amount"])
            or total is not None and _price(digits) == Decimal(str(total))):
        return raw[:match.start("amount")] + digits + match["end"]
    return raw


def _untag(text):
    # A fiscal code or VAT breakdown printed AFTER the amount isn't a second price.
    return _TILL_TAIL.sub("", _TAX_TAIL.sub("", text))

# A detached @ may be a damaged digit, not an email. Never infer its value.
_DAMAGED_MEASURE = re.compile(
    rf"([а-яёa-z][а-яёa-z -]{{1,80}}) @[.,]\d{{1,3}} ?(?:кг|г|л|мл) (\d{{1,9}}[.,]\d{{2}})\s*{_RUB}?", re.I,
)
_SHORT_NAMES = {
    "кеф": "кефир", "смет": "сметана", "твор": "творог", "картоф": "картофель",
    "огур": "огурцы", "греч": "гречка",
}


def _receipt_name(name):
    # Expand only leading, separate abbreviations. Keep brand, variety and fat.
    first, space, rest = name.partition(" ")
    if first == "мол" and re.match(r"(?:паст|ультрапаст|\d+(?:,\d+)?%)($| )", rest):
        first = "молоко"
    elif first in _SHORT_NAMES and (not rest or re.match(r"\d+(?:,\d+)?%($| )", rest)):
        first = _SHORT_NAMES[first]
    return first + space + rest


def _price(token):
    return Decimal(token.replace(",", "."))


def _receipt_total(lines):
    # Only an explicit grand total, never a subtotal, discount, tax or tendered amount.
    # A line break between the heading and its value is common in OCR.
    totals = set()
    for index, raw in enumerate(lines):
        line = " ".join(raw.split())
        heading = _RECEIPT_HEADING.match(line)
        if not heading:
            continue
        value = line[heading.end():].strip()
        if not value and index + 1 < len(lines):
            value = " ".join(lines[index + 1].split())
        if match := _RECEIPT_SUM.fullmatch(value):
            totals.add(_price(match[1].replace(" ", "")))
        elif re.match(r"[=+\d-]", value):
            # Do not choose between a readable total and another malformed one.
            return None
    return float(totals.pop()) if len(totals) == 1 else None


def _line_total(quantity, rate):
    return (quantity * _price(rate)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def _table_tail(line):
    # No operator or unit in these three columns. Require independent price evidence.
    found = _TABLE.search(line)
    if found and _price(found[1]) > 0 and _price(found[3]) > 0:
        if _line_total(_price(found[1]), found[2]) == _price(found[3]):
            return found
    return None


def _measure(amount):
    base, factor = scale(amount["unit"])
    unit = {"г": "кг", "мл": "л"}[base] if factor == 1000 else base
    return unit, amount["quantity"] / factor


def _has_open_formula(text):
    reverse = _PRICE_FIRST.search(text)
    if reverse:
        return not reverse[3]
    formula = _MULTIPLY.search(text)
    return bool(formula and not formula[2])


def _item(raw, label, *, total_hint=None):
    if not label:
        raw = _group_price(raw, total=total_hint)
    text = re.sub(r"^\d{1,3}[.)]\s+", "", " ".join(raw.split()))
    if not label:
        text = _untag(text)
    if not label and "\n" not in raw and (damaged := _DAMAGED_MEASURE.fullmatch(text)):
        # Retain the original for review and still run the normal service-line filter.
        text = damaged[1] + " " + damaged[2]
    if (_SERVICE if label else _RECEIPT_SERVICE).search(text):
        return None
    price = None
    ambiguous = None if label else _AMBIGUOUS_PIECES.search(text)
    reverse = None if label else _PRICE_FIRST.search(text)
    formula = None if label or reverse else _MULTIPLY.search(text)
    table = None if label or reverse or formula else _table_tail(text)
    if ambiguous:
        # 90 x 2 шт = 180: no way to distinguish a pack from a price.
        text = text[:ambiguous.start()]
        price = _price(ambiguous[1])
    elif reverse:
        text = text[:reverse.start()] + " " + reverse[2]
        if reverse[3]:
            price = _price(reverse[3])
    elif formula:
        text = text[:formula.start()]
    elif table:
        price = _price(table[3])
        text = text[:table.start()]
    elif not label and (money := _PRICE.search(text)):
        price = _price(money[1])
        columns = _COLUMNS.search(text)
        text = text[:money.start()]
        if columns:
            # No multiplication sign: require explicit units and a matching total.
            candidate = text[:columns.start()]
            _, measured = parse_line(candidate)
            if measured and _line_total(measured["size"] * measured["count"], columns[1]) == price:
                text = candidate
    name, amount = parse_line(text)
    if table and amount:
        # A single printed pack is usable. A bare number never establishes a unit.
        # A number of packs may be multiplied only with an explicit mass or volume.
        if (not table[1].isdigit() or amount["count"] != 1
                or amount["base_unit"] not in ("г", "мл")):
            name, amount = alias_key(text), None
        else:
            amount["quantity"] *= int(table[1])
    if ambiguous:
        amount = None
    if formula and not amount and (count := re.search(r"\s+\d{1,6}(?:[.,]\d{1,3})?$", text)):
        # Without a printed unit there is no safe distinction between kg, count and price.
        name, _ = parse_line(text[:count.start()])
        if formula[2]:
            price = _price(formula[2])
    if not re.search("[а-яёa-z]{2}", name) or (
            not label and re.fullmatch(r"(?:шт|pcs|кг|kg|мл|ml|гр|руб|кол|шт x|шт х)", name)):
        return None
    quantity = unit = None
    if amount:
        unit, quantity = _measure(amount)
        if formula or reverse:
            # Printed totals take precedence over recomputing a discounted line.
            total = reverse[3] if reverse else formula[2]
            if total:
                price = _price(total)
            elif unit not in ("г", "мл"):
                # Without a printed total a price may be per kg/l, not per g/ml.
                price = _line_total(quantity, (reverse or formula)[1])
        if not label and unit == "шт":
            # One line or two: the price still applies to packs, not contents.
            header = re.sub(r"\s*[xх×*]$", "", name).strip()
            product, pack = parse_line(header)
            if pack and pack["base_unit"] in ("г", "мл") and product:
                if quantity != quantity.to_integral_value() or amount["count"] != 1:
                    unit = quantity = None
                elif pack["count"] == 1:
                    name = product
                    unit, size = _measure(pack)
                    quantity *= size
                # Nested pack: retain the explicit billed pieces and pack description.
    if not label:
        name = _receipt_name(clean_title(name))
    # Receipt headings and OCR noise without a price or measured quantity are not purchases.
    if not label and quantity is None and price is None:
        return None
    return dict(name=name.capitalize(), raw=raw,
                quantity=float(quantity) if quantity is not None else None,
                unit=unit, price=float(price) if price is not None else None)


def _items(text, label, originals=None, total_hint=None):
    lines = []
    display = {}
    service = _SERVICE if label else _RECEIPT_SERVICE
    physical = text.splitlines()
    for offset, raw in enumerate(physical):
        line = " ".join(raw.split())
        if not line:
            continue
        previous = " ".join(lines[-1].split()) if lines else ""
        if not label:
            previous, line = _untag(previous), _untag(line)
        if (not label and lines and _SEPARATE_TOTAL.fullmatch(line)
                and len(lines[-1]) + len(raw) < 512 and not service.search(previous)
                and (_has_open_formula(previous) or
                     (_DETACHED.fullmatch(line) and not _PRICE.search(previous)
                      and re.search(r"[а-яёa-z]{3}", previous, re.I) and "=" not in previous))):
            lines[-1] += "\n" + raw
        elif (not label and lines and "\n" not in lines[-1] and previous
              and len(lines[-1]) + len(raw) < 512 and not service.search(previous)
              and not service.search(line) and not _PRICE.search(previous)
              and re.search(r"[а-яёa-z]{2}", previous, re.I)
              and not re.match(r"^\d+[.)]\s+\D", line)
              and offset and physical[offset - 1].strip()
              and (((tail := _table_tail(line)) and tail.start() > 0)
                   or _wrapped_description(previous, line))
              and not parse_line(previous)[1]):
            # Wrapped qualifier or description with an arithmetically verified table.
            lines[-1] += "\n" + raw
        elif (lines and re.match(r"^\d", line) and not re.match(r"^\d+[.)]\s+\D", line)
                and not service.search(line) and len(lines[-1]) + len(raw) < 512
                and re.search(r"[а-яёa-z]{2}", previous, re.I)
                and not _PRICE.search(previous) and not service.search(previous)):
            lines[-1] += (" " + line) if label else ("\n" + raw)
        else:
            if originals and offset in originals:
                display[len(lines)] = originals[offset]
            lines.append(line if label else raw)
    items = []
    for index, raw in enumerate(lines):
        if label:
            item = _item(raw, True)
        else:
            extra = discount_line(lines[index + 1]) if index + 1 < len(lines) else None
            clean, evidence = line_discount(raw, extra)
            item = _item(clean, False)
            if item:
                normalized, original = display.get(index, (None, None))
                item["raw"] = original if normalized == raw else raw
                if evidence and item["quantity"] is not None and item["price"] is not None:
                    item.update(evidence)
                    if extra and clean == raw and len(item["raw"]) + len(extra[0]) < 512:
                        item["raw"] += "\n" + extra[0]
        if item:
            items.append(item)
    if not items:
        raise Unreadable("Не удалось прочитать позиции. Укажите название и количество вручную.")
    if not label and len(items) == 1 and total_hint is not None:
        raw = items[0]["raw"]
        if _group_price(raw, total=total_hint) != raw and _group_price(raw) == raw:
            revised = _item(raw, False, total_hint=total_hint)
            if revised and revised["price"] == total_hint:
                revised["raw"] = raw
                items[0] = revised
    return items


def preview(mode, text, *, photo=None):
    lines = text.splitlines()
    if len(text) > 32000 or len(lines) > 500 or any(len(s) > 512 for s in lines):
        raise Unreadable("Допустимо до 500 строк по 512 знаков и до 32 000 знаков всего.")
    if not text.strip():
        raise Unreadable("Нет читаемого текста. Приблизьте маркировку или введите данные вручную.")
    if mode != "receipt":
        text = text.strip()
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
        originals = {}
        rebuilt = rebuild_tables(text, originals=originals)
        total = _receipt_total(lines)
        result.update(items=_items(rebuilt, False, originals, total), receipt_total=total,
                      warning="Проверьте все строки, количество и стоимость. Возможны пропуски и ошибки.")
    else:
        raise Unreadable("Неизвестный режим распознавания.")
    return result
