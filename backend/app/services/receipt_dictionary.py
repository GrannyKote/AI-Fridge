"""Optional product-name hints, never a product ID, substitution or stock change."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from unicodedata import normalize


RESOURCE = Path(__file__).with_suffix(".json")
# Hash only the reviewed, sorted common vocabulary, not the upstream data files.
APPROVED_NAMES = "5d5f5e6509024c543a410e836e110ee7902ca07a946b38ef4433c1706db1df93"
NAME = re.compile(r"[а-я]+(?:[ -][а-я]+)*")


def approved(names):
    if not isinstance(names, list) or not all(isinstance(n, str) and NAME.fullmatch(n) for n in names):
        return False
    payload = ("\n".join(names) + "\n").encode("utf-8")
    return names == sorted(set(names)) and sha256(payload).hexdigest() == APPROVED_NAMES


# Editorial rules for entire phrases only. H1 contains names, not OCR aliases.
_ALIASES = {
    "кеф": "кефир", "смет": "сметана", "твор": "творог", "греч": "гречка",
    "огур": "огурцы", "картоф": "картофель", "гречневая крупа": "гречка",
    "крупа гречневая": "гречка",
    "мол паст": "молоко", "молоко паст": "молоко", "молоко пастеризованное": "молоко",
    "мол ультрапаст": "молоко ультрапастеризованное",
    "молоко ультрапаст": "молоко ультрапастеризованное",
    "кур грудка": "куриная грудка", "грудка кур": "куриная грудка",
    "филе кур": "куриное филе", "кур филе": "куриное филе",
    "сыр росс": "сыр российский",
    "яйцо куриное": "яйца", "яйца куриные": "яйца",
}
_FAT_LIMITS = {
    "молоко": 10, "молоко ультрапастеризованное": 10, "молоко безлактозное": 10,
    "молоко козье": 10, "кефир": 10, "ряженка": 10, "йогурт": 15,
    "йогурт греческий": 15, "йогурт питьевой": 15, "творог": 30, "сметана": 50,
    "сливки": 50, "сливочное масло": 99,
}


def _index(names):
    variants = {}
    endings = ("ый", "ой", "ая", "ое", "ые", "ий", "яя", "ее", "ие", "ье", "ья", "ьи")
    for name in names:
        variants.setdefault(name, set()).add(name)
        words = name.split()
        # Require an adjective-like ending. "минтая" is a genitive noun, not an adjective.
        if len(words) == 2 and any(w != "минтая" and w.endswith(endings) for w in words):
            variants.setdefault(" ".join(reversed(words)), set()).add(name)
    for alias, target in _ALIASES.items():
        if target in names:
            variants.setdefault(alias, set()).add(target)
    return {key: next(iter(values)) for key, values in variants.items() if len(values) == 1}


@lru_cache(maxsize=1)
def _load():
    try:
        names = json.loads(RESOURCE.read_text(encoding="utf-8"))
        return _index(names) if approved(names) else {}
    except (OSError, ValueError, RecursionError):
        return {}


@lru_cache(maxsize=1)
def base_names() -> tuple[str, ...]:
    """Offer only reviewed names, not the alias keys or any receipt data."""
    return tuple(sorted({name.capitalize() for name in _load().values()}))


def suggest_name(name: str) -> str | None:
    """Suggest a single base name for an already parsed receipt item. Fail closed."""
    if not isinstance(name, str) or not 1 <= len(name) <= 512 or "\n" in name or "\r" in name:
        return None
    folded = " ".join(normalize("NFC", name).casefold().replace("ё", "е").split())
    original = re.sub(r"(?<=[а-я])\.(?= |$)", "", folded)
    key = original
    fat = re.fullmatch(r"([а-я -]+) ([0-9]{1,2}(?:[.,][0-9]{1,2})?) ?%", key)
    if fat:
        key = "молоко" if fat[1] == "мол" else fat[1]
    elif re.fullmatch(r"(?:яйцо(?: куриное)?|яйца(?: куриные)?) [сcд][0123ов]", key):
        key = "яйца"
    target = _load().get(key)
    if not target or target == original:
        return None
    if fat and (target not in _FAT_LIMITS or float(fat[2].replace(",", ".")) > _FAT_LIMITS[target]):
        return None
    return target.capitalize()
