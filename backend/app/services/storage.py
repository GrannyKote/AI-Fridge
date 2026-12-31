"""Подбор места хранения для строки кладовой."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Product, StoragePlace

# Сначала смотрим на конкретный продукт, иначе — на категорию.
BY_NAME = {
    "фарш говяжий": "Морозилка",
    "куриное филе": "Морозилка",
    "сливочное масло": "Холодильник",
    "масло сливочное": "Холодильник",
    "банан": "Корзина для фруктов",
    "бананы": "Корзина для фруктов",
}

BY_CATEGORY = {
    "Молочные": "Холодильник",
    "Молочные продукты": "Холодильник",
    "Замороженные продукты": "Морозилка",
    "Яйца": "Холодильник",
    "Мясо и рыба": "Холодильник",
    "Хлеб и выпечка": "Шкаф",
    "Крупы и макароны": "Бакалея",
    "Соусы и специи": "Специи",
}

DEFAULT_PLACE = "Шкаф"


def named_place(name: str) -> str | None:
    text = " ".join(name.lower().replace("ё", "е").split())
    if text in BY_NAME:
        return BY_NAME[text]
    if re.match(r"^(замороженн[а-я]*|мороженое)( |$)", text):
        return "Морозилка"
    if re.match(r"^(молоко сухое|сухое молоко|мука|сахар|овсяные хлопья|овсянка|гречневая крупа|гречка|рис|макароны|спагетти|пшено)( |$)", text):
        return "Бакалея"
    if re.match(r"^(молоко|кефир|творог|сметана|йогурт|ряженка|сливки|сыр|яйцо|яйца|колбаса|сосиски|рыба|фарш|огурец|огурцы|морковь|зелень|капуста|майонез|курица|индейка|говядина|свинина|лосось)( |$)", text):
        return "Холодильник"
    return None


def _places(session: Session) -> dict[str, int]:
    return {place.name: place.id for place in session.scalars(select(StoragePlace))}


def place_id_for(session: Session, name: str, category: str | None) -> int:
    places = _places(session)
    wanted = named_place(name) or BY_CATEGORY.get(category or "") or DEFAULT_PLACE
    place_id = places.get(wanted) or places.get(DEFAULT_PLACE)

    if place_id is None:
        raise ValueError("В storage_place нет мест хранения")

    return place_id


def default_place_id(
    session: Session,
    *,
    product: Product | None,
    name: str,
    category: str | None,
) -> int:
    """Не наследовать старый резервный шкаф у распознанного продукта."""
    if product is not None and product.id_storage_place is not None:
        place = session.get(StoragePlace, product.id_storage_place)
        if place is not None:
            if place.name == DEFAULT_PLACE and named_place(name):
                return place_id_for(session, name, category)
            return place.id

    return place_id_for(session, name, category)


def resolve_storage_place_id(
    session: Session,
    *,
    product: Product | None,
    name: str,
    category: str | None,
    explicit_id: int | None = None,
) -> int:
    """Явный storage_place_id из запроса или default_place_id."""
    if explicit_id is not None and session.get(StoragePlace, explicit_id) is not None:
        return explicit_id

    return default_place_id(session, product=product, name=name, category=category)
