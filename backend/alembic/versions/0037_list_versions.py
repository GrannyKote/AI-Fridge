"""Снимки утверждённых списков, не затрагивающие партии."""
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0037"
down_revision = "0036"
S = settings.db_schema


def upgrade():
    op.create_table("list_version", sa.Column("id",sa.Integer,primary_key=True),
        sa.Column("group_id",sa.Integer,nullable=False),
        sa.Column("purchase_id",sa.Integer,nullable=False),
        sa.Column("approved_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("author",sa.String(256),nullable=False),
        sa.Column("items",sa.JSON,nullable=False),schema=S)
    op.create_index("ix_list_version_group","list_version",["group_id","id"],schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".list_version)')):
        raise RuntimeError("Нельзя удалить утверждённые списки")
    op.drop_table("list_version",schema=S)
