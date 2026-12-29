"""Trim explicit till annotations from an already parsed receipt product name."""
import re


_CODE = r"[а-яёa-z0-9](?:[а-яёa-z0-9/_-]{0,30}[а-яёa-z0-9])?"
_LABEL = r"(?:артикул|арт\.?|sku|plu|код\s+(?:товара|позиции)|код(?=\s*[:№=]))"
_SEP = r"(?:\s*[:№=#]\s*|\s+|(?<=\.)(?=\d))"
_BAR_LABEL = r"(?:ean(?:-?(?:8|13))?|upc(?:-?a)?|штрих[ -]?код|ш/?к)"
_IDENTIFIER = rf"(?P<label>{_LABEL}|{_BAR_LABEL}){_SEP}(?P<code>{_CODE})"
_ID = re.compile(_IDENTIFIER, re.I)
_BAR = re.compile(_BAR_LABEL, re.I)
_FIELD = re.compile(rf"(?:(?P<round>\()|\[)\s*{_IDENTIFIER}\s*(?(round)\)|\])", re.I)
_RAW_BAR = re.compile(r"[0-9]{13}|[0-9]{12}|[0-9]{8}")
_MARK = r"\[[мm][+-]?\]"
_EDGE = re.compile(r"(?:\s+[|:;–-]\s+|[|:;]\s*|\s+)")
_START = re.compile(
    rf"^(?:(?:наименование(?: товара| позиции)?|товар|позиция)\s*:\s*|{_MARK}\s*)", re.I,
)
_END = re.compile(
    rf"(?:\s*{_MARK}|\s+(?:без ндс|ндс\s*:?\s*(?:0|5|7|10|18|20|22)\s*%))$", re.I,
)
_SUFFIX = re.compile(rf"(?:\s+[|;–-]\s+|[,;|]\s*|\s+){_IDENTIFIER}$", re.I)
_UNIT = re.compile(r"(?:мл|шт|кг|гр|л|г|pcs|kg|ml)\.?(?:\s|$)", re.I)


def _valid_bar(code: str) -> bool:
    if not _RAW_BAR.fullmatch(code) or not int(code):
        return False
    return sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(reversed(code))) % 10 == 0


def _identifier(match):
    code = match["code"]
    label = match["label"].lower()
    if _BAR.fullmatch(label):
        lengths = {"ean8": 8, "ean13": 13, "upca": 12, "upc": 12}
        return (len(code) == lengths.get(label.replace("-", ""), len(code))
                and _valid_bar(code))
    # An unnumbered marker can be a word in the brand. Do not discard it.
    return bool(re.search(r"[0-9]{2}", code)) and not re.fullmatch(
        r"[0-9]+(?:шт|кг|гр?|мл|л|kg|ml)", code, re.I,
    )


def _strip_once(value):
    if match := _START.match(value):
        return value[match.end():]
    if match := _END.search(value):
        return value[:match.start()]
    if (match := _FIELD.match(value)) and _identifier(match):
        return value[match.end():].lstrip()
    if value.endswith((")", "]")):
        start = max(value.rfind("("), value.rfind("["))
        if start > 0 and (match := _FIELD.fullmatch(value[start:])):
            if _identifier(match):
                return value[:start].rstrip()
    if match := _ID.match(value):
        if _identifier(match) and (sep := _EDGE.match(value, match.end())):
            rest = value[sep.end():]
            if not _UNIT.match(rest) and not rest.startswith("%"):
                return rest
    if match := _RAW_BAR.match(value):
        if _valid_bar(match[0]) and (sep := _EDGE.match(value, match.end())):
            return value[sep.end():]
    if (match := _SUFFIX.search(value)) and _identifier(match):
        return value[:match.start()]
    return value


def clean_title(name: str) -> str:
    """Remove only known edge fields; keep spelling, packaging and unknown identifiers."""
    if len(name) > 512 or not name or "\n" in name or "\r" in name:
        return name
    value = name.strip()
    initial = value
    while value:
        trimmed = _strip_once(value).strip()
        if trimmed == value:
            break
        value = trimmed
    if value == initial or _ID.fullmatch(value) or not re.search(r"[а-яёa-z]{2}", value, re.I):
        return name
    if re.fullmatch(r"(?:\d+(?:[.,]\d+)?\s*%?\s*)?(?:кг|мл|шт|гр|kg|ml|pcs)\.?", value, re.I):
        return name
    return value
