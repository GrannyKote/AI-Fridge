"""Opt-in browser bindings, independent from research enrollment."""
from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0045"
down_revision = "0044"
S = settings.db_schema


def upgrade():
    op.create_table(
        "push_subscription",
        sa.Column("binding_id", sa.String(32), primary_key=True),
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey(f"{S}.user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.Integer, sa.ForeignKey(
            f"{S}.user_group_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enrollment_id", sa.Integer, sa.ForeignKey(
            f"{S}.pilot_enrollment.group_id", ondelete="CASCADE")),
        sa.Column("endpoint_digest", sa.String(64), unique=True, nullable=False),
        sa.Column("sealed", sa.LargeBinary, nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempt_day", sa.Date),
        schema=S,
    )
    op.create_index("ix_push_owner", "push_subscription", ["group_id", "user_id"], schema=S)


def downgrade():
    table = sa.table("push_subscription", sa.column("binding_id"), schema=S)
    if op.get_bind().scalar(sa.select(table.c.binding_id).limit(1)):
        raise RuntimeError("Откат удалит активные подписки браузеров")
    op.drop_table("push_subscription", schema=S)
