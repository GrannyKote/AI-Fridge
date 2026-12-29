"""Ключи повторной отправки подтверждённых партий в кладовую."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0042"
down_revision = "0041"
S = settings.db_schema


def upgrade():
    op.create_table(
        "pantry_import",
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), primary_key=True),
        sa.Column("operation_id", sa.String(80), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        schema=S,
    )


def downgrade():
    op.drop_table("pantry_import", schema=S)
