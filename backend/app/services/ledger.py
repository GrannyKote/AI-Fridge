from datetime import datetime, timezone
from sqlalchemy import select
from ..models import StockAction, UnitOfMeasurement, UserGroupProduct


def record(session, group_id, kind, lines, *, cycle_id=None, meal_id=None):
    session.flush()
    for line in lines:
        lot = session.get(UserGroupProduct, line["lot"])
        if lot is None or lot.id_user_group != group_id:
            raise ValueError("Партия недоступна")
        unit = session.get(UnitOfMeasurement, lot.id_unit_of_measurement)
        line.update(name=lot.product_name, unit=unit.name, product=lot.id_product)
    session.add(StockAction(group_id=group_id, kind=kind, lines=lines, cycle_id=cycle_id,
                            meal_id=meal_id, created_at=datetime.now(timezone.utc)))


def history(session, group_id, before):
    stmt = select(StockAction).where(StockAction.group_id == group_id)
    if before is not None:
        stmt = stmt.where(StockAction.id < before)
    return session.scalars(stmt.order_by(StockAction.id.desc()).limit(50)).all()
