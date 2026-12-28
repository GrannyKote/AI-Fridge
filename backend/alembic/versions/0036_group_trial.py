"""Серверные права семьи; коммерческий режим включается отдельно."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0036"
down_revision = "0035"
S = settings.db_schema
timestamps = ("trial_start_at", "trial_end_at", "paid_until", "research_first_cycle")


def upgrade():
    for name in timestamps:
        op.add_column("user_group", sa.Column(name, sa.DateTime(timezone=True)), schema=S)
    op.add_column("user_group", sa.Column("access_source", sa.String(12),
                  nullable=False, server_default="DIRECT"), schema=S)
    op.create_check_constraint("ck_trial_dates", "user_group",
        "(trial_start_at IS NULL AND trial_end_at IS NULL) OR "
        "(trial_start_at IS NOT NULL AND trial_end_at IS NOT NULL AND "
        "trial_end_at = trial_start_at + interval '168 hours')", schema=S)
    op.create_check_constraint("ck_access_source", "user_group",
        "access_source IN ('DIRECT','MARKETING','RESEARCH')", schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".user_group '
                                    "WHERE trial_start_at IS NOT NULL OR paid_until IS NOT NULL "
                                    "OR research_first_cycle IS NOT NULL OR access_source <> 'DIRECT')")):
        raise RuntimeError("Нельзя удалить сохранённые права семьи")
    for name in (*timestamps, "access_source"):
        op.drop_column("user_group", name, schema=S)
