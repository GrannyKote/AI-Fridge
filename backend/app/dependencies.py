"""Зависимости FastAPI, общие для роутеров."""

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_session
from .models import User, UserGroup, UserGroupUser
from .services import tokens


def current_user_id(authorization: str = Header(default=""), session: Session = Depends(get_session)) -> int:
    """id пользователя из заголовка `Authorization: Bearer <токен>`."""
    scheme, _, token = authorization.partition(" ")

    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Нужен вход в приложение")

    try:
        uid, version = tokens.read_identity(token.strip())
        if session.scalar(select(User.session_version).where(User.id == uid)) != version:
            raise ValueError("Войдите в приложение заново")
        return uid
    except ValueError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(error)) from error


def require_group_member(
    group_id: int,
    user_id: int = Depends(current_user_id),
    session: Session = Depends(get_session),
) -> None:
    member = session.scalar(
        select(UserGroupUser.id)
        .join(UserGroup, UserGroup.id == UserGroupUser.id_user_group)
        .where(UserGroupUser.id_user == user_id, UserGroupUser.id_user_group == group_id)
        .limit(1)
    )
    if member is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Нет доступа к группе")
