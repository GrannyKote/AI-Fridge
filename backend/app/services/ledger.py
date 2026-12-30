from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select
from ..models import (Meal, StockAction, UnitOfMeasurement, UserGroupProduct,
                      UserGroupProductConsumption, UserGroupProductWaste)


def record(session, group_id, kind, lines, *, cycle_id=None, meal_id=None):
    session.flush()
    for line in lines:
        lot = session.get(UserGroupProduct, line["lot"])
        if lot is None or lot.id_user_group != group_id:
            raise ValueError("Партия недоступна")
        unit = session.get(UnitOfMeasurement, lot.id_unit_of_measurement)
        line.update(name=lot.product_name, unit=unit.name, product=lot.id_product)
    action = StockAction(group_id=group_id, kind=kind, lines=lines, cycle_id=cycle_id,
                         meal_id=meal_id, created_at=datetime.now(timezone.utc))
    session.add(action)
    return action


def history(session, group_id, before):
    stmt = select(StockAction).where(StockAction.group_id == group_id)
    if before is not None:
        stmt = stmt.where(StockAction.id < before)
    return session.scalars(stmt.order_by(StockAction.id.desc()).limit(50)).all()


def undo(session, group_id, action_id):
    from .pantry import _total_of, _update_flags
    action = session.scalar(select(StockAction).where(
        StockAction.id == action_id, StockAction.group_id == group_id).with_for_update())
    if not action:
        return None
    if action.undone_at:
        raise ValueError("Эта операция уже отменена")
    if any(line.get("food_log") for line in action.lines):
        raise ValueError("Нельзя отдельно отменить расход. Отмените запись целиком в журнале питания")
    if action.kind not in {"manual", "purchase", "consumption", "waste", "meal"}:
        raise ValueError("Для этой записи нужна новая сверка")
    now = datetime.now(timezone.utc)
    if action.kind == "meal":
        meal = session.scalar(select(Meal).where(
            Meal.id == action.meal_id, Meal.group_id == group_id).with_for_update())
        def identities(records):
            return [(r["id"], r["lot"], Decimal(r["amount"])) for r in records]
        if (not meal or not meal.consumption or
                identities(meal.consumption["records"]) != identities(action.lines)):
            raise ValueError("Расход блюда изменился")
        if any(event.get("food_log") for event in meal.consumption.get("portions", {}).get("changes", [])):
            raise ValueError("Порции уже отмечены в журнале питания. Отменить приготовление нельзя")
        meal.consumption = None
        meal.version += 1
    ids = [line["lot"] for line in action.lines]
    lots = {lot.id:lot for lot in session.scalars(select(UserGroupProduct).where(
        UserGroupProduct.id.in_(ids), UserGroupProduct.id_user_group == group_id,
        UserGroupProduct.is_deleted.is_not(True)).order_by(UserGroupProduct.id).with_for_update())}
    for line in action.lines:
        lot = lots.get(line["lot"])
        if (not lot or lot.id_product != line["product"] or
                session.get(UnitOfMeasurement, lot.id_unit_of_measurement).name != line["unit"]):
            raise ValueError("Партия удалена или изменена. Проверьте кладовую")
        if action.kind in {"manual", "purchase"}:
            if line.get("receipt") and (
                    lot.needs_review or lot.product_name != line["name"]
                    or lot.id_storage_place != line["place"]
                    or (lot.best_before.isoformat() if lot.best_before else None) != line["expiry"]
                    or lot.price != (None if line["price"] is None else Decimal(str(line["price"])))):
                raise ValueError("Партия из чека изменилась. Проверьте кладовую")
            if (_total_of(session, UserGroupProductConsumption, lot.id) or
                    _total_of(session, UserGroupProductWaste, lot.id)):
                raise ValueError("Сначала отмените расход или списание этой партии")
            if lot.quantity != Decimal(line["amount"]):
                raise ValueError("Количество изменилось. Проверьте остаток")
            lot.is_deleted = True
        else:
            model = UserGroupProductWaste if action.kind == "waste" else UserGroupProductConsumption
            entry = session.get(model, line["id"])
            if (not entry or entry.undone_at or entry.id_user_group_product != lot.id
                    or entry.quantity != Decimal(line["amount"])):
                raise ValueError("Расход изменился. Обновите историю")
            entry.undone_at = now
            session.flush()
            _update_flags(session, lot.id)
    action.undone_at = now
    session.commit()
    return action
