"""Пересчёт для связанных блюд без изменения заказа и остатков."""
import json
from datetime import date
from decimal import Decimal
from hashlib import sha256

from sqlalchemy import select

from ..models import Meal, StockReview
from . import pantry, units


def stock_index(session, group_id):
    result = {}
    for r in pantry.list_products(session, group_id):
        key = " ".join(r["product_name"].lower().split())
        result.setdefault(key, []).append((r["id"], r["unit"], str(r["remaining"]),
                                            str(r["best_before"]), r["id_product"], r["needs_review"]))
    return {k: sha256(json.dumps(v).encode()).hexdigest() for k, v in result.items()}


def key(name):
    return " ".join(name.lower().split())


def requirements(source, meals):
    name, unit = key(source["ingredient"]), source["unit"]
    parts = []
    changed = False
    for mid, version in source["versions"].items():
        meal = meals.get(int(mid))
        if not meal or meal.cancelled or meal.consumption:
            changed = True
            continue
        changed |= meal.version != version
        data = meal.current
        for item in data.get("ingredients", []):
            if key(item["name"]) != name:
                continue
            scale = units.scale(item["unit"])
            if not scale or scale[0] != unit or item["amount"] is None:
                return None, True
            amount = Decimal(str(item["amount"])) * scale[1] * data["portions"] / data["base_portions"]
            parts.append((meal.planned_at.date().isoformat(), amount))
    return parts, changed


def describe(unit, parts, changed, used, shared):
    if parts is None:
        return "Проверьте состав и единицы в календаре"
    if not parts:
        return "В связанных блюдах больше не требуется. Проверьте строку перед покупкой"
    total = sum(q for _, q in parts)
    def fmt(value):
        return f"{value:.9f}".rstrip("0").rstrip(".") + " " + unit
    prefix = "План изменился. " if changed else ""
    prefix += f"По связанным блюдам нужно {fmt(total)}, первая дата: {min(parts)[0]}. "
    if used is None:
        return prefix + f"Уточните остаток и срок: если хватает, покупать не нужно; если нет запаса, нужно {fmt(total)}"
    if shared:
        prefix += f"Из общего запаса учтено {fmt(used)}. "
    missing = total - used
    return prefix + ("Запаса хватает" if not missing else "Не хватает " + fmt(missing))


def checks(rows, meals, reviews, index, today):
    # Каждая часть потребности участвует в распределении отдельно, в порядке дат.
    groups = {}
    result = {}
    for row in rows:
        source = row["meal_source"]
        if not source:
            continue
        pair = key(source["ingredient"]), source["unit"]
        groups.setdefault(pair, {})[row["id"]] = requirements(source, meals)
    for (name, unit), needs in groups.items():
        review = reviews.get((name, unit))
        detail = review.detail if review else {}
        until = detail.get("best_before")
        valid = (detail.get("state") == "confirmed" and review.stock_snapshot == index.get(name, "")
                 and (not detail["amount"] or until))
        used = {}
        if valid:
            available = Decimal(str(detail["amount"]))
            used = {rid: Decimal(0) for rid in needs}
            parts = sorted((day, rid, amount) for rid,(items,_) in needs.items()
                           for day,amount in items or [])
            for day, rid, amount in parts:
                if until and until >= max(today, day):
                    take = min(available, amount)
                    available -= take
                    used[rid] += take
        for rid, (items, changed) in needs.items():
            result[rid] = describe(unit, items, changed, used.get(rid), len(needs) > 1)
    return result


def annotate(session, group_id, rows):
    ids = {int(mid) for row in rows if row["meal_source"] for mid in row["meal_source"]["versions"]}
    if not ids:
        return rows
    meals = {m.id: m for m in session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.id.in_(ids)))}
    reviews = {}
    for r in session.scalars(select(StockReview).where(
            StockReview.group_id == group_id).order_by(StockReview.id.desc())):
        reviews.setdefault((key(r.detail["name"]), r.detail["unit"]), r)
    index = stock_index(session, group_id)
    today = date.today().isoformat()
    suggestions = checks(rows, meals, reviews, index, today)
    return [dict(row, plan_check=suggestions.get(row["id"])) for row in rows]
