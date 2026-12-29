"""Reconstruct bounded, adjacent receipt rows before the normal item parser."""
from decimal import Decimal, ROUND_HALF_UP
import re


_NUMBER = re.compile(r"^\d{1,3}[.)]\s+(?=\S)")
_MONEY = r"\d{1,9}[.,]\d{2}"
_QUANTITY = r"\d{1,5}(?:[.,]\d{1,3})?"
_UNIT = r"(?:шт|кг|мл|гр?|л)\.?"
_RUBLE = r"(?:₽|р\.?|руб\.?)"
_COUNT_LABEL = r"(?:кол(?:ичество|[-.]?\s*во)?\.?)"
_SIGN = r"[xх*×]"
_BILL = re.compile(
    rf"цена\s*{_SIGN}\s*{_COUNT_LABEL}\s*:?\s*"
    rf"(?P<formula>(?P<rate>{_MONEY})\s*{_RUBLE}?\s*{_SIGN}\s*"
    rf"(?P<count>{_QUANTITY})\s*(?P<unit>{_UNIT})?\s*=\s*(?P<sum>{_MONEY})\s*{_RUBLE}?)",
    re.I,
)
_COLUMNS = re.compile(
    rf"(?P<count>{_QUANTITY})\s*(?P<unit>{_UNIT})?\s+(?P<rate>{_MONEY})\s+"
    rf"(?P<sum>{_MONEY})\s*{_RUBLE}?", re.I,
)
_HEAD = re.compile(
    rf"(?:№\s*)?(?:наименование|товар)\s+"
    rf"(?P<order>цена\s+{_COUNT_LABEL}|{_COUNT_LABEL}\s+цена)\s+(?:сумма|стоимость)", re.I,
)
_REVERSE = re.compile(
    rf"(?P<rate>{_MONEY})\s+(?P<count>{_QUANTITY})\s*(?P<unit>{_UNIT})?\s+"
    rf"(?P<sum>{_MONEY})\s*{_RUBLE}?", re.I,
)
_METADATA = re.compile(
    r"^(?:(?:способ|предмет|признак способа|признак предмета)\s+расч[её]та|"
    r"признак агента|(?:тел(?:ефон)?\.?|инн|наименование|адрес)\s+поставщика|"
    r"код формы фд|версия (?:ффд|формата)|(?:форма|вид|сумма|ср[её]дства)\s+оплаты|"
    r"регистрационный номер|номер (?:фн|фд|ккт|смены|чека)|фискальный признак|"
    r"электронн\w* (?:адрес|почта)|место расч[её]тов?)\b", re.I,
)
_NOT_GOODS = re.compile(
    r"^(?:признак )?предмета? расч[её]та\s*[:=]?\s*"
    r"(?:услуга|работа|плат[её]ж|аванс|предоплата|вознаграждение)\b", re.I,
)
_POSTAL = re.compile(
    r"^\d{6}\b.*\b(?:ул(?:ица)?|проспект|пер(?:еулок)?|город|г|наб(?:ережная)?|шоссе)\b", re.I,
)
_BUILDING = re.compile(
    r"^(?:[а-яё-]{2,32},\s*)?(?:д(?:ом)?|стр(?:оение)?|корп(?:ус)?)\.?\s*\d+[а-я]?"
    r"(?:[,\s]+(?:стр(?:оение)?|корп(?:ус)?|к|с)\.?\s*\d+[а-я]?)?$", re.I,
)
_PAYMENT = re.compile(rf"^(?!итог)\w+\s+оплат\w*\s*\([^()]+\)\s*{_MONEY}\s*{_RUBLE}?$", re.I)
_STOP = re.compile(
    r"^(?:итог\w*|сумма|оплат\w*|к оплате|наличн\w*|безнал\w*|карта|касс\w*|чек|"
    r"скидк\w*|сдача|бонус\w*|доставка|услуга|предоплата|ндс|налог\w*|без ндс|"
    r"инн|фн|фд|фпд?|ккт|рн|офд|приход|возврат|банк\w*|терминал|магазин|адрес|"
    r"телефон|тел|сайт|смена|дата|время|агент|продавец|покупатель|поставщик|ооо|ип|ао|"
    r"цена|количество|наименование|полный расч[её]т|фискальн\w*|подытог|всего)\b|"
    r"https?://|www\.|@|\d{7}|\d{1,2}:\d{2}|\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|"
    r"[=₽]|\s\d+[.,]\d{2}\s*(?:руб\.?|р\.?)?$", re.I,
)


def _verified(match):
    def number(key):
        return Decimal(match[key].replace(",", "."))

    count, rate, total = number("count"), number("rate"), number("sum")
    product = count * rate
    if match.re is _BILL and rate == total == 0:
        return count > 0 and bool(match["unit"])
    return total > 0 and product.quantize(Decimal(".01"), rounding=ROUND_HALF_UP) == total


def _title(lines):
    """Look back only to an adjacent numbered start, never across another row."""
    index = len(lines)
    for start in range(index - 1, max(-1, index - 4), -1):
        value = lines[start].strip()
        label = _NUMBER.sub("", value)
        if not label or _STOP.search(label) or _METADATA.match(label):
            return None
        if label != value:
            if not re.search(r"[а-яёa-z]{2}", label, re.I):
                return None
            return start, " ".join(part.strip() for part in lines[start:index])
    return None


def _service_subject(lines, end):
    # VAT and payment method can intervene, but never step into another purchase.
    for line in lines[end:end + 4]:
        value = line.strip()
        if _NOT_GOODS.match(value):
            return True
        if not re.match(r"^(?:ндс|без ндс|ставка ндс|способ расч[её]та)\b", value, re.I):
            break
    return False


def rebuild_tables(text: str, *, originals=None) -> str:
    """Preserve ordinary photos and totals. No deduplication by name or amount."""
    if len(text) > 32_000:
        return text
    lines = text.splitlines()
    if len(lines) > 500 or any(len(line) > 512 for line in lines):
        return text
    out = []
    table = None
    i = 0
    while i < len(lines):
        raw = lines[i]
        value = raw.strip()
        if header := _HEAD.fullmatch(value):
            table = _REVERSE if header["order"].lower().startswith("цена") else _COLUMNS
        elif not value or (_STOP.match(value) and not value.lower().startswith("цена")):
            table = None
        if (_METADATA.match(value) or _PAYMENT.fullmatch(value)
                or _POSTAL.match(value) or (i and _POSTAL.match(lines[i - 1].strip())
                                            and _BUILDING.match(value))):
            # Keep a boundary for look-back until the final serialization.
            out.append("")
            i += 1
            continue

        found = None
        if re.match(r"^цена\b", value, re.I) or table and value[:1].isdigit():
            title = _title(out)
            if title:
                for end in range(i + 1, min(i + 4, len(lines)) + 1):
                    if end > i + 1 and not lines[end - 1].strip():
                        break
                    cells = " ".join(part.strip() for part in lines[i:end])
                    match = _BILL.fullmatch(cells)
                    if not match and table:
                        match = table.fullmatch(cells)
                    if not match or not _verified(match):
                        continue
                    if match.re is _BILL:
                        formula = match["formula"]
                    elif match.re is _COLUMNS:
                        formula = cells
                    else:
                        # Header explicitly asserts the rate-first order.
                        formula = cells[match.start("count"):match.start("sum")].strip()
                        formula += " " + match["rate"] + " " + cells[match.start("sum"):]
                    start, name = title
                    if len(name) + len(formula) + 1 < 512:
                        found = start, name, formula, end
                    break
        if found:
            start, name, formula, end = found
            # Key by the start offset in the rebuilt *line list*, not by name:
            # two identical items may have different original wrapping.
            original = "\n".join(out[start:] + lines[i:end])
            del out[start:]
            if not _service_subject(lines, end):
                if originals is not None and len(original) <= 512:
                    originals[start] = (name + "\n" + formula, original)
                out.extend((name, formula))
            i = end
        else:
            out.append(raw)
            i += 1
    return text if out == lines else "\n".join(out)
