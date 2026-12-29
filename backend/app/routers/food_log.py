"""Запись уже подтверждённых позиций. Текст и аудио не принимаются."""
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import re
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from sqlalchemy import select

from ..dependencies import require_group_member
from ..models import (
    FoodLog, Meal, User, UserGroupProduct, UserGroupProductConsumption, UserGroupProductWaste,
    UserGroupUser,
)
from ..services import catalog, food_undo, pantry, servings
from .family import Account, DB, lock_group, no_store

router = APIRouter(prefix="/api/groups/{group_id}/food-log", tags=["food-log"],
                   dependencies=[Depends(require_group_member), Depends(no_store)])
MOSCOW = ZoneInfo("Europe/Moscow")


def _iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Нужна дата в формате ГГГГ-ММ-ДД")
    return value


Day = Annotated[date, BeforeValidator(_iso_date)]
Identifier = Annotated[int, Field(strict=True, gt=0, le=2_147_483_647)]
Quantity = Annotated[float, Field(strict=True, gt=0, le=1e12, allow_inf_nan=False)]


class ProductLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["product"]
    id: Identifier
    amount: Quantity
    expected: Quantity
    unit: str = Field(min_length=1, max_length=32)
    best_before: Day | None


class MealLine(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["meal"]
    id: Identifier
    amount: int = Field(strict=True, gt=0, le=1000)
    version: Identifier


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: UUID
    day: Day
    slot: servings.Slot
    action: Literal["eat", "discard"]
    member_id: Identifier | None = None
    items: list[Annotated[ProductLine | MealLine, Field(discriminator="kind")]] = Field(
        min_length=1, max_length=100)

    @model_validator(mode="after")
    def consistent(self):
        if self.action == "discard" and self.member_id is not None:
            raise ValueError("Для списания не указывайте участника")
        if len({(i.kind, i.id) for i in self.items}) != len(self.items):
            raise ValueError("Объедините повторяющиеся строки")
        return self


def _view(row, actor, today):
    return dict(operation_id=row.operation_id, day=row.day, slot=row.slot, action=row.action,
                member_id=row.member_id, items=row.items,
                can_undo=bool(row.undo_data and row.actor_id == actor and row.day == today))


@router.get("")
def food_history(group_id: int, day: Day, session: DB, actor: Account):
    today = datetime.now(MOSCOW).date()
    rows = session.scalars(select(FoodLog).where(FoodLog.group_id == group_id, FoodLog.day == day,
                                                FoodLog.undone_at.is_(None))
                           .order_by(FoodLog.created_at.desc(), FoodLog.operation_id.desc()))
    return [_view(row, actor, today) for row in rows]


def _check_members(session, group_id, actor, member):
    requested = {actor} if member is None else {actor, member}
    members = set(session.scalars(select(UserGroupUser.id_user).where(
        UserGroupUser.id_user_group == group_id, UserGroupUser.id_user.in_(requested))
        .order_by(UserGroupUser.id).with_for_update(read=True)))
    if actor not in members:
        raise HTTPException(403, "Нет доступа к группе")
    if member is not None and member not in members:
        raise HTTPException(422, "Выберите участника текущей семьи")


def _locked_lots(session, group_id):
    # Сначала блокировка, затем новый запрос остатков: параллельный расход
    # мог завершиться за время ожидания. Порядок тот же, что при готовке.
    locked = set(session.scalars(select(UserGroupProduct.id).where(
        UserGroupProduct.id_user_group == group_id, UserGroupProduct.is_deleted.is_not(True),
        UserGroupProduct.is_over.is_not(True)).order_by(UserGroupProduct.id).with_for_update()))
    groups = {}
    for row in pantry.list_products(session, group_id):
        if row["id"] not in locked:
            raise HTTPException(409, "Кладовая изменилась. Проверьте партии")
        groups.setdefault(pantry._lot_key(row), []).append(row)
    # Как в GET /products, видимый ID представляет всю объединённую партию.
    return {rows[0]["id"]: rows for rows in groups.values()}


def _product(lot, item):
    if not lot or any(row["needs_review"] for row in lot):
        raise HTTPException(409, "Партия недоступна. Сверьте остатки в кладовой")
    first = lot[0]
    available = sum((row["remaining"] for row in lot), Decimal(0))
    if (first["best_before"] != item.best_before or first["unit"] != item.unit
            or float(available) != item.expected or Decimal(str(item.amount)) > available):
        raise HTTPException(409, "Срок, единица или остаток изменились. Проверьте партию")
    return dict(kind="product", id=item.id, name=catalog.capitalized_name(first["product_name"]),
                amount=item.amount, unit=first["unit"])


def _meal(row, item, body, now, actor):
    if not row or row.cancelled or not row.consumption or row.version != item.version:
        raise HTTPException(409, "Блюдо изменилось. Обновите готовые порции")
    stock = row.consumption.get("portions", {})
    if (stock.get("remaining") or 0) < item.amount:
        raise HTTPException(409, "Осталось меньше порций. Проверьте блюдо")
    change = servings.PortionChange(version=item.version, action=body.action,
                                    amount=item.amount, eat_for=body.member_id)
    updated = servings.adjust(stock, change, now, actor)
    event = updated["changes"][-1]
    event["food_log"] = True
    # Это движение готовых порций. Ингредиенты списаны при приготовлении.
    row.consumption = dict(row.consumption, portions=updated)
    row.version += 1
    result = dict(kind="meal", id=item.id, name=row.current["name"], amount=item.amount, unit="порц.")
    if event["grams"] is not None:
        result["grams"] = event["grams"]
    return result, event["best_before"]


def _result(row, response):
    if row.expired:
        response.headers["X-Food-Log-Warning"] = "expired"
    return _view(row, row.actor_id, datetime.now(MOSCOW).date())


def _today(day):
    now = datetime.now(MOSCOW)
    if day != now.date():
        raise HTTPException(409, "Дата изменилась. Подтвердите запись за сегодня по Москве")
    return now


@router.post("")
def record_food(group_id: int, body: Entry, response: Response, session: DB, actor: Account):
    # Сериализуем первое использование ключа и повтор даже для разных процессов.
    lock_group(session, group_id)
    _check_members(session, group_id, actor, body.member_id)
    _today(body.day)
    operation = str(body.operation_id)
    digest = sha256(body.model_dump_json().encode()).hexdigest()
    previous = session.get(FoodLog, (group_id, operation))
    if previous:
        if previous.actor_id != actor or previous.fingerprint != digest:
            raise HTTPException(409, "Ключ записи уже использован. Проверьте журнал питания")
        if previous.undone_at:
            raise HTTPException(409, "Запись уже отменена. Для новой записи используйте новый ключ")
        return _result(previous, response)

    ids = [line.id for line in body.items if line.kind == "meal"]
    meals = {row.id: row for row in session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.id.in_(ids)).order_by(Meal.id).with_for_update())} if ids else {}
    lots = _locked_lots(session, group_id) if len(ids) < len(body.items) else {}
    now = _today(body.day)
    items, writes = [], []
    expired = False
    for line in body.items:
        if line.kind == "product":
            lot = lots.get(line.id)
            items.append(_product(lot, line))
            writes.append((lot, Decimal(str(line.amount))))
            expired |= line.best_before is not None and line.best_before < body.day
        else:
            item, until = _meal(meals.get(line.id), line, body, now, actor)
            items.append(item)
            expired |= bool(until and until < body.day.isoformat())

    actions = []
    if writes:
        model = UserGroupProductConsumption if body.action == "eat" else UserGroupProductWaste
        login = session.get(User, actor).login
        # Старые date_time читаются как локальное время сервера (insights._usage).
        stamp = now.astimezone().replace(tzinfo=None)
        for lot, amount in writes:
            actions.append(pantry.write_locked_lot(session, group_id, lot, amount, model, login, stamp,
                                                   food_log=True))
    undo_data = food_undo.receipt(session, group_id, actions, meals.values(), writes)
    record = FoodLog(group_id=group_id, operation_id=operation, actor_id=actor, fingerprint=digest,
                     day=body.day, created_at=now, action=body.action, slot=body.slot,
                     member_id=body.member_id, items=items, expired=expired, undo_data=undo_data)
    session.add(record)
    session.flush()
    _today(body.day)
    session.commit()
    return _result(record, response)


@router.post("/{operation_id}/undo")
def undo_food(group_id: int, operation_id: UUID, session: DB, actor: Account):
    lock_group(session, group_id)
    _check_members(session, group_id, actor, None)
    row = session.get(FoodLog, (group_id, str(operation_id)), with_for_update=True)
    if not row:
        raise HTTPException(404, "Запись не найдена")
    if row.actor_id != actor:
        raise HTTPException(403, "Отменить запись может только её автор")
    now = _today(row.day)
    if row.undone_at is None:
        food_undo.restore(session, row, now)
        session.flush()
        _today(row.day)
        session.commit()
    return dict(operation_id=row.operation_id, undone=True)
