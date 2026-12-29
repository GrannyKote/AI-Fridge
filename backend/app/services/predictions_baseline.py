"""Transparent calendar baselines. No training, cross-household priors or writes."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from statistics import median

from .units import scale

USAGE_WINDOW = 28
PURCHASE_WINDOW = 90
HORIZON = 7


def _show(amount):
    return f"{float(amount):.6g}".replace(".", ",")


def _next_purchase(days, today):
    # Multiple checkouts on one date are one shopping day, not a zero interval.
    days = sorted({day for day in days if 0 <= (today - day).days < PURCHASE_WINDOW})
    if len(days) < 3:
        return None, (f"Число дней с завершёнными закупками за последние {PURCHASE_WINDOW} дн.: {len(days)}. "
                      "Для оценки нужны как минимум три даты.")
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    interval = median(gaps)
    # Round a half day up rather than using Python's ties-to-even rounding.
    expected = days[-1] + timedelta(days=int(interval + 0.5))
    reason = (f"Последняя закупка {days[-1]:%d.%m.%Y}. Медиана интервалов между "
              f"закупками за {PURCHASE_WINDOW} дней: {_show(interval)} дн. "
              f"Учтено дат: {len(days)}.")
    if expected < today:
        return None, reason + " Обычный интервал уже прошёл. Для новой оценки нужна следующая закупка."
    return expected, reason


def _usage(events, today, unit, reasons):
    total = sum(events.values(), Decimal(0))
    observed = (today - min(events)).days + 1 if events else 0
    if len(events) < 3 or observed < 7:
        reasons.append(f"Дней с расходом за последние {USAGE_WINDOW} дн.: {len(events)}. "
                       "Нужно хотя бы три даты расхода и семь дней наблюдения.")
        return None, observed
    if (today - max(events)).days >= 14:
        reasons.append("Последние 14 дней расхода не отмечали. Старая история может быть неактуальна.")
        return None, observed
    reasons.append(f"За {observed} дн. с первого расхода в окне {USAGE_WINDOW} дн. "
                   f"семья использовала {_show(total)} {unit}. Делим на все дни, включая дни без записей.")
    return total, observed


def _product(pid, name, category, lots, events, today, listed):
    """Use one identity per product. Compare cumulative dated stock with
    consumption in earliest-expiry order, not just the earliest lot's date.
    """
    reasons = []
    issues = set()
    by_expiry = defaultdict(Decimal)
    amounts = defaultdict(Decimal)
    if not category:
        issues.add("Проверьте привязку продукта к справочнику.")
    measures = [scale(row["unit"]) for row in [*lots, *events]]
    dimensions = {value[0] for value in measures if value}
    if not all(measures):
        issues.add("Уточните единицу измерения.")
    if len(dimensions) > 1:
        issues.add("У продукта несовместимые единицы измерения. Проверьте партии.")
    compatible = len(dimensions) == 1 and all(measures)
    unit = next(iter(dimensions)) if len(dimensions) == 1 else "неизвестно"
    for lot in lots:
        quantity = lot["remaining"]
        if lot["needs_review"] or not quantity.is_finite() or quantity < 0:
            issues.add("Уточните фактическое количество в кладовой.")
            continue
        if quantity == 0:
            continue
        expiry = lot["best_before"]
        if not expiry:
            issues.add("У части запаса не указан срок годности.")
        elif expiry < today:
            issues.add("Есть просроченная партия. Сверьте остаток, прежде чем покупать.")
        elif compatible:
            by_expiry[expiry] += quantity * scale(lot["unit"])[1]
    if compatible:
        for event in events:
            quantity = event["amount"]
            day = event["day"]
            if quantity.is_finite() and quantity > 0 and 0 <= (today - day).days < USAGE_WINDOW:
                amounts[day] += quantity * scale(event["unit"])[1]
    reasons.extend(sorted(issues))
    total, observed = _usage(amounts, today, unit, reasons) if compatible else (None, 0)
    remaining = None if issues else sum(by_expiry.values(), Decimal(0))
    if remaining is not None:
        reasons.append(f"Учтённый остаток: {_show(remaining)} {unit}. "
                       "Списания уменьшают запас, но не входят в расход семьи.")
    runout = recommendation = None
    if total and remaining is not None:
        # Cross-multiply instead of rounding the daily rate for projections.
        cumulative = Decimal(0)
        for expiry, quantity in sorted(by_expiry.items()):
            cumulative += quantity
            valid_days = (expiry - today).days + 1
            if cumulative * observed > total * valid_days:
                reasons.append("Часть запаса может испортиться раньше, чем её используют. "
                               "Дата окончания по расходу и докупка не рассчитаны.")
                break
        else:
            supply = (remaining * observed / total).to_integral_value(rounding=ROUND_CEILING)
            if supply <= 365:
                runout = today + timedelta(days=int(supply))
                reasons.append(f"При таком расходе хватит примерно на {supply} дн. "
                               "Это не срок годности.")
            else:
                reasons.append("Запаса больше чем на год. Дата на таком горизонте ненадёжна.")
            deficit = HORIZON * total - remaining * observed
            if listed:
                reasons.append("Уже в списке покупок. Повторно не предлагаем.")
            elif deficit > 0:
                shortfall = (deficit / observed).to_integral_value(rounding=ROUND_CEILING)
                reason = (f"На {HORIZON} дн. при расходе {_show(total / observed)} {unit}/день "
                          f"нужно около {_show(total * HORIZON / observed)} {unit}. "
                          f"В наличии {_show(remaining)} {unit}. "
                          f"Недостачу округляем вверх до целых единиц ({unit}).")
                recommendation = dict(product_id=pid, name=name, category=category,
                                      unit=unit, quantity=float(shortfall), reason=reason)
    product = dict(product_id=pid, name=name, unit=unit, usage_days=len(amounts),
                   observed_days=observed, daily_usage=float(total / observed) if total else None,
                   remaining=float(remaining) if remaining is not None else None,
                   runout_date=runout, earliest_expiry=min(by_expiry, default=None),
                   reliability="review" if issues else "ok", reasons=reasons)
    return product, recommendation


def forecast(*, group_id: int, today: date, purchases, lots, usage, catalog,
             purchase_id=None, listed=()):
    """All inputs must come from the same household. Dates are local dates."""
    next_date, reason = _next_purchase(purchases, today)
    stock = defaultdict(list)
    consumed = defaultdict(list)
    for lot in lots:
        stock[lot["id_product"]].append(lot)
    for event in usage:
        if 0 <= (today - event["day"]).days < USAGE_WINDOW:
            consumed[event["id_product"]].append(event)
    products, recommendations = [], []
    for pid in sorted(stock.keys() | consumed.keys()):
        source = (stock[pid] or consumed[pid])[0]
        name, category = catalog.get(pid, (source["product_name"], None))
        product, suggestion = _product(pid, name, category, stock[pid], consumed[pid], today, pid in listed)
        products.append(product)
        if suggestion:
            recommendations.append(suggestion)
    products.sort(key=lambda p: (p["runout_date"] or date.max, p["name"].casefold()))
    cold = next_date is None and not any(p["daily_usage"] is not None for p in products)
    return dict(group_id=group_id, as_of=today, cold_start=cold, horizon_days=HORIZON,
                purchase_id=purchase_id, next_purchase_date=next_date, purchase_reason=reason,
                products=products, recommendations=recommendations)
