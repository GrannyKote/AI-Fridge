"""Оценка стоимости ингредиентов по ценам одной семьи, без записи в кладовую."""
from collections import defaultdict
from datetime import timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from math import isfinite
from zoneinfo import ZoneInfo

from sqlalchemy import select

from ..models import StockAction, UnitOfMeasurement, UserGroupProduct
from .units import scale


def _key(name):
    return " ".join(name.lower().split())


def price_index(session, group_id):
    """Один индекс на каталог. Количество партии уже включает всю фасовку."""
    lot = UserGroupProduct
    rows = session.execute(select(
        lot.id, lot.product_name, lot.id_product, lot.quantity, lot.price,
        UnitOfMeasurement.name.label("unit"),
    ).join(UnitOfMeasurement, UnitOfMeasurement.id == lot.id_unit_of_measurement).where(
        lot.id_user_group == group_id, lot.is_deleted.is_not(True),
        lot.needs_review.is_not(True),
    ).order_by(lot.id.desc()))
    products = defaultdict(set)
    candidates = defaultdict(list)
    for row in rows:
        unit = scale(row.unit)
        name = _key(row.product_name)
        if not unit or not name:
            continue
        key = name, unit[0]
        products[key].add(row.id_product)
        if (row.price is not None and row.price.is_finite() and row.price >= 0
                and row.quantity.is_finite() and row.quantity > 0):
            # Не используем remaining: расход и списание не меняют цену за грамм.
            candidates[key].append((row.id, row.price / (row.quantity * unit[1])))
    if not candidates:
        return {}

    timestamps = {}
    for created, lines in session.execute(select(StockAction.created_at, StockAction.lines).where(
        StockAction.group_id == group_id, StockAction.undone_at.is_(None),
        StockAction.kind.in_(("purchase", "manual")),
    )):
        for line in lines:
            timestamps[line["lot"]] = created

    index = {}
    for key, prices in candidates.items():
        if len(products[key]) != 1:
            continue
        # До журнала дат не было. Для таких партий известен только порядок ввода.
        if all(pid in timestamps for pid, _ in prices):
            prices.sort(key=lambda p: (timestamps[p[0]], p[0]), reverse=True)
        pid, rate = prices[0]
        stamp = timestamps.get(pid)
        if stamp is not None:
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            stamp = stamp.astimezone(ZoneInfo("Europe/Moscow")).date()
        index[key] = rate, stamp
    return index


def estimate(index, ingredients, base_portions):
    """Не выдаём неполную сумму за стоимость блюда."""
    total = Decimal(0)
    missing = []
    dates = []
    for item in ingredients:
        name = (item.get("name") or "").strip() or "Без названия"
        unit = scale(item.get("unit"))
        price = index.get((_key(name), unit[0])) if unit else None
        try:
            amount = Decimal(str(item.get("amount")))
        except InvalidOperation:
            amount = None
        if not price or amount is None or not amount.is_finite() or amount <= 0:
            missing.append(name)
            continue
        rate, day = price
        total += amount * unit[1] * rate
        dates.append(day)

    if missing or not dates:
        return dict(per_portion=None, missing=list(dict.fromkeys(missing)),
                    note="Не для всех ингредиентов известны цена семьи и количество в совместимых единицах.")
    if type(base_portions) is not int or base_portions <= 0:
        return dict(per_portion=None, missing=[], note="Уточните число порций.")
    try:
        value = float((total / base_portions).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        value = None
    if value is None or not isfinite(value):
        return dict(per_portion=None, missing=[], note="Проверьте цену и количество.")
    note = "По последним известным ценам семьи."
    known = [day for day in dates if day is not None]
    if known:
        note += " Самая ранняя из использованных записей: " + min(known).strftime("%d.%m.%Y") + "."
    if len(known) != len(dates):
        note += " Дата части цен неизвестна." if known else " Дата цен неизвестна."
    return dict(per_portion=value, missing=[], note=note)
