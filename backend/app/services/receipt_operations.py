"""Общий ключ чека для прямого импорта и оформления списка."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import PurchaseEvent


def is_receipt(operation_id: str, *, marked: bool) -> bool:
    # В старых импортах и при сканировании QR признак receipt может отсутствовать.
    return marked or operation_id.startswith("receipt_")


def lock_receipt_key(session: Session, group_id: int, operation_id: str) -> None:
    """Занять пару до конца транзакции, до любых других блокировок."""
    if session.get_bind().dialect.name == "postgresql":
        # Отдельный запрос: после ожидания READ COMMITTED увидит результат конкурента.
        # Коллизия hashtext лишь задержит запрос: историю сверяем по полному ключу.
        session.execute(select(func.pg_advisory_xact_lock(group_id, func.hashtext(operation_id))))


def recorded_purchase(session: Session, group_id: int, operation_id: str) -> PurchaseEvent | None:
    return session.scalar(select(PurchaseEvent).where(
        PurchaseEvent.household_id == group_id,
        PurchaseEvent.operation_id == operation_id,
        PurchaseEvent.kind == "purchase_recorded",
    ))
