"""Происхождение позиции списка из плана блюд."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0030"
down_revision = "0029"
S = settings.db_schema
T = "user_group_purchase_product"


def upgrade():
    op.add_column(T, sa.Column("meal_source", sa.JSON), schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".{T} WHERE meal_source IS NOT NULL)')):
        raise RuntimeError("Нельзя удалить связи с блюдами")
    op.drop_column(T, "meal_source", schema=S)
