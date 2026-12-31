"""Реальная гонка после двух успешных предварительных проверок логина."""
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select
from check_planning_postgres import TestClient, temporary_app


def check():
    with temporary_app() as app:
        from app.database import SessionLocal
        from app.models import CreatedUser, User, UserGroup, UserGroupUser
        from app.services import users

        cfg = Config("alembic.ini")
        command.downgrade(cfg, "0054")
        with SessionLocal.begin() as db:
            db.add_all([User(login=name, password="disabled", is_admin=False)
                        for name in ("Legacy", " legacy ")])
        try:
            command.upgrade(cfg, "0055")
        except RuntimeError as error:
            assert "совпадающие логины" in str(error)
        else:
            raise AssertionError("Не обнаружен конфликт старых логинов")
        with SessionLocal.begin() as db:
            assert set(db.scalars(select(User.login))) == {"Legacy", " legacy "}
            db.query(User).filter(User.login == " legacy ").delete()
        command.upgrade(cfg, "head")

        models = (User, UserGroup, UserGroupUser, CreatedUser)
        def counts():
            with SessionLocal() as db:
                return [db.scalar(select(func.count()).select_from(m)) for m in models]

        original = users.find_by_login
        with TestClient(app) as client:
            def register(name):
                return client.post("/api/auth/register", json={
                    "login": name, "password": secrets.token_urlsafe(16)})

            for names in (("SameName", "SameName"), ("RaceTest", "RACETEST")):
                gate = Barrier(2, timeout=10)
                def synchronized_lookup(db, name):
                    result = original(db, name)
                    assert result is None
                    gate.wait()
                    return result

                before = counts()
                with patch.object(users, "find_by_login", synchronized_lookup), ThreadPoolExecutor(2) as pool:
                    replies = list(pool.map(register, names))
                assert sorted(r.status_code for r in replies) == [201, 409]
                conflict = next(r for r in replies if r.status_code == 409)
                assert conflict.json() == {"detail": "Такой логин уже занят"}
                assert register(names[0].lower()).status_code == 409
                assert counts() == [n + 1 for n in before]
                print("OK:", names, "201 + 409; one user, group, membership and registration")
            assert register("Independent").status_code == 201


if __name__ == "__main__":
    check()
