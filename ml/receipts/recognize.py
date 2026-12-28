"""Локальное распознавание чека или голосового списка, без обращения к кладовой."""

import hashlib
import os
import re
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from threading import Lock

import prepare

_HERE = Path(__file__).resolve().parent
_CACHE = _HERE / ".cache"
_CATALOG_BYTES = (_HERE / "catalog.txt").read_bytes()
MATCHER_VERSION = "letters-v1:" + hashlib.sha256(_CATALOG_BYTES).hexdigest()[:16]
_ALIASES = [(forms[0], alias.split()) for forms in
            (line.split("|") for line in _CATALOG_BYTES.decode().splitlines() if line)
            for alias in forms]
_OCR_MODEL = "craft+cyrillic_g2[ru,en]"
_WHISPER_MODEL = "small"
_PDF_LOCK = Lock()  # PDFium не допускает параллельных вызовов даже для разных документов.

_DIGIT = r"\d+(?:[.,]\d+)?"
_UNITS = {
    "кг": r"кг|кило(?:грамм(?:ов|а|ы)?)?",
    "г": r"г|гр|грамм(?:ов|а|ы)?",
    "л": r"л|литр(?:ов|а|ы)?",
    "мл": r"мл|миллилитр(?:ов|а|ы)?",
    "шт": r"шт|штук(?:а|и|у)?",
    "уп": r"уп|упак(?:ов(?:ка|ки|ок|ку))?|пач(?:ка|ки|ек|ку)",
    "бут": r"бут|бутыл(?:ка|ки|ок|ку)",
}
_UNIT = r"(?:" + "|".join(_UNITS.values()) + r")(?![а-яa-z])"
_QUANTITY = re.compile(rf"(?<![\d.,])({_DIGIT})\s*({_UNIT})\.?", re.I)
_RUB = r"(?:₽|руб(?:лей|ля|ль)?\.?|р\.?)(?![а-яa-z])"
_MATH = re.compile(
    rf"(?<!\d)({_DIGIT})\s*({_UNIT})?\.?\s*[xх*×]\s*"
    rf"({_DIGIT})(?:\s*({_UNIT})\.?)?(?:(?:\s*=\s*|\s+)({_DIGIT}))?(?:\s*{_RUB})?", re.I)
_SERVICE = re.compile(
    r"^(?:\W|\d+[.)]\s)*(?:итог\w*|сумма|к оплате|оплат\w*|касс\w*|чек|приход|"
    r"безнал\w*|наличн\w*|карт[аой]+|скидк\w*|сдача|ндс|в т\.?\s*ч\.?|налог\w*|"
    r"ооо|ао|зао|ип|магазин|пят[её]рочка|перекр[её]сток|магнит|лента|ашан|"
    r"инн|ккт|рн|фн|фд|фпд?|офд|фискальн\w*|смена|сайт|адрес|место расч[её]та|"
    r"терминал|телефон|тел|тлф|дата|время|покупатель|продавец|спасибо|бонус\w*|полный расч[её]т|"
    r"способ расч[её]та|предмет расч[её]та|мера количества|наименование|количество|"
    r"признак агента|поставщик\w*|предварительная оплата|последующая оплата|"
    r"сно|версия ффд|код формы фд|авт|цена|суммарн\w*|улица|проспект)\b|"
    r"^(?:г|ул)\.?\s+[а-я]|^\d{6}\s*,|"
    r"(?:https?://|www\.|[\w.]+@[\w.]+|\bул\.\s*[а-я]|\b(?:д|стр)\.?\s+\d|"
    r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{1,2}:\d{2}\b)",
    re.I,
)
_PRICE_LABEL = re.compile(r"^\s*цена\s*[*×xх]\s*кол(?:-?во)?\.?\s*", re.I)
_LOOKALIKES = str.maketrans("abcehklmoptxy", "авсенклмортху")
_NUMBER_WORDS = {
    "ноль": 0, "нуль": 0, "один": 1, "одна": 1, "одну": 1, "одно": 1,
    "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
    "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11,
    "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15,
    "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
    "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90,
    "сто": 100, "двести": 200, "триста": 300, "четыреста": 400, "пятьсот": 500,
    "шестьсот": 600, "семьсот": 700, "восемьсот": 800, "девятьсот": 900,
}
_WORD = "(?:" + "|".join(_NUMBER_WORDS) + ")"
_WORD_NUMBER = re.compile(rf"\b{_WORD}(?:\s+{_WORD})*\b")
_VOICE_BREAK = re.compile(r"(?<!\d)[.,]|[.,](?!\d)|[;!?\n]+|\b(?:и|затем|потом)\b", re.I)


def _match(name: str):
    """Вернуть базовое имя и сходство букв; ниже порога оставить имя пустым.

    Среди совпадений выше порога берётся самое левое окно: тип товара
    в чеке стоит в начале, а вкус («банан») не должен перебивать «творожок».

    Examples:
        >>> _match("МОЛОКО пастеризованное")
        ('молоко', 1.0)
        >>> _match("Творожок детский Агуша Клубника-Банан")[0]
        'творог'
    """
    words = re.findall(r"[а-яa-z]+", name.lower().replace("ё", "е").translate(_LOOKALIKES))
    ranked = []
    best_score = 0.
    for canonical, alias in _ALIASES:
        expected = " ".join(alias)
        for i in range(len(words) - len(alias) + 1):
            candidate = " ".join(words[i:i + len(alias)])
            if candidate == expected:
                score = 1.
            elif min(len(expected), len(candidate)) < 4:
                continue  # «суп» и «сок» не взаимозаменяемы.
            else:
                score = SequenceMatcher(None, expected, candidate).ratio()
            best_score = max(best_score, score)
            if score >= 0.82:
                ranked.append((-i, score, len(expected), canonical))
    chosen = max(ranked)[3] if ranked else None
    return chosen, best_score if words else None


def _spoken(text: str) -> str:
    """Заменить числительные и распространённые дроби в расшифровке.

    Examples:
        >>> _spoken("две целых пять сотых литра")
        '2.05 литра'
    """
    text = text.lower().replace("ё", "е")
    text = re.sub(r"\b(?:полтора|полторы)\b", "1.5", text)
    text = re.sub(r"\b(?:пол[\s-]*(?=кило|литр)|половин[уаы]\b)\s*", "0.5 ", text)
    text = _WORD_NUMBER.sub(lambda m: str(sum(_NUMBER_WORDS[w] for w in m[0].split())), text)
    text = re.sub(r"\b(\d+) с половиной\b", r"\1.5", text)
    text = re.sub(r"\b(\d+)\s+(?:целая|целых|целые|запятая|точка)\s+(\d+)"
                  r"(?:\s+(десятых|сотых|тысячных))?\b",
                  lambda m: m[1] + "." + m[2].zfill(
                      {None: 1, "десятых": 1, "сотых": 2, "тысячных": 3}[m[3]]), text)
    return text


def _decimal(token: str) -> Decimal:
    """Прочитать число с точкой или запятой."""
    return Decimal(token.replace(",", "."))


def _parts(text: str, voice: bool = False):
    """Выделить название, количество, единицу и цену за всю позицию.

    Args:
        text: Текст одной покупки или объединённые строки чека.
        voice: Не считать число без признаков цены деньгами.

    Examples:
        >>> _parts("Хлеб 2 шт × 30,00 = 60,00")
        ('Хлеб', 2.0, 'шт', 60.0)
    """
    text = " ".join(text.split())
    if voice:
        text = _spoken(text)
    price_label = re.search(r"\bцена\s*[*×xх]\s*кол(?:-?во)?\.?", text, re.I)
    quantity = unit = price = None
    formula = _MATH.search(text, price_label.end() if price_label else 0) if not voice else None
    if formula:
        a, ua, b, ub, total = formula.groups()
        # Явная единица однозначна. В форме «79.90 × 2» дробное с
        # копейками — цена; на вес встречается также «0.530 × 99.00».
        right_qty = ub or (not ua and (re.fullmatch(r"\d+[.,]\d{2}", a)
                                      and not re.fullmatch(r"\d+[.,]\d{2}", b)))
        quantity, unit = (_decimal(b), ub) if right_qty else (_decimal(a), ua)
        price = (_decimal(total) if total else
                 (_decimal(a) * _decimal(b)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))
        text = text[:price_label.start() if price_label else formula.start()] + " " + text[formula.end():]
    measured = list(_QUANTITY.finditer(text))
    if measured:
        if quantity is None:
            quantity, unit = _decimal(measured[-1][1]), measured[-1][2]
        text = _QUANTITY.sub(" ", text)
    if unit:
        unit = next(k for k, pattern in _UNITS.items() if re.fullmatch(pattern, unit, re.I))
    if price is None:
        if voice:
            money = re.search(rf"(?:\b(?:за|по)\s+({_DIGIT})(?:\s*{_RUB})?|"
                              rf"(?<![\w.,])({_DIGIT})\s*{_RUB})", text, re.I)
        else:
            money = re.search(rf"(?<![\w.,])({_DIGIT})\s*(?:{_RUB})?\s*$", text, re.I)
        if money:
            price = _decimal(money[1] or money[2]) if voice else _decimal(money[1])
            text = text[:money.start()] + " " + text[money.end():]
    if voice and quantity is None:
        count = re.search(rf"(?<![\w.,])({_DIGIT})(?![\w.,]|\s*%)", text)
        if count:
            quantity, unit = _decimal(count[1]), "шт"
            text = text[:count.start()] + " " + text[count.end():]
    if voice and money and money[0].startswith("по "):
        price = price * quantity if quantity is not None else None
    text = re.sub(r"^\s*\d+[.)]\s+", "", text).strip(" .,:;=-–—×*")
    return text, float(quantity) if quantity is not None else None, unit, (
        float(price) if price is not None else None)


def _row(raw, scores, method, parts):
    """Собрать строку черновика, не подменяя отсутствующую оценку чтения."""
    name, quantity, unit, price = parts
    proposed, match = _match(name)
    return dict(raw_text=raw, proposed_name=proposed, read_score=mean(scores) if scores else None,
                match_score=match, method=method, quantity=quantity, unit=unit, price=price)


def _receipt(lines, method):
    """Собрать строки одной страницы; присоединить отдельный ценник к покупке.

    Args:
        lines: Пары «исходный текст, оценки фрагментов».
        method: Метка источника `ocr` или `pdf_text`.
    """
    lines = list(lines)
    # В электронном чеке ОФД позиция начинается с «1. Название» и
    # заканчивается «Цена * Кол ...». Между ними бывают переносы названия,
    # а после — реквизиты поставщика, не самостоятельные товары.
    numbered = re.compile(r"^\s*\d+[.)]\s+\S")
    if (method == "pdf_text" and any(numbered.match(t) for t, _ in lines)
            and any(_PRICE_LABEL.match(t) for t, _ in lines)):
        items = []
        block = []
        for raw, _ in lines:
            if numbered.match(raw):
                if block:
                    items.append("\n".join(block))
                block = [raw]
            elif block and _PRICE_LABEL.match(raw):
                block.append(raw)
                # Метка и расчёт могут оказаться на разных строках PDF.
                if _MATH.search(raw):
                    items.append("\n".join(block))
                    block = []
            elif block and not _SERVICE.search(raw):
                block.append(raw)
                if _MATH.search(raw):
                    items.append("\n".join(block))
                    block = []
            elif block:
                items.append("\n".join(block))
                block = []
        if block:
            items.append("\n".join(block))
        return [_row(text, [], method, _parts(text)) for text in items]
    groups = []
    current = None
    for raw, scores in lines:
        text = _PRICE_LABEL.sub("", raw.strip())
        if not text:
            continue
        if _SERVICE.search(text):
            current = None
            continue
        name, qty, _, price = _parts(text)
        if re.search(r"[а-яёa-z]{2}", name, re.I):
            current = ([], [])
            groups.append(current)
        elif current is None or (qty is None and price is None):
            continue
        current[0].append(raw.strip())
        current[1].extend(scores)
    return [_row("\n".join(raw), scores, method, _parts(" ".join(raw))) for raw, scores in groups]


@lru_cache(maxsize=1)
def _reader():
    """Загрузить один CPU-распознаватель EasyOCR с локальным каталогом весов."""
    import easyocr

    return easyocr.Reader(["ru", "en"], gpu=False, verbose=False,
                          model_storage_directory=str(_CACHE / "easyocr" / "model"),
                          user_network_directory=str(_CACHE / "easyocr" / "user_network"))


def _ocr(image):
    """Объединить прямоугольники EasyOCR по высоте и прочитать их слева направо.

    Args:
        image: Путь к изображению или массив пикселей страницы PDF.

    Returns:
        Строки с исходными оценками всех непустых фрагментов.
    """
    boxes = []
    for box, text, confidence in _reader().readtext(image, detail=1, paragraph=False):
        if text.strip():
            ys = [point[1] for point in box]
            boxes.append(((min(ys) + max(ys)) / 2, min(point[0] for point in box),
                          max(ys) - min(ys), text.strip(), float(confidence)))
    rows = []
    for box in sorted(boxes):
        if not rows or box[0] - rows[-1][0][0] > max(1, min(box[2], rows[-1][0][2]) * .55):
            rows.append([])
        rows[-1].append(box)
    ordered = [sorted(row, key=lambda b: b[1]) for row in rows]
    return [(" ".join(b[3] for b in row), [b[4] for b in row]) for row in ordered]


def _pdf(path: Path):
    """Прочитать текстовый слой или растр каждой страницы PDF по отдельности."""
    import pypdfium2 as pdfium

    result = []
    used_ocr = False
    with _PDF_LOCK, closing(pdfium.PdfDocument(str(path))) as doc:
        for index in range(len(doc)):
            with closing(doc[index]) as page:
                with closing(page.get_textpage()) as layer:
                    text = layer.get_text_bounded().strip()
                if text:
                    result.extend(_receipt(((s, []) for s in text.splitlines()), "pdf_text"))
                else:
                    used_ocr = True
                    scale = min(2.5, 4000 / max(page.get_size()))
                    with closing(page.render(scale=scale, grayscale=True)) as bitmap:
                        image = bitmap.to_numpy().reshape(bitmap.height, bitmap.width)
                        result.extend(_receipt(_ocr(prepare.frame(image)), "ocr"))
    engine = f"pypdfium2/{version('pypdfium2')}"
    if used_ocr:
        engine += f"+easyocr/{version('easyocr')}:{_OCR_MODEL}"
    return engine, result


@lru_cache(maxsize=1)
def _whisper():
    """Загрузить Whisper small на CPU; хранить веса и кэш загрузки рядом с модулем."""
    os.environ["HF_HOME"] = str(_CACHE / "huggingface")
    os.environ["HF_XET_CACHE"] = str(_CACHE / "huggingface" / "xet")
    from faster_whisper import WhisperModel

    return WhisperModel(_WHISPER_MODEL, device="cpu", compute_type="int8",
                        download_root=str(_CACHE / "huggingface" / "hub"))


def _voice(segments):
    """Разбить расшифровку по перечислению и усреднить оценки слов каждой позиции.

    Args:
        segments: Сегменты Whisper; без привязки слов оценка остаётся пустой.

    Returns:
        Список строк ASR с нетронутыми десятичными разделителями в `raw_text`.
    """
    phrases, spans = [], []
    offset = 0
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        phrases.append(text)
        cursor = 0
        for word in segment.words or ():
            token = word.word.strip()
            start = text.find(token, cursor)
            if token and start >= 0:
                cursor = start + len(token)
                if word.probability is not None:
                    spans.append((offset + start, offset + cursor, float(word.probability)))
        offset += len(text) + 1
    text = " ".join(phrases)
    result = []
    begin = 0
    for end in _VOICE_BREAK.finditer(text + ";"):
        raw = text[begin:end.start()].strip()
        parts = _parts(raw, voice=True)
        if re.search(r"[а-яёa-z]{2}", parts[0], re.I):
            scores = [p for a, b, p in spans if a < end.start() and b > begin]
            result.append(_row(raw, scores, "asr", parts))
        begin = end.end()
    return result


def recognize(path: Path, source: str) -> tuple[str, list[dict]]:
    """Распознать локальный файл в проверяемый список товарных позиций.

    Args:
        path: Сохранённый файл; для PDF необходимо расширение `.pdf`.
        source: `photo` (камера), `file` (изображение или PDF), `voice` (аудио).

    Returns:
        Версия движка/модели и список словарей. В каждом есть `raw_text`,
        `proposed_name` (None для неизвестного), `read_score`, `match_score`,
        `method`, `quantity`, `unit`, `price`. Нет оценки или числа — None.

    Raises:
        ValueError: Если источник не поддерживается.

    Notes:
        Первый вызов OCR/ASR может загрузить модели в `.cache/`.

    Examples:
        Вызов с существующим файлом: `recognize(Path("чек.pdf"), "file")`.
    """
    if source == "voice":
        segments, _ = _whisper().transcribe(str(path), language="ru", word_timestamps=True)
        engine = f"faster-whisper/{version('faster-whisper')}:{_WHISPER_MODEL}-int8"
        rows = _voice(segments)
    elif source == "barcode":
        import cv2
        import numpy as np
        image = prepare._gray(path)
        scanner = cv2.barcode_BarcodeDetector()
        ok, codes, _, _ = scanner.detectAndDecodeWithType(image)
        if not ok:
            h, w = image.shape
            corners = np.float32([[[0,h-1], [0,0], [w-1,0], [w-1,h-1]]])
            _, codes, _ = scanner.decodeWithType(image, corners)
        engine = f"opencv/{cv2.__version__}:barcode"
        rows = [dict(raw_text=code, method="barcode", proposed_name=None,
                     match_score=None, read_score=None, quantity=None, unit=None, price=None)
                for code in dict.fromkeys(codes) if code and code.isdecimal()]
    elif source == "label":
        engine = f"easyocr/{version('easyocr')}:label"
        rows = []
        for raw, scores in _ocr(prepare._gray(path)):
            measure = _QUANTITY.search(raw)
            qty, unit = _parts(measure[0])[1:3] if measure else (None, None)
            row = _row(raw, scores, "ocr", (raw, qty, unit, None))
            if row["proposed_name"]:
                rows.append(row)
    elif source == "file" and path.suffix.lower() == ".pdf":
        engine, rows = _pdf(path)
    elif source in {"file", "photo"}:
        prepared = prepare.frame(path)
        rows = _receipt(_ocr(prepared), "ocr")
        engine = f"easyocr/{version('easyocr')}:{_OCR_MODEL};w{prepare.WIDTH}"
    else:
        raise ValueError(f"Неизвестный источник: {source}")
    return f"{engine};parser-v1", rows
