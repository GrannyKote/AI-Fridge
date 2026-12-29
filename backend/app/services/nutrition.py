"""Estimated nutrients per equal portion of the supplied ingredient amounts."""

import json
from math import isfinite
from pathlib import Path


_FOODS = json.loads(
    (Path(__file__).resolve().parents[1] / "data/nutrition.json").read_text(encoding="utf8")
)
_CUP_ML = 240  # FDA household measure for nutrition labels
_ATTRIBUTION = "USDA FoodData Central, SR Legacy (04/2018), CC0 1.0"
_WARNING = (
    "КБЖУ рассчитаны по ингредиентам до приготовления. Список возможных аллергенов "
    "неполный и не учитывает следы. Проверьте состав и предупреждения на упаковке."
)


def _positive(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and number > 0 else None


def _grams_per_unit(food, unit):
    if unit == "г":
        return 1
    if unit == "мл" and "grams_per_cup" in food:
        return food["grams_per_cup"] / _CUP_ML
    if unit == "шт":
        return food.get("grams_per_piece")
    return None


def nutrition(ingredients, portions):
    """Use base portions for unscaled recipes. Never return a partial nutrient sum."""
    totals = dict(kcal=0.0, protein=0.0, fat=0.0, carbs=0.0)
    allergens = set()
    missing = []
    assumptions = []
    for item in ingredients:
        name = item.get("name") or "Ингредиент без названия"
        food = _FOODS.get(name)
        if food:
            allergens.update(food["allergens"])
            if "assumption" in food:
                assumptions.append(f"{name}: {food['assumption']}")

        factor = _grams_per_unit(food, item.get("unit")) if food else None
        amount = _positive(item.get("amount"))
        if not factor or not amount or any(food.get(k) is None for k in totals):
            missing.append(name)
            continue
        for key in totals:
            totals[key] += food[key] * (amount / 100 * factor)

    count = _positive(portions)
    per_portion = None
    if ingredients and count and not missing:
        values = {key: total / count for key, total in totals.items()}
        if all(isfinite(v) for v in values.values()):
            per_portion = {k: round(v, 1) for k, v in values.items()}
    return {
        "per_portion": per_portion,
        "missing": list(dict.fromkeys(missing)),
        "allergens": sorted(allergens),
        "assumptions": list(dict.fromkeys(assumptions)),
        "attribution": _ATTRIBUTION,
        "warning": _WARNING,
    }
