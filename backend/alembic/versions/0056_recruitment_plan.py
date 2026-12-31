"""Fixed admission cap per configured dry run, independent of consent."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0056"
down_revision = "0055"


def upgrade():
    op.create_table(
        "pilot_recruitment_plan",
        sa.Column("wave", sa.String(16), primary_key=True),
        sa.Column("build", sa.String(80), primary_key=True),
        sa.Column("version", sa.String(80), primary_key=True),
        sa.Column("terms_digest", sa.String(64), nullable=False),
        sa.Column("target_n", sa.Integer, nullable=False),
        sa.Column("assigned", sa.Integer, nullable=False),
        sa.Column("paused", sa.Boolean, nullable=False),
        sa.Column("generation", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("wave = 'dry_run'"),
        sa.CheckConstraint("target_n BETWEEN 1 AND 10000 AND assigned BETWEEN 0 AND target_n"),
        schema=settings.db_schema,
    )


def downgrade():
    op.drop_table("pilot_recruitment_plan", schema=settings.db_schema)
