"""Наполняет кладовую демо-продуктами.

Использование:
    DB_SCHEMA=diplom_demo python seed_demo.py --login demo
"""

import argparse
from datetime import date, timedelta
from decimal import Decimal

from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models import Product, ProductCategory, UnitOfMeasurement, UserGroupProduct
from app.services import demo, storage, users

UNITS = ["шт", "г", "мл"]

# (название, категория, количество, единица, дней до конца срока годности)
DEMO_PRODUCTS = [
    ("Кефир 2.5%", "Молочные", "500", "мл", -3),
    ("Молоко 2.5%", "Молочные", "800", "мл", -1),
    ("Куриное филе", "Мясо и рыба", "300", "г", 1),
    ("Сметана 20%", "Молочные", "150", "г", 2),
    ("Творог 5%", "Молочные", "200", "г", 2),
    ("Фарш говяжий", "Мясо и рыба", "400", "г", 3),
    ("Булочки с кунжутом", "Хлеб и выпечка", "300", "г", 4),
    ("Сыр Гауда", "Молочные", "220", "г", 4),
    ("Хлеб бородинский", "Хлеб и выпечка", "400", "г", 5),
    ("Лосось слабосолёный", "Мясо и рыба", "200", "г", 6),
    ("Йогурт греческий", "Молочные", "480", "г", 8),
    ("Колбаса варёная", "Мясо и рыба", "350", "г", 9),
    ("Яйца С1", "Яйца", "10", "шт", 12),
    ("Перепелиные яйца", "Яйца", "20", "шт", 14),
    ("Масло сливочное", "Молочные", "180", "г", 21),
    ("Кетчуп", "Соусы и специи", "350", "г", 120),
    ("Рис басмати", "Крупы и макароны", "900", "г", 180),
    ("Макароны перья", "Крупы и макароны", "500", "г", 200),
    ("Соус соевый", "Соусы и специи", "250", "мл", 300),
    ("Мука пшеничная", "Крупы и макароны", "2000", "г", 240),
]


def ensure_units(session: Session) -> dict[str, int]:
    existing = {unit.name: unit.id for unit in session.scalars(select(UnitOfMeasurement))}

    for name in UNITS:
        if name not in existing:
            unit = UnitOfMeasurement(name=name)
            session.add(unit)
            session.flush()
            existing[name] = unit.id

    return existing


def ensure_products(session: Session, categories: dict[str, int]) -> dict[str, int]:
    from app.services.catalog import classify_new
    existing = {product.name: product.id for product in session.scalars(select(Product))}

    for name, category, *_ in DEMO_PRODUCTS:
        if name not in existing:
            product = Product(name=name, id_product_category=categories[category])
            classify_new(session, product)
            session.add(product)
            session.flush()
            existing[name] = product.id

    return existing


def main() -> None:
    parser = argparse.ArgumentParser(description="Демо-данные для кладовой")
    parser.add_argument("--login", default="demo")
    args = parser.parse_args()
    demo.require_demo_schema()

    with Session(engine) as session:
        user = users.find_by_login(session, args.login)

        if user is None:
            password = getpass("Пароль нового демо-пользователя: ")
            if not 6 <= len(password) <= 256:
                raise SystemExit("Длина пароля: 6–256 символов")
            user, _ = users.create_with_group(session, args.login, password)
        group = demo.locked_group(session, user.id)
        if session.scalar(select(UserGroupProduct.id).where(
            UserGroupProduct.id_user_group == group.id
        ).limit(1)) is not None:
            raise SystemExit("Группа уже содержит данные. Используйте новую демо-группу.")

        categories = {
            category.name: category.id for category in session.scalars(select(ProductCategory))
        }
        missing = {category for _, category, *_ in DEMO_PRODUCTS} - categories.keys()
        if missing:
            raise SystemExit(f"В product_category нет категорий: {', '.join(sorted(missing))}")

        units = ensure_units(session)
        products = ensure_products(session, categories)

        today = date.today()
        for name, category, quantity, unit, days in DEMO_PRODUCTS:
            session.add(
                UserGroupProduct(
                    id_user_group=group.id,
                    id_product=products[name],
                    product_name=name,
                    id_unit_of_measurement=units[unit],
                    quantity=Decimal(quantity),
                    best_before=today + timedelta(days=days),
                    id_product_category=categories[category],
                    id_storage_place=storage.place_id_for(session, name, category),
                )
            )

        session.commit()
        print(f"Добавлено продуктов: {len(DEMO_PRODUCTS)}")


if __name__ == "__main__":
    main()
