"""Arithmetic evidence for a printed line discount, not a receipt-level adjustment."""
from decimal import Decimal, ROUND_HALF_UP
import re

_RUB = r"(?:₽|руб\.?|р\.?)?"
_VALUE = r"\d{1,9}(?:[.,]\d{1,2})?"
_SIZE = r"\d{1,6}(?:[.,]\d{1,6})?"
_UNIT = r"(?:шт(?:ук[аи]?)?|кг|г|гр|л|мл|pcs|kg|g|ml|l)\.?"
_DISCOUNT = re.compile(rf"(?:ваша\s+)?скидка\s*[:=]?\s*[-−]?\s*({_VALUE})\s*(%|{_RUB})", re.I)
_INLINE = re.compile(rf"\s*[-−]\s*({_VALUE})\s*{_RUB}\s*(=\s*{_VALUE}\s*{_RUB})$", re.I)
_FORWARD = re.compile(rf"\s({_SIZE})\s*({_UNIT})\s*[xх*×]\s*({_VALUE})\s*{_RUB}$", re.I)
_REVERSE = re.compile(rf"\s({_VALUE})\s*{_RUB}\s*[xх*×]\s*({_SIZE})\s*({_UNIT})$", re.I)
_TOTAL = re.compile(rf"(?:\s*=\s*|\s+)({_VALUE})\s*{_RUB}$", re.I)
_CENT = Decimal("0.01")


def _decimal(value):
    return Decimal(value.replace(",", "."))


def discount_line(text):
    return _DISCOUNT.fullmatch(text.strip())


def line_discount(raw, next_line):
    """Return input for the normal parser and independently verified billing evidence."""
    suffix = _INLINE.search(raw)
    if suffix:
        clean = raw[:suffix.start()].rstrip() + " " + suffix[2]
        value, percent = _decimal(suffix[1]), False
    elif next_line:
        clean = raw
        value, percent = _decimal(next_line[1]), next_line[2] == "%"
    else:
        return raw, {}
    text = " ".join(clean.split())
    total = _TOTAL.search(text)
    if not total:
        return raw, {}
    expr = text[:total.start()].rstrip()
    if formula := _FORWARD.search(expr):
        count, unit, rate = _decimal(formula[1]), formula[2], _decimal(formula[3])
    elif formula := _REVERSE.search(expr):
        count, unit, rate = _decimal(formula[2]), formula[3], _decimal(formula[1])
    else:
        return raw, {}
    if unit.lower().startswith(("шт", "pcs")) and count != count.to_integral_value():
        return clean, {}
    before = (count * rate).quantize(_CENT, rounding=ROUND_HALF_UP)
    delta = (before * value / 100).quantize(_CENT, rounding=ROUND_HALF_UP) if percent else value
    if value <= 0 or (percent and value > 100) or before - delta != _decimal(total[1]):
        return clean, {}
    field = "discount_percent" if percent else "discount"
    return clean, {field: float(value), "unit_price": float(rate)}
