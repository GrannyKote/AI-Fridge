"""Журнал подтверждений закупки и ключи повторной отправки."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0026"
down_revision = "0025"
S = settings.db_schema


def upgrade():
    op.create_table("purchase_event",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("household_id", sa.Integer, nullable=False),
        sa.Column("cycle_id", sa.Integer, nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("operation_id", sa.String(80), nullable=False),
        sa.Column("fingerprint", sa.String(64)),
        sa.Column("server_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("build", sa.String(80), nullable=False),
        sa.UniqueConstraint("household_id", "operation_id", "kind"), schema=S)


def downgrade():
    if op.get_bind().scalar(sa.text(f'SELECT EXISTS (SELECT 1 FROM "{S}".purchase_event)')):
        raise RuntimeError("Нельзя удалить непустой журнал закупок")
    op.drop_table("purchase_event", schema=S)
