"""Тестовая кладовая и история для нового пользователя."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Product, ProductCategory, StoragePlace, UnitOfMeasurement,
    UserGroupProduct, UserGroupProductConsumption,
)
from . import storage


# Название, категория, количество, единица, дней до окончания срока.
PRODUCTS = (
    ("Молоко 2.5%", "Молочные", "1000", "мл", 7),
    ("Кефир 2.5%", "Молочные", "500", "мл", 5),
    ("Сметана 20%", "Молочные", "300", "г", 10),
    ("Творог 5%", "Молочные", "200", "г", 3),
    ("Сыр Гауда", "Молочные", "220", "г", 14),
    ("Масло сливочное", "Молочные", "180", "г", 30),
    ("Куриное филе", "Мясо и рыба", "700", "г", 30),
    ("Фарш говяжий", "Мясо и рыба", "500", "г", 30),
    ("Яйца С1", "Яйца", "10", "шт", 21),
    ("Хлеб бородинский", "Хлеб и выпечка", "400", "г", 2),
    ("Йогурт греческий", "Молочные", "480", "г", 8),
    ("Рис басмати", "Крупы и макароны", "900", "г", 180),
    ("Гречка ядрица", "Крупы и макароны", "800", "г", 180),
    ("Макароны перья", "Крупы и макароны", "500", "г", 200),
    ("Кетчуп", "Соусы и специи", "350", "г", 120),
)


def _references(session: Session, model, names) -> dict:
    existing = {row.name: row for row in session.scalars(select(model).order_by(model.id))}
    for name in sorted(set(names)):
        if name not in existing:
            row = model(name=name)
            session.add(row)
            existing[name] = row
    session.flush()
    return existing


def populate(session: Session, group_id: int) -> None:
    """Вызывается один раз при регистрации; транзакцией управляет вызывающий код."""
    now = datetime.now()
    categories = _references(session, ProductCategory, (p[1] for p in PRODUCTS))
    units = _references(session, UnitOfMeasurement, (p[3] for p in PRODUCTS))
    _references(
        session, StoragePlace,
        (*storage.BY_NAME.values(), *storage.BY_CATEGORY.values(), storage.DEFAULT_PLACE),
    )
    products = {
        row.name.casefold(): row
        for row in session.scalars(select(Product).order_by(Product.id.desc()))
    }

    for index, (name, category, amount, unit, days) in enumerate(PRODUCTS):
        category_id = categories[category].id
        place_id = storage.place_id_for(session, name, category)
        product = products.get(name.casefold())
        if product is None:
            product = Product(
                name=name, id_product_category=category_id,
                id_storage_place=place_id, id_unit_of_measurement=units[unit].id,
                quantity=Decimal(amount), expires_in=days,
                first_reminder_days=3, second_reminder_days=1,
            )
            session.add(product)
            session.flush()
            products[name.casefold()] = product

        fields = dict(
            id_user_group=group_id, id_product=product.id, product_name=name,
            id_product_category=category_id, id_unit_of_measurement=units[unit].id,
            id_storage_place=place_id, quantity=Decimal(amount), is_deleted=False,
            is_wasted=False,
        )
        session.add(UserGroupProduct(
            **fields, best_before=now.date() + timedelta(days=days),
            is_consumed=False, is_over=False,
        ))

        # Отдельные законченные упаковки не меняют остатки в новой кладовой.
        for days_ago in (0, 3, 10, 24, 45, 70, 88):
            finished = now - timedelta(days=days_ago, hours=1 + index)
            item = UserGroupProduct(
                **fields, best_before=finished.date(), is_consumed=True, is_over=True,
            )
            session.add(item)
            session.flush()
            session.add(UserGroupProductConsumption(
                id_user_group_product=item.id, quantity=Decimal(amount),
                date_time=finished,
            ))
