"""Единая политика доступа и запись результата до отправки ответа."""
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_session
from .dependencies import current_user_id
from .models import AdminAudit, User

# Имя обработчика -> тип объекта, ключ пути, дополнительная роль.
# Даже у владельца нет доступа к операциям, отсутствующим в списке.
POLICY = {
    "list_users": ("user", None, None),
    "change_role": ("user", "user_id", None),
    "update_user_password": ("user", "user_id", None),
    "list_audit": ("audit", None, None),
    "list_feedback": ("feedback", None, "support"),
    "get_feedback": ("feedback", "feedback_id", "support"),
    "get_feedback_item": ("attachment", "item_id", "support"),
    "reply_to_feedback": ("feedback", "feedback_id", "support"),
    "aggregates": ("pilot", None, "analyst"),
    "create_news": ("news", None, None),
    "list_news": ("news", None, None),
    "get_news": ("news", "news_id", None),
    "list_news_viewers": ("news", "news_id", None),
    "update_news": ("news", "news_id", None),
    "delete_news": ("news", "news_id", None),
    "create_base": ("base", None, None),
    "create_variant": ("variant", None, None),
    "set_classification": ("product", "product_id", None),
    "aliases": ("alias", None, None),
    "add_alias": ("alias", None, None),
    "delete_alias": ("alias", "alias_id", None),
}


def created(db: Session, item):
    db.info["audit"].object_id = item["id"] if isinstance(item, dict) else item.id
    return item


def admin_session(request: Request, response: Response, actor_id: int = Depends(current_user_id),
                  outer: Session = Depends(get_session)) -> Iterator[Session]:
    response.headers["Cache-Control"] = "no-store"
    action = request.scope["endpoint"].__name__
    kind, key, extra = POLICY.get(action, ("unknown", None, None))
    raw = request.path_params.get(key, "")
    target = int(raw) if len(raw) <= 10 and raw.isascii() and raw.isdigit() else None
    if target is not None and target > 2147483647:
        target = None
    # Блокируем обе строки в порядке ID: два владельца не могут одновременно
    # понизить друг друга. Обычные чтения используют совместимую блокировку.
    changing = action == "change_role"
    ids = [actor_id, target] if changing and target else [actor_id]
    rows = outer.execute(select(User.id, User.is_admin, User.admin_role)
                         .where(User.id.in_(ids)).order_by(User.id)
                         .with_for_update(read=not changing))
    roles = {row.id: row.admin_role for row in rows if row.is_admin}
    role = roles.get(actor_id)
    event = AdminAudit(created_at=datetime.now(timezone.utc), actor_id=actor_id,
                       actor_role=role, action=action, object_type=kind, object_id=target,
                       result="success", reason="work", status_code=request.scope["route"].status_code or 200)
    try:
        if action not in POLICY or not role or role not in ("owner", extra):
            raise HTTPException(403, "Нет прав на это действие")
        if key and target is None:
            raise HTTPException(422, "Некорректный идентификатор")
        # Существующие сервисы могут вызвать commit(). Он завершает только
        # SAVEPOINT, а изменения и событие фиксируются одной внешней транзакцией.
        with Session(bind=outer.connection(), join_transaction_mode="create_savepoint",
                     autoflush=False, expire_on_commit=False, info={"audit": event}) as work:
            yield work
            work.commit()
    except Exception as exc:
        outer.rollback()
        code = 422 if isinstance(exc, RequestValidationError) else (
            exc.status_code if isinstance(exc, HTTPException) else 500)
        event.status_code = code
        event.result = "denied" if code == 403 else "error"
        event.reason = "access_denied" if code == 403 else "request_failed"
        outer.add(event)
        outer.commit()
        raise
    outer.add(event)
    outer.commit()


admin_guard = Depends(admin_session, scope="function")
AdminDB = Annotated[Session, admin_guard]
