"""Voluntary, versioned research; aggregate only for withdrawn starts."""
import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0044"
down_revision = "0043"
S = settings.db_schema


def cohort(primary=False):
    return [sa.Column(name, sa.String(size), nullable=False, primary_key=primary)
            for name, size in (("wave", 16), ("build", 80), ("version", 80))]


def upgrade():
    op.add_column("user_group", sa.Column("pilot_withdrawn", sa.Boolean,
                  nullable=False, server_default=sa.false()), schema=S)
    op.add_column("user_group", sa.Column("pilot_assigned_wave", sa.String(16)), schema=S)
    op.create_table(
        "pilot_enrollment",
        sa.Column("group_id", sa.Integer, sa.ForeignKey(f"{S}.user_group.id"), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey(f"{S}.user.id"), nullable=False, unique=True),
        *cohort(),
        sa.Column("terms_digest", sa.String(64), nullable=False),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("wave IN ('dry_run','preliminary','main')"),
        sa.CheckConstraint("started_at IS NULL OR started_at >= consent_at"),
        schema=S,
    )
    op.create_table(
        "pilot_event",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("group_id", sa.Integer, sa.ForeignKey(
            f"{S}.pilot_enrollment.group_id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("source_id", sa.Integer, nullable=False),
        sa.Column("cycle_id", sa.Integer),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("assistance", sa.String(12)),
        sa.UniqueConstraint("group_id", "kind", "source_id"),
        sa.CheckConstraint("assistance IS NULL OR assistance IN ('none','technical','guided','unknown')"),
        sa.CheckConstraint("kind <> 'cycle_completed' OR "
                           "(cycle_id IS NOT NULL AND cycle_id = source_id AND assistance IS NOT NULL)"),
        schema=S,
    )
    op.create_table("pilot_withdrawals", *cohort(True),
                    sa.Column("started_count", sa.Integer, nullable=False),
                    sa.CheckConstraint("started_count > 0"), schema=S)


def downgrade():
    groups = sa.table("user_group", sa.column("pilot_withdrawn"), sa.column("pilot_assigned_wave"), schema=S)
    assigned = sa.select(1).select_from(groups).where(
        groups.c.pilot_withdrawn.is_(True) | groups.c.pilot_assigned_wave.is_not(None))
    names = ("pilot_event", "pilot_enrollment", "pilot_withdrawals")
    if op.get_bind().scalar(assigned.limit(1)) or any(
            op.get_bind().scalar(sa.select(1).select_from(sa.table(name, schema=S)).limit(1))
            for name in names):
        raise RuntimeError("Нельзя удалить согласия, назначения или историю пилота")
    for name in names:
        op.drop_table(name, schema=S)
    for name in ("pilot_assigned_wave", "pilot_withdrawn"):
        op.drop_column("user_group", name, schema=S)
