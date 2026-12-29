"""Хеши паролей, резервный код, версия входа, роли редактора и оператора."""
import hashlib
import secrets

from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0047"
down_revision = "0046"
S = settings.db_schema
users = sa.table("user", sa.column("id"), sa.column("password"), schema=S)


def upgrade():
    db = op.get_bind()
    op.add_column("user", sa.Column("session_version", sa.Integer, nullable=False, server_default="1"), schema=S)
    op.add_column("user", sa.Column("recovery_digest", sa.String(64)), schema=S)
    op.drop_constraint("ck_user_admin_role", "user", type_="check", schema=S)
    op.create_check_constraint("ck_user_admin_role", "user",
        "(is_admin IS TRUE AND admin_role IS NOT NULL AND "
        "admin_role IN ('owner','support','analyst','editor','operator'))"
        " OR (is_admin IS NOT TRUE AND admin_role IS NULL)", schema=S)
    # До 0047 формат был единым для всех. Не угадываем формат по префиксу пароля.
    cursor = None
    while True:
        query = sa.select(users.c.id, users.c.password).order_by(users.c.id).limit(100)
        if cursor is not None:
            query = query.where(users.c.id > cursor)
        rows = db.execute(query).all()
        if not rows:
            break
        for uid, value in rows:
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 600_000)
            encoded = f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"
            db.execute(users.update().where(users.c.id == uid).values(password=encoded))
        cursor = rows[-1].id


def downgrade():
    if op.get_bind().scalar(sa.select(users.c.id).limit(1)) is not None:
        raise RuntimeError("Откат невозможен: нельзя восстановить открытые пароли. Используйте согласованный снимок.")
    op.drop_constraint("ck_user_admin_role", "user", type_="check", schema=S)
    op.create_check_constraint("ck_user_admin_role", "user",
        "(is_admin IS TRUE AND admin_role IS NOT NULL AND admin_role IN ('owner','support','analyst'))"
        " OR (is_admin IS NOT TRUE AND admin_role IS NULL)", schema=S)
    op.drop_column("user", "recovery_digest", schema=S)
    op.drop_column("user", "session_version", schema=S)
