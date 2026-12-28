"""Бренды и фактическая фасовка партии без изменения старых количеств."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None
S = settings.db_schema
LOT = "user_group_product"


def upgrade():
    op.create_table(
        "brand",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("name_key", sa.String(256), nullable=False, unique=True),
        sa.CheckConstraint("length(trim(name_key)) > 0"),
        schema=S,
    )
    op.create_index("uq_package_product_id", "product", ["id"], unique=True, schema=S)
    op.create_table(
        "product_package",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("id_product", sa.Integer, sa.ForeignKey(f"{S}.product.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("size", sa.Numeric(18, 6), nullable=False),
        sa.Column("unit", sa.String(4), nullable=False),
        sa.CheckConstraint("size > 0 AND size <> 'NaN'::numeric"),
        sa.CheckConstraint("unit IN ('г','мл','шт') AND (unit <> 'шт' OR size = trunc(size))"),
        sa.UniqueConstraint("id_product", "kind", "size", "unit"),
        sa.UniqueConstraint("id", "id_product"),
        schema=S,
    )
    for field in ("brand_id", "package_id", "package_count"):
        op.add_column(LOT, sa.Column(field, sa.Integer), schema=S)
    op.create_foreign_key("fk_lot_brand", LOT, "brand", ["brand_id"], ["id"],
                          source_schema=S, referent_schema=S)
    op.create_foreign_key("fk_lot_package", LOT, "product_package",
                          ["package_id", "id_product"], ["id", "id_product"],
                          source_schema=S, referent_schema=S)
    op.create_check_constraint("ck_lot_package_count", LOT,
        "(package_id IS NULL AND package_count IS NULL) OR "
        "(package_id IS NOT NULL AND package_count IS NOT NULL AND package_count > 0)", schema=S)


def downgrade():
    for name in ("ck_lot_package_count", "fk_lot_package", "fk_lot_brand"):
        op.drop_constraint(name, LOT, schema=S)
    for field in ("brand_id", "package_id", "package_count"):
        op.drop_column(LOT, field, schema=S)
    op.drop_table("product_package", schema=S)
    op.drop_index("uq_package_product_id", table_name="product", schema=S)
    op.drop_table("brand", schema=S)
