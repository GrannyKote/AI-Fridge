"""История изменений количества в общем списке."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0035"
down_revision = "0034"
S = settings.db_schema


def upgrade():
    op.add_column("user_group_purchase_product", sa.Column("edits", sa.JSON), schema=S)


def downgrade():
    op.drop_column("user_group_purchase_product", "edits", schema=S)
