"""Не подменяем неизвестный срок фиктивной датой."""
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0039"
down_revision = "0038"
S = settings.db_schema


def upgrade():
    op.alter_column("user_group_product", "best_before", existing_type=sa.Date(),
                    nullable=True, schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".user_group_product WHERE best_before IS NULL)')):
        raise RuntimeError("Перед откатом явно уточните неизвестные сроки")
    op.alter_column("user_group_product", "best_before", existing_type=sa.Date(),
                    nullable=False, schema=S)
