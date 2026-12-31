"""Плановые сроки базовых продуктов и отдельный ориентир для партии."""
import sqlalchemy as sa
from alembic import op
from app.config import settings

revision = "0054"
down_revision = "0053"
S = settings.db_schema


def upgrade():
    op.add_column("base_product", sa.Column("expires_in", sa.SmallInteger(),
                  nullable=False, server_default="1"), schema=S)
    op.create_check_constraint("ck_base_expiry_days", "base_product",
                               "expires_in BETWEEN 1 AND 3650", schema=S)
    # Плановая проверка, не срок производителя. Не трогаем прежние партии.
    op.execute(f"""UPDATE "{S}".base_product SET expires_in = CASE name
        WHEN 'Молоко' THEN 3 WHEN 'Кефир' THEN 3 WHEN 'Сметана' THEN 5
        WHEN 'Творог' THEN 2 WHEN 'Рис' THEN 90 WHEN 'Яйца' THEN 14
        WHEN 'Овсяные хлопья' THEN 60 WHEN 'Банан' THEN 3 ELSE 1 END""")
    op.add_column("user_group_product", sa.Column("estimated_best_before", sa.Date()), schema=S)
    op.create_check_constraint("ck_lot_expiry_origin", "user_group_product",
                               "estimated_best_before IS NULL OR best_before IS NULL", schema=S)


def downgrade():
    op.drop_constraint("ck_lot_expiry_origin", "user_group_product", schema=S)
    op.drop_column("user_group_product", "estimated_best_before", schema=S)
    op.drop_constraint("ck_base_expiry_days", "base_product", schema=S)
    op.drop_column("base_product", "expires_in", schema=S)
