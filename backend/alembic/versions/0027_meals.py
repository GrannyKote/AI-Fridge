"""Семейный план блюд."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0027"
down_revision = "0026"
S = settings.db_schema


def upgrade():
    op.create_table("meal",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), nullable=False),
        sa.Column("planned_at", sa.DateTime, nullable=False),
        sa.Column("original", sa.JSON, nullable=False),
        sa.Column("current", sa.JSON, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("cancelled", sa.Boolean, nullable=False), schema=S)
    op.create_index("ix_meal_period", "meal", ["group_id", "planned_at"], schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".meal)')):
        raise RuntimeError("Нельзя удалить непустой план блюд")
    op.drop_table("meal", schema=S)
