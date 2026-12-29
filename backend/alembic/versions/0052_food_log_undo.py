"""Отмена всего приёма пищи. У старых записей нет надёжной привязки к движениям."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0052"
down_revision = "0051"
S = settings.db_schema


def upgrade():
    op.add_column("food_log", sa.Column("undo_data", sa.JSON()), schema=S)
    op.add_column("food_log", sa.Column("undone_at", sa.DateTime(timezone=True)), schema=S)
    op.create_check_constraint("ck_food_log_undo", "food_log",
                               "undone_at IS NULL OR undo_data IS NOT NULL", schema=S)


def downgrade():
    log = sa.table("food_log", sa.column("undo_data"), schema=S)
    if op.get_bind().scalar(sa.select(1).select_from(log).where(log.c.undo_data.is_not(None)).limit(1)):
        raise RuntimeError("Откат 0052 удалит историю отмен и связи с движениями журнала питания")
    op.drop_constraint("ck_food_log_undo", "food_log", type_="check", schema=S)
    op.drop_column("food_log", "undone_at", schema=S)
    op.drop_column("food_log", "undo_data", schema=S)
