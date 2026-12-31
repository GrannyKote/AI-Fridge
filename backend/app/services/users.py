from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from . import access, passwords
from ..models import LOGIN_INDEX, CreatedUser, LoginAttempt, User, UserGroup, UserGroupUser


class LoginTaken(Exception):
    pass


def _clip(value: str, max_len: int) -> str:
    text = value or ""
    return text if len(text) <= max_len else text[:max_len]


def find_by_login(session: Session, login: str) -> User | None:
    statement = select(User).where(func.lower(func.trim(User.login)) == login.strip().lower())
    return session.scalars(statement).first()


def list_groups(session: Session, user_id: int) -> list[UserGroup]:
    statement = (
        select(UserGroup)
        .join(UserGroupUser, UserGroupUser.id_user_group == UserGroup.id)
        .where(UserGroupUser.id_user == user_id)
        .order_by(UserGroup.id)
    )
    return list(session.scalars(statement))


def create_with_group(
    session: Session,
    login: str,
    password: str,
    *,
    user_agent: str = "",
    ip: str = "",
) -> tuple[User, UserGroup]:
    """Создаёт пользователя и сразу его личную группу — одной транзакцией."""
    user = User(login=login.strip(), password=passwords.encode(password), is_admin=False)
    session.add(user)
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        if (getattr(error.orig, "sqlstate", None) == "23505"
                and getattr(getattr(error.orig, "diag", None), "constraint_name", None) == LOGIN_INDEX):
            raise LoginTaken from error
        raise

    group = UserGroup(
        name=settings.default_group_name,
        data_mode="demo" if settings.is_demo else "real",
    )
    session.add(group)
    session.flush()

    session.add(UserGroupUser(id_user=user.id, id_user_group=group.id))
    access.start(session, [group])
    now = datetime.now().astimezone()
    session.add(
        CreatedUser(
            login=user.login,
            date_time=now,
            user_agent=_clip(user_agent, 512),
            ip=_clip(ip, 256),
        )
    )
    session.commit()

    return user, group


def list_for_admin(session: Session, *, user_id: int | None = None, q: str = "",
                   limit: int = 50, offset: int = 0) -> list[dict]:
    registration = (
        select(
            func.lower(CreatedUser.login).label("login_key"),
            func.min(CreatedUser.date_time).label("datetime_registered"),
        )
        .group_by(func.lower(CreatedUser.login))
        .subquery()
    )
    statement = (
        select(User.id, User.login, User.admin_role, registration.c.datetime_registered)
        .outerjoin(registration, func.lower(User.login) == registration.c.login_key)
        .order_by(User.login.asc(), User.id)
    )
    if user_id is not None:
        statement = statement.where(User.id == user_id)
    key = q.strip().lower()
    if key:
        condition = func.lower(User.login).contains(key, autoescape=True)
        if key.isascii() and key.isdigit() and int(key) <= 2147483647:
            condition = or_(condition, User.id == int(key))
            statement = statement.order_by(None).order_by((User.id == int(key)).desc(), User.login, User.id)
        statement = statement.where(condition)
    rows = session.execute(statement.limit(limit).offset(offset)).all()
    return [
        {
            "id": row.id,
            "login": row.login,
            "admin_role": row.admin_role,
            "datetime_registered": row.datetime_registered,
        }
        for row in rows
    ]


def record_login_attempt(
    session: Session,
    login: str,
    *,
    is_success: bool,
    user_agent: str = "",
    ip: str = "",
) -> None:
    session.add(
        LoginAttempt(
            login=login.strip(),
            date_time=datetime.now().astimezone().timetz(),
            user_agent=_clip(user_agent, 512),
            ip=_clip(ip, 256),
            is_success=is_success,
        )
    )
    session.commit()
