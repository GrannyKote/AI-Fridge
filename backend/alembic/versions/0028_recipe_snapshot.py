"""Подтверждённый рецепт не изменяется вместе с планом."""
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0028"
down_revision = "0027"
S = settings.db_schema


def upgrade():
    op.add_column("meal", sa.Column("recipe", sa.JSON), schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".meal WHERE recipe IS NOT NULL)')):
        raise RuntimeError("Нельзя удалить сохранённые рецепты")
    op.drop_column("meal", "recipe", schema=S)
