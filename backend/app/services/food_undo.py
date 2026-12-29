"""Возврат всех строк подтверждения. Транзакцией и доступом управляет роутер."""
from decimal import Decimal
from hashlib import sha256
import json

from fastapi import HTTPException
from sqlalchemy import select

from ..models import Meal, StockAction, UserGroupProduct, UserGroupProductConsumption, UserGroupProductWaste
from . import pantry


def _conflict():
    raise HTTPException(409, "Партии или порции изменились. Ничего не отменено. Проверьте остатки")


def _state(db, group_id, actions, meals, lot_ids):
    # Для объединённой позиции проверяем и те партии, до которых расход не дошёл.
    # Просмотр напоминаний сам по себе не меняет идентичность или остаток партии.
    lots = []
    if lot_ids:
        fields = ("id", "id_product", "product_name", "brand", "package_id", "package_count",
                  "id_product_category", "id_unit_of_measurement", "unit", "id_storage_place",
                  "best_before", "quantity", "price", "remaining", "needs_review", "is_deleted", "is_over")
        rows = db.execute(pantry._products_statement().where(
            UserGroupProduct.id_user_group == group_id, UserGroupProduct.id.in_(lot_ids)
        ).order_by(UserGroupProduct.id)).mappings()
        lots = [[row[key] for key in fields] for row in rows]
        if len(lots) != len(lot_ids):
            _conflict()
    data = [lots, [(action.id, action.kind, action.lines) for action in actions],
            [(meal.id, meal.version, meal.cancelled, meal.consumption) for meal in meals]]
    return sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def receipt(db, group_id, actions, meals, writes):
    db.flush()
    actions = sorted(actions, key=lambda row: row.id)
    meals = sorted(meals, key=lambda row: row.id)
    lot_ids = sorted({row["id"] for lot, _ in writes for row in lot})
    return dict(actions=[a.id for a in actions], meals=[m.id for m in meals], lots=lot_ids,
                state=_state(db, group_id, actions, meals, lot_ids))


def _restore_stock(db, record, actions, now):
    kind = "consumption" if record.action == "eat" else "waste"
    model = UserGroupProductConsumption if record.action == "eat" else UserGroupProductWaste
    lines = {}
    for action in actions:
        if action.undone_at or action.kind != kind or not action.lines:
            _conflict()
        for line in action.lines:
            if not line.get("food_log") or line["id"] in lines:
                _conflict()
            lines[line["id"]] = line
    entries = db.scalars(select(model).where(
        model.id.in_(lines), model.id_user_group_product.in_(record.undo_data["lots"])
    ).order_by(model.id).with_for_update()).all()
    if len(entries) != len(lines):
        _conflict()
    for entry in entries:
        line = lines[entry.id]
        if (entry.undone_at or entry.id_user_group_product != line["lot"]
                or entry.quantity != Decimal(line["amount"])):
            _conflict()
        entry.undone_at = now
    for action in actions:
        action.undone_at = now
    db.flush()
    for entry in entries:
        pantry._update_flags(db, entry.id_user_group_product)


def _restore_meal(meal, record):
    stock = meal.consumption["portions"]
    last = stock["changes"][-1]
    if (not last.get("food_log") or last["action"] != record.action
            or last["user_id"] != record.actor_id or last.get("eat_for") != record.member_id):
        _conflict()
    # Удаляем только собственную последнюю отметку. Старые изменения, исходный
    # расход ингредиентов, план и распределение порций остаются прежними.
    restored = dict(stock, changes=stock["changes"][:-1], remaining=stock["remaining"] + last["amount"])
    if last["grams"] is not None:
        restored["remaining_g"] += last["grams"]
    meal.consumption = dict(meal.consumption, portions=restored)
    meal.version += 1


def restore(db, record, now):
    data = record.undo_data
    if not data:
        raise HTTPException(409, "Для старой записи недоступна безопасная отмена")
    group_id = record.group_id
    # Как в ledger.undo: движения → блюда → партии. Учитываем полностью
    # израсходованные партии, которых уже нет в обычной выдаче кладовой.
    actions = db.scalars(select(StockAction).where(
        StockAction.group_id == group_id, StockAction.id.in_(data["actions"])
    ).order_by(StockAction.id).with_for_update()).all()
    meals = db.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.id.in_(data["meals"])
    ).order_by(Meal.id).with_for_update()).all()
    if data["lots"]:
        db.execute(select(UserGroupProduct.id).where(
            UserGroupProduct.id_user_group == group_id, UserGroupProduct.id.in_(data["lots"])
        ).order_by(UserGroupProduct.id).with_for_update()).all()
    if _state(db, group_id, actions, meals, data["lots"]) != data["state"]:
        _conflict()
    if actions:
        _restore_stock(db, record, actions, now)
    for meal in meals:
        _restore_meal(meal, record)
    record.undone_at = now
