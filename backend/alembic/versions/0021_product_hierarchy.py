"""Иерархия каталога. Не классифицировать исторические товары без проверки."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None
S = settings.db_schema


def upgrade():
    # На старых дампах ключ категории мог быть составным.
    op.create_index("uq_catalog_category_id", "product_category", ["id"], unique=True, schema=S)
    op.create_table(
        "base_product",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("id_product_category", sa.Integer, sa.ForeignKey(f"{S}.product_category.id"), nullable=False),
        sa.UniqueConstraint("id_product_category", "name"),
        sa.UniqueConstraint("id", "id_product_category"),
        schema=S,
    )
    op.create_table(
        "product_variant",
        sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("base_product_id", sa.Integer, sa.ForeignKey(f"{S}.base_product.id"), nullable=False),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("fat_percent", sa.Numeric(5, 2)),
        sa.CheckConstraint("fat_percent BETWEEN 0 AND 100"),
        sa.UniqueConstraint("base_product_id", "name"),
        sa.UniqueConstraint("id", "base_product_id"),
        schema=S,
    )
    for name in ("base_product_id", "variant_id"):
        op.add_column("product", sa.Column(name, sa.Integer), schema=S)
    op.create_check_constraint("ck_variant_has_base", "product",
                               "variant_id IS NULL OR base_product_id IS NOT NULL", schema=S)
    op.create_foreign_key("fk_product_base_category", "product", "base_product",
                          ["base_product_id", "id_product_category"], ["id", "id_product_category"],
                          source_schema=S, referent_schema=S)
    op.create_foreign_key("fk_product_variant_base", "product", "product_variant",
                          ["variant_id", "base_product_id"], ["id", "base_product_id"],
                          source_schema=S, referent_schema=S)
    op.create_index("ix_product_hierarchy", "product", ["base_product_id", "variant_id"], schema=S)
    op.execute(f"""
        INSERT INTO "{S}".base_product (name, id_product_category)
        SELECT names.base, min(c.id)
        FROM (VALUES ('Молочные','Молоко'), ('Молочные','Кефир'),
                     ('Молочные','Сметана'), ('Молочные','Творог'),
                     ('Крупы и макароны','Рис'), ('Яйца','Яйца')) AS names(category, base)
        JOIN "{S}".product_category c ON trim(c.name) = names.category
        GROUP BY names.base HAVING count(*) = 1
    """)
    op.execute(f"""
        INSERT INTO "{S}".product_variant (base_product_id, name, fat_percent)
        SELECT b.id, v.label, v.fat FROM "{S}".base_product b
        JOIN (VALUES ('Молоко','Молоко 2,5%',2.5), ('Молоко','Молоко 3,2%',3.2),
                     ('Кефир','Кефир 1%',1), ('Кефир','Кефир 2,5%',2.5),
                     ('Сметана','Сметана 15%',15), ('Сметана','Сметана 20%',20),
                     ('Творог','Творог 5%',5), ('Рис','Рис басмати',NULL),
                     ('Яйца','Яйца С1',NULL)) AS v(base,label,fat) ON b.name = v.base
    """)


def downgrade():
    op.drop_index("ix_product_hierarchy", table_name="product", schema=S)
    for name in ("fk_product_variant_base", "fk_product_base_category", "ck_variant_has_base"):
        op.drop_constraint(name, "product", schema=S)
    for name in ("variant_id", "base_product_id"):
        op.drop_column("product", name, schema=S)
    op.drop_table("product_variant", schema=S)
    op.drop_table("base_product", schema=S)
    op.drop_index("uq_catalog_category_id", table_name="product_category", schema=S)
