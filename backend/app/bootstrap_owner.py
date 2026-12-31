"""Однократное создание отдельного владельца через локальную консоль."""
import argparse
from datetime import datetime, timezone
import getpass
import os
from pathlib import Path
import re
import secrets
import sys
import warnings

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from .database import SessionLocal
from .models import AdminAudit, User
from .schemas import LOGIN_PATTERN
from .services import passwords


class Refused(Exception):
    pass


def create_owner(login, *, password=None, activation_file=None):
    if not 3 <= len(login) <= 20 or not re.fullmatch(LOGIN_PATTERN, login):
        raise Refused("Недопустимый логин.")
    if (password is None) == (activation_file is None):
        raise Refused("Выберите один способ активации.")
    if password is not None and not 12 <= len(password.strip()) <= 256:
        raise Refused("Для владельца требуется 12–256 символов.")
    if password is not None and len(password) > 256:
        raise Refused("Слишком длинный пароль.")
    if activation_file is not None:
        folder = activation_file.parent
        if not activation_file.is_absolute() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
            raise Refused("Нужен абсолютный путь в собственном закрытом каталоге (700).")
    written = False
    try:
        with SessionLocal.begin() as db:
            if db.get_bind().dialect.name != "postgresql":
                raise Refused("Требуется PostgreSQL.")
            # Сериализуем первые запуски и регистрацию даже на стенде до 0055.
            table = db.get_bind().dialect.identifier_preparer.format_table(User.__table__)
            db.connection().exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            db.connection().exec_driver_sql(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
            if db.scalar(select(User.id).where(User.admin_role == "owner").limit(1)) is not None:
                raise Refused("Владелец уже существует. Используйте раздел «Доступ».")
            if db.scalar(select(AdminAudit.id).where(
                    AdminAudit.action == "bootstrap_owner", AdminAudit.result == "success").limit(1)) is not None:
                raise Refused("Первичная настройка уже выполнялась.")
            if db.scalar(select(User.id).where(func.lower(func.trim(User.login)) == login.lower())) is not None:
                raise Refused("Логин занят. Существующий аккаунт не изменён.")
            code = secrets.token_urlsafe(32) if activation_file else None
            user = User(login=login, is_admin=True, admin_role="owner",
                        password=passwords.encode(password) if password else "!activation-required",
                        recovery_digest=passwords.recovery_digest(code) if code else None)
            db.add(user)
            db.flush()
            db.add(AdminAudit(created_at=datetime.now(timezone.utc), actor_id=0, actor_role=None,
                              action="bootstrap_owner", object_type="user", object_id=user.id,
                              result="success", reason="initial_setup", status_code=201,
                              old_role=None, new_role="owner"))
            db.flush()
            if code:
                fd = os.open(activation_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                written = True
                with os.fdopen(fd, "w", encoding="ascii") as stream:
                    stream.write(code + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
            return user.id
    except Exception:
        if written:
            activation_file.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--login", required=True)
    parser.add_argument("--activation-file", type=Path, help="Новый файл одноразового кода вместо пароля")
    args = parser.parse_args()
    try:
        if args.activation_file:
            uid = create_owner(args.login, activation_file=args.activation_file)
        else:
            if not sys.stdin.isatty():
                raise Refused("Нужна интерактивная консоль.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("Новый пароль владельца: ")
                if password != getpass.getpass("Повторите пароль: "):
                    raise Refused("Пароли не совпали.")
            uid = create_owner(args.login, password=password)
    except Refused as exc:
        parser.exit(1, f"{exc}\n")
    except (OSError, SQLAlchemyError, EOFError, getpass.GetPassWarning):
        parser.exit(1, "Сбой настройки. Проверьте подключение, миграции, терминал и путь к новому файлу.\n")
    print(f"Создан владелец № {uid}.")


if __name__ == "__main__":
    main()
