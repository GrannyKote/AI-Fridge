"""Сводка по подтверждённым блюдам и порциям, без повторного учёта ингредиентов."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from ..models import Meal, StockAction


MOSCOW = ZoneInfo("Europe/Moscow")
DAY = timedelta(days=1)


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

        for change in stock.get("changes", []):
            action = change.get("action")
            portions = change.get("amount")
            if action not in ("eat", "discard") or not _positive(portions) or change.get("undone_at"):
                continue
            day = _event_day(change.get("at"))
            if not day or day > today:
                continue
            lifetime["eaten"] += int(action == "eat")
            if not start <= day <= end:
                continue
            grams = change.get("grams")
            if action == "discard":
                _add(totals["discarded"], portions, grams)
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
    return dict(today=today, week=week, lifetime=lifetime, **totals,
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
