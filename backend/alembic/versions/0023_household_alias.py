"""Подтверждённые соответствия внутри домохозяйства."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None
S = settings.db_schema


def upgrade():
    op.create_table(
        "household_alias",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("id_user_group", sa.Integer, sa.ForeignKey(f"{S}.user_group.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name_key", sa.String(512), nullable=False),
        sa.Column("base_product_id", sa.Integer, sa.ForeignKey(f"{S}.base_product.id"), nullable=False),
        sa.Column("variant_id", sa.Integer),
        sa.Column("confirmed_by", sa.Integer, nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["variant_id", "base_product_id"],
                                [f"{S}.product_variant.id", f"{S}.product_variant.base_product_id"]),
        sa.UniqueConstraint("id_user_group", "name_key"),
        sa.CheckConstraint("length(trim(name_key)) > 0"),
        schema=S,
    )


def downgrade():
    op.drop_table("household_alias", schema=S)
