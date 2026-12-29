"""Снимки общих синонимов для проверяемой отмены. Без исходных чеков."""
from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0049"
down_revision = "0048"
S = settings.db_schema


def upgrade():
    op.create_table(
        "catalog_alias_change",
        sa.Column("id", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("name_key", sa.String(512), nullable=False),
        sa.Column("before_rows", sa.JSON(), nullable=False),
        sa.Column("after_rows", sa.JSON(), nullable=False),
        sa.Column("undo_of", sa.Integer(), sa.ForeignKey(f"{S}.catalog_alias_change.id"), unique=True),
        schema=S,
    )
    op.create_index("ix_alias_change_key", "catalog_alias_change", ["name_key", "id"], schema=S)


def downgrade():
    changes = sa.table("catalog_alias_change", sa.column("id"), schema=S)
    if op.get_bind().scalar(sa.select(changes.c.id).limit(1)) is not None:
        raise RuntimeError("Нельзя удалить непустой журнал изменений синонимов")
    op.drop_table("catalog_alias_change", schema=S)
