"""Household-scoped, read-only inputs to the consumption baseline."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (Product, ProductCategory, UnitOfMeasurement, UserGroupProduct,
                      UserGroupProductConsumption, UserGroupPurchase, UserGroupPurchaseProduct)
from . import pantry, shopping
from .insights import MOSCOW
from .predictions_baseline import PURCHASE_WINDOW, USAGE_WINDOW, forecast


def verify_suggestion(session, group_id, day, product):
    """Вызывается после блокировки семьи и текущего заголовка, до записи строки."""
    conflict = shopping.OperationConflict("Предложение изменилось. Обновите прогноз и сверьте список.")
    if day != datetime.now(MOSCOW).date():
        raise conflict
    lot = UserGroupProduct
    session.scalars(select(lot.id).where(
        lot.id_user_group == group_id, lot.id_product == product.product_id,
        lot.is_deleted.is_not(True)
    ).order_by(lot.id).with_for_update()).all()
    item = UserGroupPurchaseProduct
    names = session.scalars(select(item.product_name).where(
        item.id_user_group == group_id, item.id_user_group_purchase == product.purchase_id,
        item.is_deleted.is_not(True), item.is_purchased.is_not(True),
    ))
    if any(" ".join(name.casefold().split()) == " ".join(product.name.casefold().split()) for name in names):
        raise conflict
    unit = session.get(UnitOfMeasurement, product.unit_id)
    suggestions = predictions(session, group_id, day)["recommendations"]
    if not unit or not any(
        row["product_id"] == product.product_id and row["unit"] == unit.name
        and row["quantity"] == product.quantity and row["name"] == product.name
        and row["category"] == product.category for row in suggestions
    ):
        raise conflict


def predictions(session: Session, group_id: int, today: date):
    # As in insights._usage, these naive columns contain the server's local
    # wall time. Convert window boundaries before the query and dates after it.
    def boundary(offset):
        midnight = datetime.combine(today + timedelta(days=offset), time.min, MOSCOW)
        return midnight.astimezone().replace(tzinfo=None)

    end = boundary(1)
    cycle = UserGroupPurchase
    purchased = session.scalars(select(cycle.actual_date).where(
        cycle.id_user_group == group_id,
        cycle.status == "completed",
        cycle.actual_date >= boundary(1 - PURCHASE_WINDOW),
        cycle.actual_date < end,
    ))
    purchase_days = {value.astimezone(MOSCOW).date() for value in purchased}

    lot, event = UserGroupProduct, UserGroupProductConsumption
    unit = UnitOfMeasurement
    # Retain consumption of exhausted lots. A waste entry is never consumption.
    rows = session.execute(select(
        lot.id_product, lot.product_name, event.date_time, unit.name.label("unit"),
        event.quantity.label("amount"),
    ).select_from(event).join(lot, lot.id == event.id_user_group_product)
        .outerjoin(unit, unit.id == lot.id_unit_of_measurement).where(
            lot.id_user_group == group_id, lot.is_deleted.is_not(True),
            event.undone_at.is_(None), event.quantity > 0,
            event.date_time >= boundary(1 - USAGE_WINDOW), event.date_time < end,
        )).mappings()
    usage = [dict(row, day=row["date_time"].astimezone(MOSCOW).date()) for row in rows]
    lots = pantry.list_products(session, group_id)
    product_ids = {row["id_product"] for rows in (usage, lots) for row in rows}
    # Only catalog entries linked to this family's rows can be recommended.
    catalog = {pid: (name, category) for pid, name, category in session.execute(
        select(Product.id, Product.name, ProductCategory.name)
        .join(ProductCategory, ProductCategory.id == Product.id_product_category)
        .where(Product.id.in_(product_ids))
    )}
    current = shopping._open_purchase(session, group_id)
    listed = set()
    if current:
        item = UserGroupPurchaseProduct
        listed = set(session.scalars(select(item.id_product).where(
            item.id_user_group == group_id, item.id_user_group_purchase == current.id,
            item.is_deleted.is_not(True), item.is_purchased.is_not(True),
        )))
    return forecast(group_id=group_id, today=today, purchases=purchase_days,
                    lots=lots, usage=usage, catalog=catalog,
                    purchase_id=current.id if current else None, listed=listed)
