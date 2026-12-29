"""Сравнение количества в утверждённом списке с поступлениями за период."""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select

from ..models import ListVersion
from .catalog import name_key


def _line(cycle_id, name, unit, planned=None, unplanned=False, replaced=None):
    return dict(cycle_id=cycle_id, name=name, unit=unit, planned=planned,
                actual=Decimal(0), unplanned=unplanned, replaced=replaced)


def _compare(cycle_id, snapshot, purchases):
    rows = []
    by_id = {}
    by_name = defaultdict(list)
    for item in snapshot:
        row = _line(cycle_id, item["name"], item["unit"], float(item["quantity"]))
        rows.append(row)
        by_id[item["id"]] = row
        by_name[name_key(item["name"]), item["unit"]].append(row)

    for line in purchases:
        replaced = line.get("replaced")
        unplanned = bool(line.get("unplanned"))
        row = None
        if not unplanned:
            row = by_id.get(line.get("line"))
            if row is None:
                # При частичной закупке остаток получает новый ID; не гадаем,
                # если в плане несколько одинаково названных строк.
                candidates = by_name[name_key(replaced or line["name"]), line["unit"]]
                if len(candidates) == 1:
                    row = candidates[0]
            if row and (row["unit"] != line["unit"] or
                        (row["actual"] and row["name"] != line["name"])):
                row = None
        if row is None:
            row = _line(cycle_id, line["name"], line["unit"], unplanned=unplanned)
            rows.append(row)
        row.update(name=line["name"], replaced=replaced)
        row["actual"] += Decimal(line["amount"])
    for row in rows:
        row["actual"] = float(row["actual"])
    return rows


def comparison(session, group_id, cycles):
    if not cycles:
        return []
    # Не подменяем начальный план новым утверждением остатка после частичной покупки.
    versions = session.scalars(select(ListVersion).where(
        ListVersion.group_id == group_id, ListVersion.purchase_id.in_(cycles.keys()),
    ).order_by(ListVersion.approved_at.desc(), ListVersion.id.desc()))
    approved = {}
    for version in versions:
        first, _ = cycles[version.purchase_id]
        if version.approved_at <= first:
            approved.setdefault(version.purchase_id, version.items)
    return [row for cycle_id, (_, lines) in reversed(cycles.items())
            for row in _compare(cycle_id, approved.get(cycle_id, []), lines)]
