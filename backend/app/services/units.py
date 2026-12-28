"""Пересчёт только внутри одной размерности. Исходные партии не меняются."""

from decimal import Decimal


_SCALES = {
    alias: (base, factor)
    for base, factor, aliases in (
        ("г", 1, "г гр грамм грамма граммов g"),
        ("г", 1000, "кг килограмм килограмма килограммов kg"),
        ("мл", 1, "мл миллилитр миллилитра миллилитров ml"),
        ("мл", 1000, "л литр литра литров l"),
        ("шт", 1, "шт штука штуки штук pcs"),
    )
    for alias in aliases.split()
}


def scale(name: str | None):
    return _SCALES.get((name or "").strip().lower().removesuffix("."))


def convert(quantity: Decimal, source: str, target: str) -> Decimal:
    before, after = scale(source), scale(target)
    if not before or not after or before[0] != after[0]:
        raise ValueError("Пересчёт невозможен: проверьте единицы и размер упаковки")
    return quantity * before[1] / after[1]
