"""Регистрация: один логин независимо от регистра и крайних пробелов."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0055"
down_revision = "0054"
S = settings.db_schema
INDEX = "uq_user_login_normalized"


def upgrade():
    users = sa.table("user", sa.column("login"), schema=S)
    key = sa.func.lower(sa.func.trim(users.c.login))
    duplicates = sa.select(sa.literal(1)).select_from(users).group_by(key).having(sa.func.count() > 1)
    if op.get_bind().scalar(duplicates.limit(1)):
        raise RuntimeError("0055: найдены совпадающие логины. Устраните дубли вручную до миграции.")
    op.create_index(INDEX, "user", [sa.text("lower(trim(login))")], unique=True, schema=S)


def downgrade():
    op.drop_index(INDEX, table_name="user", schema=S)
