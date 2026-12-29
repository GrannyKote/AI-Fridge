"""Сводка по подтверждённым блюдам и порциям, без повторного учёта ингредиентов."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from ..models import Meal, StockAction, UserGroupProduct as Lot, UserGroupProductConsumption as Usage
from .insights import Total


MOSCOW = ZoneInfo("Europe/Moscow")
DAY = timedelta(days=1)


def cooking_cost(session, group_id, records, total_g):
    """Фиксируем цену до любых последующих исправлений партий. Без округления до копеек."""
    snapshot = dict(yield_g=total_g, ingredient_cost=None)
    if not records:
        return snapshot
    stmt = (select(Usage.id, Lot.id, Usage.quantity, Lot.quantity, Lot.price)
            .select_from(Usage).join(Lot, Lot.id == Usage.id_user_group_product)
            .where(Usage.id.in_([r["id"] for r in records]), Usage.undone_at.is_(None),
                   Lot.id_user_group == group_id, Lot.is_deleted.is_not(True)))
    expected = {(r["id"], r["lot"]) for r in records}
    cost = Decimal(0)
    for entry, lot, used, quantity, price in session.execute(stmt):
        if (entry, lot) not in expected or price is None or price < 0 or not 0 < used <= quantity:
            return snapshot
        expected.remove((entry, lot))
        cost += price * used / quantity
    if not expected:
        snapshot["ingredient_cost"] = str(cost)
    return snapshot


def _iso_day(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _event_day(value):
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
        # Ранние записи без смещения сохранялись по местным часам семьи.
        return at.astimezone(MOSCOW).date() if at.tzinfo else at.date()
    except (ValueError, OverflowError):
        return None


def _positive(n):
    return type(n) is int and n > 0


def _ingredient_cost(consumption):
    value = consumption.get("ingredient_cost")
    if not isinstance(value, str) or consumption.get("prepared_only"):
        return None
    try:
        cost = Decimal(value)
    except InvalidOperation:
        return None
    return cost if cost.is_finite() and cost >= 0 else None


def _total():
    return dict(portions=0, grams=None, unknown_weight=0)


def _add(total, portions, grams):
    total["portions"] += portions
    if _positive(grams):
        total["grams"] = (total["grams"] or 0) + grams
    else:
        total["unknown_weight"] += portions


def summarize(rows, today, start, end):
    week = dict(start=start, end=end, planned=0, completed=0)
    lifetime = dict(cooked=0, eaten=0)
    totals = {name: _total() for name in (
        "eaten", "discarded", "near_expiry", "saved_by_reminder", "at_risk",
    )}
    risks = []
    unknown_expiry = 0
    discarded_cost = Total()
    for planned_at, name, consumption, has_action in rows:
        prepared = bool(consumption and consumption.get("prepared_only"))
        cooked = bool(consumption and has_action and not prepared)
        if not prepared and start <= planned_at.date() <= end:
            week["planned"] += 1
            week["completed"] += int(cooked)
        if not (prepared or cooked):
            continue
        lifetime["cooked"] += int(cooked)
        stock = consumption.get("portions") or {}
        left = stock.get("remaining")
        expiry = _iso_day(stock.get("best_before"))
        if _positive(left) and expiry in (today, today + DAY):
            grams = stock.get("remaining_g")
            _add(totals["at_risk"], left, grams)
            risks.append(dict(name=name, best_before=expiry, portions=left,
                              grams=grams if _positive(grams) else None))

        cost = _ingredient_cost(consumption)
        output = consumption.get("yield_g")
        accounted = 0
        for change in stock.get("changes", []):
            action = change.get("action")
            portions = change.get("amount")
            if action not in ("eat", "discard") or not _positive(portions) or change.get("undone_at"):
                continue
            day = _event_day(change.get("at"))
            if not day or day > today:
                continue
            lifetime["eaten"] += int(action == "eat")
            grams = change.get("grams")
            # Ограничение на весь журнал, включая предыдущие недели. После сверки
            # остаток может вырасти, но это не увеличивает выход исходного блюда.
            if _positive(grams):
                accounted += grams
            else:
                cost = None
            if not start <= day <= end:
                continue
            if action == "discard":
                _add(totals["discarded"], portions, grams)
                known = cost is not None and _positive(output) and accounted <= output
                discarded_cost.add(cost * grams / output if known else None)
                continue
            _add(totals["eaten"], portions, grams)
            # Только снимок срока при событии. Новый срок после сверки не меняет историю.
            until = _iso_day(change.get("best_before"))
            if until is None:
                unknown_expiry += portions
            elif until in (day, day + DAY):
                _add(totals["near_expiry"], portions, grams)
                if change.get("saved_by_reminder") is True:
                    _add(totals["saved_by_reminder"], portions, grams)
    risks.sort(key=lambda row: (row["best_before"], row["name"]))
    return dict(today=today, week=week, lifetime=lifetime, **totals, discarded_cost=discarded_cost.result(),
                unknown_expiry=unknown_expiry, risk_items=risks)


def progress(session, group_id, day=None):
    today = datetime.now(MOSCOW).date()
    anchor = day or today
    start = anchor - timedelta(days=anchor.weekday())
    end = start + 6 * DAY
    # IN, а не JOIN: каждый план и каждый его журнал учитываются не более раза.
    active = select(StockAction.meal_id).where(
        StockAction.group_id == group_id, StockAction.kind == "meal",
        StockAction.undone_at.is_(None), StockAction.meal_id.is_not(None))
    stmt = select(Meal.planned_at, Meal.current["name"].as_string(), Meal.consumption,
                  Meal.id.in_(active)).where(
        Meal.group_id == group_id, Meal.cancelled.is_(False),
        or_(Meal.consumption.is_not(None),
            Meal.planned_at.between(datetime.combine(start, datetime.min.time()),
                                    datetime.combine(end, datetime.max.time()))),
    ).execution_options(yield_per=250)
    return dict(group_id=group_id, **summarize(session.execute(stmt), today, start, end))
