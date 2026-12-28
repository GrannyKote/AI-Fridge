"""Автор исходной строки списка, без присвоения старых строк участникам."""
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0034"
down_revision = "0033"
S = settings.db_schema
TABLE = "user_group_purchase_product"


def upgrade():
    op.add_column(TABLE, sa.Column("author_id", sa.Integer, nullable=True), schema=S)
    op.create_foreign_key("fk_purchase_line_author", TABLE, "user", ["author_id"], ["id"],
                          source_schema=S, referent_schema=S, ondelete="SET NULL")


def downgrade():
    op.drop_column(TABLE, "author_id", schema=S)
