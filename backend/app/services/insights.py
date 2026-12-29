"""Семейный отчёт. Цена партии относится ко всему количеству, а не к остатку."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    ProductCategory, StockAction, UnitOfMeasurement, UserGroupProduct as Lot,
    UserGroupProductConsumption, UserGroupProductWaste,
)
from .insights_plan import comparison
from .units import scale

MOSCOW = ZoneInfo("Europe/Moscow")
DAY = timedelta(days=1)
METRICS = ("spending", "food", "waste")


def rubles(value: Decimal) -> float:
    with localcontext() as context:
        context.prec = max(context.prec, value.adjusted() + 4)
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


@dataclass
class Total:
    value: Decimal = Decimal(0)
    priced: int = 0
    missing: int = 0
    quantity: Decimal = Decimal(0)

    def add(self, amount, quantity=Decimal(0)):
        self.quantity += quantity
        if amount is None:
            self.missing += 1
        else:
            self.value += amount
            self.priced += 1

    def result(self):
        return dict(amount=rubles(self.value) if self.priced else None,
                    priced=self.priced, missing=self.missing)


def _standard(quantity, unit):
    base, factor = scale(unit) or (unit, 1)
    if base in ("г", "мл"):
        return quantity * factor / 1000, "кг" if base == "г" else "л"
    return quantity * factor, base


def _summary():
    return {key: Total() for key in METRICS}


def _period(start, end, totals):
    return dict(start=start, end=end, **{k: v.result() for k, v in totals.items()})


def _change(current, previous):
    if not current.priced or not previous.priced or current.missing or previous.missing:
        return None
    return rubles(current.value - previous.value)


class Report:
    def __init__(self, start: date, end: date):
        self.start, self.end = start, end
        self.since = start - (end - start + DAY)
        self.previous, self.current = _summary(), _summary()
        self.categories = defaultdict(Total)
        self.prices = defaultdict(lambda: defaultdict(Total))
        self.wasted = defaultdict(Total)
        self.weeks = {}
        day = start
        while day <= end:
            self.weeks[day] = _summary()
            day += DAY * (7 - day.weekday())

    def record(self, day, key, lot, unit, quantity, category=None):
        amount = lot.price
        if amount is not None and (not amount.is_finite() or amount < 0):
            amount = None
        if key != "spending":
            amount = (amount * quantity / lot.quantity
                      if amount is not None and lot.quantity > 0 else None)
        if day < self.start:
            self.previous[key].add(amount)
            return
        self.current[key].add(amount)
        monday = day - DAY * day.weekday()
        self.weeks[max(monday, self.start)][key].add(amount)
        size, standard = _standard(quantity, unit)
        identity = (lot.id_product, lot.product_name, standard)
        if key == "waste":
            self.wasted[identity].add(amount, size)
        if key == "spending":
            self.categories[category or "Без категории"].add(amount)
            if amount is not None and size > 0:
                self.prices[identity][day].add(amount, size)

    def result(self):
        prices = [
            dict(name=name, unit=unit, points=[
                dict(date=day, price=rubles(total.value / total.quantity))
                for day, total in sorted(points.items())])
            for (_, name, unit), points in sorted(self.prices.items())
        ]
        wasted = [
            dict(name=name, unit=unit, quantity=float(total.quantity), **total.result())
            for (_, name, unit), total in sorted(self.wasted.items())
        ]
        categories = [dict(name=name, **total.result()) for name, total in sorted(
            self.categories.items(), key=lambda pair: (-pair[1].value, pair[0]))]
        weeks = [_period(day, min(self.end, day + DAY * (6 - day.weekday())), totals)
                 for day, totals in self.weeks.items()]
        return dict(**_period(self.start, self.end, self.current),
                    categories=categories, prices=prices, wasted=wasted, weeks=weeks,
                    previous=_period(self.since, self.start - DAY, self.previous),
                    change={k: _change(self.current[k], self.previous[k]) for k in METRICS})


def _receipts(session, group_id, since, until):
    # У партий нет даты создания. Не приписываем старые запасы дате срока годности.
    actions = session.scalars(select(StockAction).where(
        StockAction.group_id == group_id, StockAction.undone_at.is_(None),
        StockAction.kind.in_(("purchase", "manual")),
        StockAction.created_at >= since, StockAction.created_at < until,
    ).order_by(StockAction.created_at, StockAction.id))
    origins = {}
    for action in actions:
        for line in action.lines:
            origins.setdefault(line["lot"], (action, line))
    if not origins:
        return
    rows = session.execute(select(Lot, UnitOfMeasurement.name, ProductCategory.name)
        .join(UnitOfMeasurement, UnitOfMeasurement.id == Lot.id_unit_of_measurement)
        .outerjoin(ProductCategory, ProductCategory.id == Lot.id_product_category)
        .where(Lot.id_user_group == group_id, Lot.is_deleted.is_not(True),
               Lot.id.in_(origins.keys())))
    lots = {row[0].id: row for row in rows}
    for lot_id, (action, line) in origins.items():
        if lot_id in lots:
            yield action, line, *lots[lot_id]


def _usage(session, group_id, model, since, until):
    # Поля date_time записываются через datetime.now() без часового пояса.
    return session.execute(select(Lot, UnitOfMeasurement.name, model.date_time, model.quantity)
        .select_from(model).join(Lot, Lot.id == model.id_user_group_product)
        .join(UnitOfMeasurement, UnitOfMeasurement.id == Lot.id_unit_of_measurement)
        .where(Lot.id_user_group == group_id, Lot.is_deleted.is_not(True),
               model.undone_at.is_(None),
               model.date_time >= since.astimezone().replace(tzinfo=None),
               model.date_time < until.astimezone().replace(tzinfo=None)))


def report(session: Session, group_id: int, start: date, end: date) -> dict:
    result = Report(start, end)
    since = datetime.combine(result.since, time.min, MOSCOW).astimezone(timezone.utc)
    until = datetime.combine(end + DAY, time.min, MOSCOW).astimezone(timezone.utc)
    cycles = {}
    for action, line, lot, unit, category in _receipts(session, group_id, since, until):
        stamp = action.created_at
        if stamp.tzinfo is None:  # SQLite хранит UTC без смещения.
            stamp = stamp.replace(tzinfo=timezone.utc)
        day = stamp.astimezone(MOSCOW).date()
        result.record(day, "spending", lot, unit, lot.quantity, category)
        if day >= start and action.kind == "purchase" and action.cycle_id is not None:
            # Для плана берём количество именно при подтверждении, до правок остатка.
            _, lines = cycles.setdefault(action.cycle_id, (action.created_at, []))
            lines.append(dict(name=lot.product_name, unit=unit, amount=str(lot.quantity)) | line)
    for key, model in (("food", UserGroupProductConsumption), ("waste", UserGroupProductWaste)):
        for lot, unit, stamp, quantity in _usage(session, group_id, model, since, until):
            result.record(stamp.astimezone(MOSCOW).date(), key, lot, unit, quantity)
    return dict(result.result(), plan=comparison(session, group_id, cycles))
