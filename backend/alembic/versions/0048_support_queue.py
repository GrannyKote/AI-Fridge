"""Очередь обращений. Просмотр и отправка ответа не меняют статус."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0048"
down_revision = "0047"
S = settings.db_schema


def upgrade():
    op.create_table(
        "support_ticket",
        sa.Column("feedback_id", sa.Integer, sa.ForeignKey(f"{S}.feedback.id", ondelete="CASCADE"),
                  primary_key=True, autoincrement=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("priority", sa.String(12), nullable=False),
        sa.Column("assignee_id", sa.Integer, sa.ForeignKey(f"{S}.user.id", ondelete="SET NULL")),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.CheckConstraint("status IN ('new','in_progress','waiting','resolved')", name="ck_support_status"),
        sa.CheckConstraint("priority IN ('low','normal','high','urgent')", name="ck_support_priority"),
        sa.CheckConstraint("version > 0", name="ck_support_version"),
        schema=S,
    )
    op.create_index("ix_support_assignee", "support_ticket", ["assignee_id"], schema=S)
    op.create_index("ix_support_reply", "personal_news", ["id_feedback", "id_user", "datetime_created"], schema=S)


def downgrade():
    tickets = sa.table("support_ticket", sa.column("feedback_id"), schema=S)
    if op.get_bind().scalar(sa.select(tickets.c.feedback_id).limit(1)) is not None:
        raise RuntimeError("Нельзя откатить непустую очередь поддержки")
    op.drop_index("ix_support_reply", table_name="personal_news", schema=S)
    op.drop_table("support_ticket", schema=S)
