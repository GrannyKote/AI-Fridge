"""Подтверждённые приёмы пищи и списания семьи, без исходных фраз."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0051"
down_revision = "0050"
S = settings.db_schema


def upgrade():
    op.create_table(
        "food_log",
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), primary_key=True),
        sa.Column("operation_id", sa.String(36), primary_key=True),
        sa.Column("actor_id", sa.Integer, sa.ForeignKey(f"{S}.user.id"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day", sa.Date, nullable=False),
        sa.Column("slot", sa.String(16), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("member_id", sa.Integer, sa.ForeignKey(f"{S}.user.id")),
        sa.Column("items", sa.JSON, nullable=False),
        sa.Column("expired", sa.Boolean, nullable=False),
        sa.CheckConstraint("action = 'eat' OR (action = 'discard' AND member_id IS NULL)"),
        sa.CheckConstraint("slot IN ('Завтрак','Обед','Ужин','Перекус','Любое время')"),
        schema=S,
    )
    op.create_index("ix_food_log_day", "food_log", ["group_id", "day", "created_at"], schema=S)


def downgrade():
    records = sa.table("food_log", sa.column("group_id"), schema=S)
    if op.get_bind().scalar(sa.select(records.c.group_id).limit(1)) is not None:
        raise RuntimeError("Нельзя удалить непустой журнал питания и ключи повторной отправки")
    op.drop_table("food_log", schema=S)
