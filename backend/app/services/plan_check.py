"""Пересчёт для связанных блюд без изменения заказа и остатков."""
import json
from datetime import date, datetime, time, timezone
from decimal import Decimal
from hashlib import sha256

from sqlalchemy import select

from ..models import Meal, StockAction, StockReview, UserGroupPurchase, UserGroupPurchaseProduct
from . import pantry, units


def stock_index(session, group_id):
    return _index(pantry.list_products(session, group_id))


def _index(lots):
    result = {}
    for r in lots:
        result.setdefault(key(r["product_name"]), []).append((r["id"], r["unit"], str(r["remaining"]),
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
    prefix += ("Из общего запаса" if shared else "Из запаса") + f" учтено {fmt(used)}. "
    missing = total - used
    return prefix + ("Запаса хватает" if not missing else "Не хватает " + fmt(missing))


def _confirmed(review, snapshot):
    detail = review.detail
    until = detail.get("best_before")
    if (detail.get("state") != "confirmed" or review.stock_snapshot != snapshot
            or (detail["amount"] and not until)):
        return None
    return [(until, Decimal(str(detail["amount"])))] if detail["amount"] else []


def _utc(moment):
    # SQLite возвращает UTC без tzinfo, PostgreSQL сохраняет часовой пояс.
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _supply(name, unit, review, lots, purchased):
    """Сверка заменяет партии из своего снимка, а не складывается с ними."""
    pool = []
    if review:
        # Восстанавливаем снимок до докупки. Любая другая правка запаса
        # инвалидирует сверку. Партии после повторной сверки не вычитаем дважды.
        new = [r for r in lots if r["id"] in purchased and purchased[r["id"]] > _utc(review.checked_at)]
        new_ids = {r["id"] for r in new}
        before = _index(r for r in lots if r["id"] not in new_ids)
        pool = _confirmed(review, before.get(name, ""))
        if pool is None:
            return None
        lots = new
    elif not lots:
        return None
    if len({r["id_product"] for r in lots}) > 1:
        return None
    for lot in lots:
        scale = units.scale(lot["unit"])
        if (lot["needs_review"] or not lot["best_before"] or not scale or scale[0] != unit):
            return None
        # remaining уже содержит результат раскрытия фасовки и всех списаний.
        pool.append((lot["best_before"].isoformat(), max(Decimal(0), lot["remaining"]) * scale[1]))
    return pool


def _calculate(rows, meals, today, supply):
    # Каждая часть потребности участвует в распределении отдельно, в порядке дат.
    groups = {}
    priority = {}
    result = {}
    for row in rows:
        source = row["meal_source"]
        if not source:
            continue
        pair = key(source["ingredient"]), source["unit"]
        priority[row["id"]] = row.get("priority", row["id"])
        groups.setdefault(pair, {})[row["id"]] = requirements(source, meals)
    for (name, unit), needs in groups.items():
        pool = supply(name, unit)
        used = {}
        if pool is not None:
            # Сначала ближайшая потребность, затем партия с ближайшим сроком.
            available = iter(sorted(pool))
            until, left = next(available, (None, 0))
            used = {rid: Decimal(0) for rid in needs}
            parts = sorted((day, priority[rid], rid, amount) for rid,(items,_) in needs.items()
                           for day,amount in items or [])
            for day, _, rid, amount in parts:
                while until and amount > 0:
                    if not left or until < max(today, day):
                        until, left = next(available, (None, 0))
                        continue
                    take = min(left, amount)
                    left -= take
                    amount -= take
                    used[rid] += take
        for rid, (items, changed) in needs.items():
            text = describe(unit, items, changed, used.get(rid), len(needs) > 1)
            missing = None
            if items == []:
                missing = Decimal(0)
            elif items and rid in used:
                missing = sum(q for _, q in items) - used[rid]
            result[rid] = (text, missing)
    return result


def checks(rows, meals, reviews, index, today):
    def supply(name, unit):
        review = reviews.get((name, unit))
        return _confirmed(review, index.get(name, "")) if review else None
    return {rid: text for rid, (text, _) in _calculate(rows, meals, today, supply).items()}


def _completed(session, group_id, purchase_id):
    return session.execute(select(
        UserGroupPurchaseProduct.id, UserGroupPurchaseProduct.meal_source
    ).where(
        UserGroupPurchaseProduct.id_user_group == group_id,
        UserGroupPurchaseProduct.id_user_group_purchase == purchase_id,
        UserGroupPurchaseProduct.is_purchased.is_(True),
        UserGroupPurchaseProduct.meal_source.is_not(None),
    ).order_by(UserGroupPurchaseProduct.id)).mappings().all()


def _with_completed(pending, completed):
    """Купленные строки того же цикла резервируют запас до готовки.

    При докупке у остатка новый ID. Для каждой потребности оставляем только
    одну строку и исходный приоритет в пределах дня.
    """
    owner = {}
    active = {}
    for row in [*pending, *completed]:
        source = row["meal_source"]
        if not source:
            continue
        versions = {}
        for mid, version in source["versions"].items():
            part = key(source["ingredient"]), source["unit"], int(mid)
            if part in owner:
                previous = active[owner[part]]
                previous["priority"] = min(previous["priority"], row["id"])
            else:
                owner[part] = row["id"]
                versions[mid] = version
        if versions:
            active[row["id"]] = dict(id=row["id"], priority=row["id"], meal_source=dict(source, versions=versions))
    return active.values()


def _supply_for(session, group_id, purchase_id, completed):
    reviews = {}
    for r in session.scalars(select(StockReview).where(
            StockReview.group_id == group_id).order_by(StockReview.id.desc())):
        reviews.setdefault((key(r.detail["name"]), r.detail["unit"]), r)
    ingredients = {row["id"]: key(row["meal_source"]["ingredient"]) for row in completed}
    assigned = {}
    purchased = {}
    for action in session.scalars(select(StockAction).where(
            StockAction.group_id == group_id, StockAction.cycle_id == purchase_id,
            StockAction.kind == "purchase", StockAction.undone_at.is_(None))):
        for line in action.lines:
            purchased[line["lot"]] = _utc(action.created_at)
            if line.get("line") in ingredients:
                # Подтверждённая замена относится только к исходной потребности.
                # Не добавляем вторую копию партии под фактическим названием.
                assigned[line["lot"]] = ingredients[line["line"]]
    lots = {}
    for lot in pantry.list_products(session, group_id):
        name = assigned.get(lot["id"], key(lot["product_name"]))
        lots.setdefault(name, []).append(lot)

    def supply(name, unit):
        return _supply(name, unit, reviews.get((name, unit)), lots.get(name, []), purchased)
    return supply


def period_needs(session, group_id, start, end):
    """Одна потребность на ингредиент и размерность, даже для нескольких блюд."""
    meals = {m.id: m for m in session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.cancelled.is_(False), Meal.consumption.is_(None),
        Meal.planned_at >= datetime.combine(start, time.min),
        Meal.planned_at <= datetime.combine(end, time.max)).order_by(Meal.planned_at, Meal.id))}
    groups = {}
    dimensions = {}
    for meal in meals.values():
        for item in meal.current.get("ingredients", []):
            name = key(item["name"])
            scale = units.scale(item["unit"])
            unit = scale[0] if scale else None
            dimensions.setdefault(name, set()).add(unit)
            if unit:
                groups.setdefault((name, unit), {})[meal.id] = meal.version
    if not groups:
        return []
    rows = [dict(id=rid, meal_source=dict(ingredient=name, unit=unit, versions=versions))
            for rid, ((name, unit), versions) in enumerate(groups.items())]
    purchase_id = session.scalar(select(UserGroupPurchase.id).where(
        UserGroupPurchase.id_user_group == group_id).order_by(UserGroupPurchase.id.desc()).limit(1))
    supply = _supply_for(session, group_id, purchase_id, _completed(session, group_id, purchase_id))
    suggestions = _calculate(rows, meals, date.today().isoformat(), supply)
    results = []
    for rid, (name, unit) in enumerate(groups):
        _, missing = suggestions[rid]
        known = missing is not None and len(dimensions[name]) == 1
        results.append(dict(name=name, unit=unit, plan_quantity=float(round(missing, 9)) if known else None))
    return results


def annotate(session, group_id, rows, purchase_id):
    if not any(row["meal_source"] for row in rows):
        return rows
    completed = _completed(session, group_id, purchase_id)
    active = _with_completed(rows, completed)
    ids = {int(mid) for row in active for mid in row["meal_source"]["versions"]}
    meals = {m.id: m for m in session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.id.in_(ids)))}

    supply = _supply_for(session, group_id, purchase_id, completed)
    suggestions = _calculate(active, meals, date.today().isoformat(), supply)
    annotated = []
    for row in rows:
        source = row["meal_source"]
        if not source:
            annotated.append(row)
            continue
        text, missing = suggestions[row["id"]]
        scale = units.scale(row["unit"])
        quantity = None
        if missing is not None and scale and scale[0] == source["unit"]:
            quantity = float(round(missing / scale[1], 9))
        annotated.append(dict(row, plan_check=text, plan_quantity=quantity))
    return annotated
