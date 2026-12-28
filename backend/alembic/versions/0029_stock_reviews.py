"""История ручной сверки запаса ингредиентов."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0029"
down_revision = "0028"
S = settings.db_schema


def upgrade():
    op.create_table("stock_review",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("detail", sa.JSON, nullable=False),
        sa.Column("stock_snapshot", sa.String(64), nullable=False), schema=S)
    op.create_index("ix_review_group", "stock_review", ["group_id", "id"], schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".stock_review)')):
        raise RuntimeError("Нельзя удалить журнал сверки")
    op.drop_table("stock_review", schema=S)
