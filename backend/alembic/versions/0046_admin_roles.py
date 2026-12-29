"""Раздельные полномочия сотрудников и журнал административных действий."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0046"
down_revision = "0045"
S = settings.db_schema
users = sa.table("user", sa.column("is_admin"), sa.column("admin_role"), schema=S)


def upgrade():
    op.add_column("user", sa.Column("admin_role", sa.String(16)), schema=S)
    op.execute(users.update().where(users.c.is_admin.is_(True)).values(admin_role="owner"))
    op.create_check_constraint("ck_user_admin_role", "user",
        "(is_admin IS TRUE AND admin_role IS NOT NULL AND admin_role IN ('owner','support','analyst'))"
        " OR (is_admin IS NOT TRUE AND admin_role IS NULL)", schema=S)
    op.create_table(
        "admin_audit",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_id", sa.Integer, nullable=False),
        sa.Column("actor_role", sa.String(16)),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("object_type", sa.String(24), nullable=False),
        sa.Column("object_id", sa.Integer),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("result", sa.String(12), nullable=False),
        sa.Column("status_code", sa.SmallInteger, nullable=False),
        sa.Column("old_role", sa.String(16)),
        sa.Column("new_role", sa.String(16)),
        schema=S,
    )


def downgrade():
    db = op.get_bind()
    audit = sa.table("admin_audit", sa.column("id"), schema=S)
    if db.scalar(sa.select(audit.c.id).limit(1)) is not None:
        raise RuntimeError("Нельзя удалить непустой журнал административных действий")
    if db.scalar(sa.select(users.c.admin_role).where(users.c.admin_role != "owner").limit(1)):
        raise RuntimeError("Откат расширит права сотрудников до владельца")
    op.drop_table("admin_audit", schema=S)
    op.drop_constraint("ck_user_admin_role", "user", type_="check", schema=S)
    op.drop_column("user", "admin_role", schema=S)
