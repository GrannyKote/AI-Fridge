"""Подтверждённый расход по блюду."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0031"
down_revision = "0030"
S = settings.db_schema


def upgrade():
    op.add_column("meal", sa.Column("consumption", sa.JSON), schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".meal WHERE consumption IS NOT NULL)')):
        raise RuntimeError("Нельзя удалить журнал приготовления")
    op.drop_column("meal", "consumption", schema=S)
