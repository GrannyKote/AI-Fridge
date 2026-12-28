"""Сомнительный остаток не используется для приготовления."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0033"
down_revision = "0032"
S = settings.db_schema


def upgrade():
    op.add_column("user_group_product", sa.Column("needs_review", sa.Boolean,
                  nullable=False, server_default=sa.false()), schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".user_group_product WHERE needs_review)')):
        raise RuntimeError("Сначала сверить сомнительные партии")
    op.drop_column("user_group_product", "needs_review", schema=S)
