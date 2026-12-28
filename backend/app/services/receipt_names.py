"""Предпросмотр и явное подтверждение синонимов без записи запасов."""

import re
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..models import BaseProduct, HouseholdAlias, ProductAlias, ProductCategory, ProductVariant, UserGroup
from .catalog import hierarchy, hierarchy_key
from .units import scale


AMOUNT = re.compile(
    r"\s+(?:(?P<count>\d{1,4})\s*[xх×*]\s*)?"
    r"(?P<size>\d{1,6}(?:[.,]\d{1,6})?)\s*(?P<unit>[а-яёa-z]+)\.?$"
)
FAT = re.compile(r"^(.+) (\d{1,3}(?:,\d{1,2})?)%$")


def alias_key(text):
    return re.sub(r"(?<=[а-яёa-z])\.(?= |$)", "", hierarchy_key(text))


def parse_line(text):
    key = alias_key(text)
    match = AMOUNT.search(key)
    if not match or not (measure := scale(match["unit"])):
        return key, None
    count = int(match["count"] or 1)
    size = Decimal(match["size"].replace(",", "."))
    if not count or not size:
        return key, None
    unit, factor = measure
    return key[:match.start()], {
        "count": count, "size": size, "unit": match["unit"],
        "quantity": size * factor * count, "base_unit": unit,
    }


def _validate_target(session, key, payload):
    if not session.get(BaseProduct, payload.base_product_id):
        raise ValueError("Базовый продукт не найден")
    variant = None
    if payload.variant_id is not None:
        variant = session.get(ProductVariant, payload.variant_id)
        if not variant or variant.base_product_id != payload.base_product_id:
            raise ValueError("Разновидность не относится к базовому продукту")
    if fat := FAT.fullmatch(key):
        if not variant or variant.fat_percent != Decimal(fat[2].replace(",", ".")):
            raise ValueError("Процент в названии должен совпадать с жирностью разновидности")


def save_alias(session, payload):
    key, amount = parse_line(payload.name)
    if not key or amount or len(key) > 512:
        raise ValueError("Укажите название без количества и фасовки")
    _validate_target(session, key, payload)
    entry = ProductAlias(name_key=key, base_product_id=payload.base_product_id,
                         variant_id=payload.variant_id)
    session.add(entry)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ValueError("Проверьте связь: такая запись уже существует или недопустима") from exc
    return entry


class AliasConflict(Exception):
    pass


def household_alias(session, group_id, key):
    return session.scalar(select(HouseholdAlias).where(
        HouseholdAlias.id_user_group == group_id, HouseholdAlias.name_key == key,
    ))


def confirm(session, group_id, user_id, payload):
    key, _ = parse_line(payload.text)
    if not key or len(key) > 512 or not any(c.isalpha() for c in key):
        raise ValueError("В строке должно быть название продукта")
    _validate_target(session, key, payload)
    # Блокировка работает и при первом подтверждении, когда строки ещё нет.
    session.execute(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update()).scalar_one()
    old = household_alias(session, group_id, key)
    if old and (old.base_product_id, old.variant_id) == (payload.base_product_id, payload.variant_id):
        return old
    if (old.id if old else None) != payload.expected_id:
        raise AliasConflict("Соответствие изменилось. Разберите строку заново.")
    if old:
        session.delete(old)
        session.flush()
    entry = HouseholdAlias(id_user_group=group_id, name_key=key, confirmed_by=user_id,
                           base_product_id=payload.base_product_id, variant_id=payload.variant_id)
    session.add(entry)
    session.commit()
    return entry


def forget(session, group_id, alias_id):
    session.execute(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update()).scalar_one()
    result = session.execute(delete(HouseholdAlias).where(
        HouseholdAlias.id_user_group == group_id, HouseholdAlias.id == alias_id,
    ))
    session.commit()
    return result.rowcount


def preview(session, text, group_id=None):
    key, amount = parse_line(text)
    saved = household_alias(session, group_id, key) if group_id is not None else None
    if saved:
        base = session.get(BaseProduct, saved.base_product_id)
        category = session.get(ProductCategory, base.id_product_category)
        target = session.get(ProductVariant, saved.variant_id) if saved.variant_id else base
        candidate = dict(name=target.name, category=category.name,
                         base_product_id=base.id, variant_id=saved.variant_id)
        return dict(original=text, normalized=key, amount=amount, candidates=[candidate],
                    status="suggested", household_alias_id=saved.id)
    fat = FAT.fullmatch(key)
    stem = fat[1] if fat else key
    percent = Decimal(fat[2].replace(",", ".")) if fat else None
    aliases = session.scalars(select(ProductAlias).where(ProductAlias.name_key.in_([key, stem])))
    targets = {(a.name_key, a.base_product_id, a.variant_id) for a in aliases}
    candidates = []
    for base in hierarchy(session):
        bid = base["id"]
        base_hit = alias_key(base["name"]) == stem or (stem, bid, None) in targets
        if base_hit and not fat:
            candidates.append(dict(name=base["name"], category=base["category"],
                                   base_product_id=bid, variant_id=None))
        for variant in base["variants"]:
            vid = variant["id"]
            direct = alias_key(variant["name"]) == key or (key, bid, vid) in targets
            # Не выводить лечебные, безлактозные и другие специальные виды из процента.
            standard = (fat and base_hit and variant["fat_percent"] == percent and
                        alias_key(variant["name"]) == alias_key(base["name"]) + " " + fat[2] + "%")
            if direct or standard:
                candidates.append(dict(name=variant["name"], category=base["category"],
                                       base_product_id=bid, variant_id=vid))
    status = "unknown" if not candidates else "suggested" if len(candidates) == 1 else "ambiguous"
    return dict(original=text, normalized=key, amount=amount, candidates=candidates, status=status)
