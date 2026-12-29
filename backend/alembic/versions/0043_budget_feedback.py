"""Месячный лимит семьи и личная обратная связь по продуктам."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0043"
down_revision = "0042"
S = settings.db_schema


def group_key():
    return sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), primary_key=True)


def upgrade():
    op.create_table(
        "monthly_budget", group_key(),
        sa.Column("month", sa.Date, primary_key=True),
        sa.Column("amount_kopecks", sa.BigInteger, nullable=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.CheckConstraint("EXTRACT(DAY FROM month) = 1"),
        sa.CheckConstraint("version > 0"),
        sa.CheckConstraint("amount_kopecks BETWEEN 1 AND 99999999999"),
        schema=S,
    )
    op.create_table(
        "prediction_feedback", group_key(),
        sa.Column("user_id", sa.Integer, sa.ForeignKey(f"{S}.user.id"), primary_key=True),
        sa.Column("product_id", sa.Integer, sa.ForeignKey(f"{S}.product.id"), primary_key=True),
        sa.Column("rating", sa.String(16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("rating IN ('useful', 'unneeded', 'wrong_stock')"),
        schema=S,
    )


def downgrade():
    for name in ("prediction_feedback", "monthly_budget"):
        table = sa.table(name, sa.column("group_id"), schema=S)
        if op.get_bind().scalar(sa.select(table.c.group_id).limit(1)) is not None:
            raise RuntimeError("Откат 0043 удалит бюджеты или оценки рекомендаций")
        op.drop_table(name, schema=S)
