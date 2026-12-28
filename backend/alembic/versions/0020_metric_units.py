"""Килограммы и литры без перенумерации уже используемых единиц."""

from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    table = f'"{settings.db_schema}"." unit_of_measurement"'
    for name, aliases in (("кг", "'кг','килограмм','kg'"), ("л", "'л','литр','l'")):
        op.execute(sa.text(f"""
            INSERT INTO {table} (name)
            SELECT '{name}' WHERE NOT EXISTS (
                SELECT 1 FROM {table}
                WHERE lower(translate(rtrim(trim(name), '.'), 'КГЛИОРТМА', 'кглиортма'))
                      IN ({aliases})
            )
        """))


def downgrade():
    # Справочник совместим с 0019. Не удаляем потенциально используемые ID.
    pass
