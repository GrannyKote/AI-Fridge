"""Ориентир для проверки партии, не подтверждение её пригодности."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..models import BaseProduct


def today():
    return datetime.now(ZoneInfo("Europe/Moscow")).date()


def estimate(session, product, name, confirmed, purchased_at=None):
    if confirmed is not None:
        return None
    start = purchased_at or today()
    if start > today():
        raise ValueError("Дата покупки не может быть в будущем")
    days = product.expires_in if product else None
    if days is None and product and product.base_product_id:
        base = session.get(BaseProduct, product.base_product_id)
        days = base.expires_in if base else None
    if days is None:
        # Старые позиции «По рецепту» могли остаться без связи с базой.
        key = " ".join(name.casefold().split())
        days = {"молоко": 3, "кефир": 3, "сметана": 5, "творог": 2,
                "рис": 90, "яйца": 14, "овсяные хлопья": 60, "банан": 3}.get(key)
    return start + timedelta(days=days) if days is not None and 0 <= days <= 3650 else None
