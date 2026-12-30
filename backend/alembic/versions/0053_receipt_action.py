"""Последнее зачисление чека. Старые связи не угадываем по составу."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0053"
down_revision = "0052"
S = settings.db_schema


def upgrade():
    op.add_column("pantry_import", sa.Column("receipt_action_id", sa.Integer(),
                  sa.ForeignKey(f"{S}.stock_action.id")), schema=S)


def downgrade():
    imports = sa.table("pantry_import", sa.column("receipt_action_id"), schema=S)
    if op.get_bind().scalar(sa.select(1).select_from(imports).where(
            imports.c.receipt_action_id.is_not(None)).limit(1)):
        raise RuntimeError("Откат 0053 удалит связи чеков с историей зачислений")
    op.drop_column("pantry_import", "receipt_action_id", schema=S)
