"""Журнал операций кладовой и отметки отмены."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0032"
down_revision = "0031"
S = settings.db_schema
TABLES = ("user_group_product_consumption", "user_group_product_waste")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("undone_at", sa.DateTime(timezone=True)), schema=S)
    op.create_table("stock_action",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("group_id", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cycle_id", sa.Integer),
        sa.Column("meal_id", sa.Integer),
        sa.Column("lines", sa.JSON, nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)), schema=S)
    op.create_index("ix_stock_action_group", "stock_action", ["group_id","id"], schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".stock_action)')):
        raise RuntimeError("Нельзя удалить непустой журнал кладовой")
    op.drop_table("stock_action", schema=S)
    for table in TABLES:
        op.drop_column(table, "undone_at", schema=S)
