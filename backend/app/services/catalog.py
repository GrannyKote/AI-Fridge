"""Справочники: продукт и категория заводятся, если их ещё нет."""

import re
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BaseProduct, Product, ProductCategory, ProductVariant
from . import storage


def name_key(name: str) -> str:
    return " ".join(name.split()).lower()


def sql_key(column):
    # В PostgreSQL с локалью C lower не меняет регистр кириллицы.
    letters = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    cleaned = func.trim(func.regexp_replace(column, r"[[:space:]  ]+", " ", "g"))
    return func.lower(func.translate(cleaned, letters, letters.lower()))


def _unique(session, statement, message):
    matches = session.scalars(statement.limit(2)).all()
    if len(matches) > 1:
        raise ValueError(message)
    return matches[0] if matches else None


def capitalized_name(name: str) -> str:
    name = " ".join(name.split())
    return name[:1].upper() + name[1:]


def hierarchy(session: Session, category_id: int | None = None):
    statement = (
        select(BaseProduct, ProductCategory.name, ProductVariant)
        .join(ProductCategory, ProductCategory.id == BaseProduct.id_product_category)
        .outerjoin(ProductVariant, ProductVariant.base_product_id == BaseProduct.id)
        .order_by(BaseProduct.name, ProductVariant.name)
    )
    if category_id is not None:
        statement = statement.where(BaseProduct.id_product_category == category_id)
    bases = {}
    for base, category, variant in session.execute(statement):
        entry = bases.setdefault(base.id, dict(
            id=base.id, name=base.name, category_id=base.id_product_category,
            category=category, variants=[], expires_in=base.expires_in,
        ))
        if variant:
            entry["variants"].append(dict(
                id=variant.id, name=variant.name, fat_percent=variant.fat_percent,
            ))
    return list(bases.values())


def hierarchy_key(name: str) -> str:
    # Разные десятичные разделители только в процентах. Бренд и вид не отбрасываем.
    key = re.sub(r"(?<=\d)\s+%", "%", name_key(name))
    return re.sub(r"(?<=\d)\.(?=\d+%)", ",", key)


def add_entry(session: Session, payload, base_id: int | None = None):
    if base_id is None:
        category_id = payload.category_id
    else:
        base = session.get(BaseProduct, base_id)
        if not base:
            raise ValueError("Базовый продукт не найден")
        category_id = base.id_product_category
    category = session.get(ProductCategory, category_id, with_for_update=True)
    if not category:
        raise ValueError("Категория не найдена")
    name = capitalized_name(payload.name)
    if not name or len(name) > 512:
        raise ValueError("Укажите название длиной до 512 символов")
    for entry in hierarchy(session, category_id):
        if any(hierarchy_key(item["name"]) == hierarchy_key(name)
               for item in [entry, *entry["variants"]]):
            raise ValueError("Такое название уже есть в этой категории")
    if base_id is None:
        record = BaseProduct(name=name, id_product_category=category_id, expires_in=payload.expires_in)
    else:
        record = ProductVariant(name=name, base_product_id=base_id, fat_percent=payload.fat_percent)
    session.add(record)
    session.commit()
    return {"id": record.id}


def classify_new(session: Session, product: Product):
    key = hierarchy_key(product.name)
    matches = []
    for base in hierarchy(session, product.id_product_category):
        if hierarchy_key(base["name"]) == key:
            matches.append((base["id"], None))
        for variant in base["variants"]:
            if hierarchy_key(variant["name"]) == key:
                matches.append((base["id"], variant["id"]))
    if len(matches) == 1:
        product.base_product_id, product.variant_id = matches[0]


def bind_product(session: Session, product_id: int, base_id: int | None, variant_id: int | None):
    product = session.get(Product, product_id, with_for_update=True)
    if product is None:
        raise ValueError("Товар не найден")
    if base_id is not None:
        base = session.get(BaseProduct, base_id)
        if not base or base.id_product_category != product.id_product_category:
            raise ValueError("Базовый продукт не соответствует категории")
    if variant_id is not None:
        variant = session.get(ProductVariant, variant_id)
        if not variant or variant.base_product_id != base_id:
            raise ValueError("Разновидность не относится к базовому продукту")
    product.base_product_id, product.variant_id = base_id, variant_id
    session.commit()


def ensure_product(
    session: Session,
    name: str,
    category_name: str,
    product_id: int | None = None,
    *,
    user_id: int,
) -> tuple[Product, ProductCategory]:
    category_name = " ".join(category_name.split())
    if not category_name or not name_key(name):
        raise ValueError("Укажите название и категорию продукта")
    if product_id is not None:
        product = session.get(Product, product_id)
        if product is None or name_key(product.name) != name_key(name):
            raise ValueError("Выберите продукт заново: название не соответствует ID")
        category = session.get(ProductCategory, product.id_product_category)
        if category is None or name_key(category.name) != name_key(category_name):
            raise ValueError("Категория не соответствует выбранному продукту")
        return product, category

    # Сериализуем создание в пределах категории, включая её первое добавление.
    if session.get_bind().dialect.name == "postgresql":
        session.execute(select(func.pg_advisory_xact_lock(
            func.hashtext("catalog:" + name_key(category_name))
        )))
    category = _unique(
        session, select(ProductCategory).where(sql_key(ProductCategory.name) == name_key(category_name)),
        "Найдено несколько категорий. Выберите конкретный продукт из списка.",
    )
    if category is None:
        category = ProductCategory(name=category_name)
        session.add(category)
        session.flush()

    product = _unique(
        session, select(Product).where(
            Product.id_product_category == category.id, sql_key(Product.name) == name_key(name)
        ), "Найдено несколько продуктов. Выберите конкретную позицию из списка.",
    )
    if product is None:
        product_name = capitalized_name(name)
        product = Product(
            name=product_name,
            id_product_category=category.id,
            id_user_created=user_id,
            datetime_created=datetime.now().astimezone(),
            id_storage_place=storage.place_id_for(session, product_name, category.name),
        )
        classify_new(session, product)
        session.add(product)
        session.flush()

    return product, category
