"""Статусы закупки и единственная активная закупка на группу."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None
S = settings.db_schema
TABLE = "user_group_purchase"
INDEX = "uq_group_open_purchase"


def upgrade():
    op.add_column(TABLE, sa.Column("status", sa.String(16), nullable=False,
                                   server_default="planned"), schema=S)
    op.execute(f"""UPDATE "{S}".user_group_purchase AS p SET status = 'completed'
                   WHERE p.actual_date IS NOT NULL""")
    op.execute(f"""UPDATE "{S}".user_group_purchase AS p SET status = 'partial'
                   WHERE p.actual_date IS NULL AND EXISTS (
                       SELECT 1 FROM "{S}".user_group_purchase_product AS l
                       WHERE l.id_user_group_purchase = p.id AND l.id_user_group = p.id_user_group
                         AND l.is_purchased IS TRUE)""")
    op.create_check_constraint(
        "ck_purchase_status", TABLE,
        "(status = 'completed' AND actual_date IS NOT NULL) OR "
        "(status IN ('planned','partial','cancelled') AND actual_date IS NULL)", schema=S,
    )
    op.drop_index(INDEX, table_name=TABLE, schema=S)
    op.create_index(INDEX, TABLE, ["id_user_group"], unique=True, schema=S,
                    postgresql_where=sa.text("status IN ('planned','partial')"))


def downgrade():
    if op.get_bind().scalar(sa.text(
        f"""SELECT EXISTS (SELECT 1 FROM "{S}".user_group_purchase WHERE status='cancelled')"""
    )):
        raise RuntimeError("Откат 0025 откроет отменённые закупки. Нужна сверка данных.")
    op.drop_index(INDEX, table_name=TABLE, schema=S)
    op.create_index(INDEX, TABLE, ["id_user_group"], unique=True, schema=S,
                    postgresql_where=sa.text("actual_date IS NULL"))
    op.drop_constraint("ck_purchase_status", TABLE, type_="check", schema=S)
    op.drop_column(TABLE, "status", schema=S)
