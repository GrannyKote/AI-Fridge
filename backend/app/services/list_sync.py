"""Ручные изменения списка с повторяемой доставкой, без изменения кладовой."""
from datetime import date, datetime
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ..models import PurchaseEvent, User, UserGroup, UserGroupPurchase, UserGroupPurchaseProduct
from ..schemas import PurchaseCreate
from . import shopping


class ManualChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,48}$")
    actor_id: int = Field(gt=0)
    action: Literal["add", "revise", "remove"]
    purchase_id: int | None = Field(gt=0)
    opening: bool = False
    item_id: int | None = Field(default=None, gt=0)
    quantity: float | None = Field(default=None, gt=0, le=1e9, allow_inf_nan=False)
    product: PurchaseCreate | None = None
    prediction_day: date | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if self.prediction_day is not None and (self.action != "add" or not self.product
                or not self.product.product_id or not 0 < self.product.product_id < 2**31
                or not 0 < self.product.unit_id < 2**31):
            raise ValueError("Для прогноза укажите продукт и единицу измерения")
        if self.action == "add":
            if (not self.product or self.product.meal_source or self.product.purchase_id
                    or self.item_id or self.quantity or not self.product.name.strip()
                    or not self.product.category.strip()):
                raise ValueError("Укажите один ручной товар без привязки к плану")
        elif (self.product or self.opening or not self.item_id
              or (self.action == "revise") != (self.quantity is not None)):
            raise ValueError("Проверьте позицию и количество")
        return self


def snapshot(session, group_id):
    # Создание списка блокирует семью, изменение строк блокирует заголовок.
    # Разделяемые блокировки не мешают второму читателю.
    session.scalar(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update(read=True))
    session.scalar(select(UserGroupPurchase.id).where(
        UserGroupPurchase.id_user_group == group_id,
        UserGroupPurchase.status.in_(shopping.ACTIVE)).with_for_update(read=True))
    return shopping.purchase_state(session, group_id), shopping.list_purchases(session, group_id)


def recent(session, group_id):
    events = session.scalars(select(PurchaseEvent).where(
        PurchaseEvent.household_id == group_id,
        PurchaseEvent.kind.in_(("list_manual", "list_action")), PurchaseEvent.source != "noop",
    ).order_by(PurchaseEvent.id.desc()).limit(10)).all()
    if not events:
        return []
    ids = {int(e.operation_id.split(":")[0]) for e in events}
    users = dict(session.execute(select(User.id, User.login).where(User.id.in_(ids))).all())
    # Старые list_manual хранят только действие. Название для них не угадываем.
    rows = {e.id: int(e.source.partition(":")[2]) for e in events if ":" in e.source}
    line = UserGroupPurchaseProduct
    names = {(cycle, rid): name for cycle, rid, name in session.execute(
        select(line.id_user_group_purchase, line.id, line.product_name).where(
            line.id_user_group == group_id, line.id.in_(rows.values())))} if rows else {}
    return [dict(id=e.id, action=e.source.partition(":")[0], purchase_id=e.cycle_id,
                 at=e.server_time, name=names.get((e.cycle_id, rows.get(e.id))),
                 author=users.get(int(e.operation_id.split(":")[0]))) for e in events]


def apply_change(session, group_id, user_id, change):
    if change.actor_id != user_id:
        raise shopping.OperationConflict("Аккаунт изменился. Вернитесь в исходную учётную запись.")
    shopping._lock_group(session, group_id)
    operation = f"{user_id}:{change.operation_id}"
    # Старые офлайн-операции должны сохранять прежний отпечаток при повторе.
    exclude = {"prediction_day"} if change.prediction_day is None else set()
    digest = sha256(change.model_dump_json(exclude=exclude).encode()).hexdigest()
    prior = session.scalar(select(PurchaseEvent).where(
        PurchaseEvent.household_id == group_id, PurchaseEvent.kind == "list_manual",
        PurchaseEvent.operation_id == operation))
    if prior:
        if prior.fingerprint != digest:
            raise shopping.OperationConflict("Эта операция отправлялась с другими данными.")
        return dict(purchase_id=prior.cycle_id, replay=True)

    purchase = shopping._open_purchase(session, group_id, lock=True)
    if change.opening and not purchase:
        last = shopping.purchase_state(session, group_id)
        if (last.id if last else None) == change.purchase_id:
            purchase = shopping._ensure_open_purchase(session, group_id, datetime.now())
        else:
            raise shopping.OperationConflict("Появилась другая закупка. Сверьте список.")
    elif not purchase or change.opening or purchase.id != change.purchase_id:
        raise shopping.OperationConflict("Закупка закрыта или сменилась. Сверьте список.")

    # Событие и изменение фиксируются в одной транзакции штатным методом
    # списка. При конфликте или ошибке транзакция запроса откатывается.
    pid = purchase.id
    receipt = operation, digest
    if change.action == "add":
        product = change.product.model_copy(update={"purchase_id": pid})
        if change.prediction_day is not None:
            from .predictions import verify_suggestion
            verify_suggestion(session, group_id, change.prediction_day, product)
        shopping.create_purchase(session, group_id, product, user_id, manual=receipt)
    elif change.action == "revise":
        shopping.revise_quantity(session, group_id, change.item_id, user_id, change.quantity, manual=receipt)
    elif not shopping.delete_purchase_product(session, group_id, change.item_id, user_id, manual=receipt):
        raise shopping.OperationConflict("Строка уже изменилась. Сверьте список.")
    # Изменение на то же количество может быть no-op.
    session.commit()
    return dict(purchase_id=pid, replay=False)
