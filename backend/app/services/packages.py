"""Фактические упаковки. В расходе участвует содержимое, не число упаковок."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..models import Brand, ProductPackage
from . import catalog, units


def _lookup_or_create(session, model, key, **extra):
    query = select(model.id).filter_by(**key)
    existing = session.scalar(query)
    if existing is not None:
        return existing
    if session.get_bind().dialect.name == "postgresql":
        session.execute(insert(model).values(**key, **extra).on_conflict_do_nothing())
        return session.execute(query).scalar_one()
    record = model(**key, **extra)
    session.add(record)
    session.flush()
    return record.id


def brand_id(session, name):
    display = " ".join((name or "").split())
    if not display:
        return None
    return _lookup_or_create(session, Brand, {"name_key": catalog.name_key(display)}, name=display)


def contents(package, unit):
    scale = units.scale(package.unit)
    if not scale:
        raise ValueError("Неизвестная единица фасовки. Укажите массу, объём или штуки.")
    base, factor = scale
    size = package.size * factor
    if base == "шт" and size != size.to_integral_value():
        raise ValueError("В упаковке должно быть целое число штук")
    return base, size, units.convert(size * package.count, base, unit)


def received(session, product_id, unit, payload):
    package = payload.package
    total = Decimal(str(payload.quantity)) if payload.quantity is not None else None
    fields = {}
    if package:
        base, size, calculated = contents(package, unit)
        if total is not None and total != calculated:
            raise ValueError("Общее количество не совпадает с фасовкой и числом упаковок")
        total = calculated
        fields["package_id"] = _lookup_or_create(session, ProductPackage, dict(
            id_product=product_id, kind=package.kind, size=size, unit=base))
        fields["package_count"] = package.count
    fields["brand_id"] = brand_id(session, payload.brand)
    return total, fields
