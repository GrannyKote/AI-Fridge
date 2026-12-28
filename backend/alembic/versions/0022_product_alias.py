"""Словарь проверенных названий. Одно сокращение может иметь несколько значений."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None
S = settings.db_schema


def upgrade():
    op.create_table(
        "product_alias",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name_key", sa.String(512), nullable=False),
        sa.Column("base_product_id", sa.Integer, sa.ForeignKey(f"{S}.base_product.id"), nullable=False),
        sa.Column("variant_id", sa.Integer),
        sa.ForeignKeyConstraint(["variant_id", "base_product_id"],
                                [f"{S}.product_variant.id", f"{S}.product_variant.base_product_id"]),
        sa.CheckConstraint("length(trim(name_key)) > 0"),
        schema=S,
    )
    op.create_index("uq_alias_base", "product_alias", ["name_key", "base_product_id"],
                    unique=True, postgresql_where=sa.text("variant_id IS NULL"), schema=S)
    op.create_index("uq_alias_variant", "product_alias", ["name_key", "variant_id"],
                    unique=True, postgresql_where=sa.text("variant_id IS NOT NULL"), schema=S)
    op.execute(f"""
        INSERT INTO "{S}".product_alias (name_key, base_product_id)
        SELECT a.alias, b.id FROM "{S}".base_product b
        JOIN "{S}".product_category c ON c.id=b.id_product_category
        JOIN (VALUES ('Молоко','мол'), ('Молоко','молоко паст'),
                     ('Молоко','мол простокв паст'), ('Кефир','кеф'),
                     ('Сметана','смет'), ('Творог','твор')) AS a(base, alias)
          ON a.base=b.name WHERE trim(c.name)='Молочные'
    """)


def downgrade():
    op.drop_table("product_alias", schema=S)
