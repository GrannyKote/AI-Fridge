"""Допуск генераторов только к явно демонстрационной группе."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import UserGroup, UserGroupUser


def require_demo_schema() -> None:
    if not settings.is_demo:
        raise SystemExit("Генерация разрешена только при DB_SCHEMA=diplom_demo")


def locked_group(session: Session, user_id: int) -> UserGroup:
    require_demo_schema()
    groups = session.scalars(
        select(UserGroup)
        .join(UserGroupUser, UserGroupUser.id_user_group == UserGroup.id)
        .where(UserGroupUser.id_user == user_id)
        .with_for_update()
    ).all()
    if len(groups) != 1 or groups[0].data_mode != "demo":
        raise SystemExit("Нужна ровно одна явно отмеченная демо-группа")
    return groups[0]
