"""Разделение существующих, реальных и демонстрационных групп."""

import sqlalchemy as sa
from alembic import op

from app.config import settings

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

SCHEMA = settings.db_schema
GROUP_TABLES = (
    "user_group_user", "user_group_product", "user_group_purchase",
    "user_group_purchase_product",
)


def upgrade():
    # Старые дампы могут иметь составной PK (id, name). До создания FK нельзя
    # автоматически объединять разные домохозяйства с совпадающими id.
    if not op.get_context().as_sql:
        bind = op.get_bind()
        for table, key, condition in (
            ("user_group", "id", ""),
            ("user_group_purchase", "id_user_group", "WHERE actual_date IS NULL"),
        ):
            duplicate = bind.scalar(sa.text(
                f'SELECT {key} FROM "{SCHEMA}".{table} {condition} '
                f'GROUP BY {key} HAVING COUNT(*) > 1 LIMIT 1'
            ))
            if duplicate is not None:
                raise RuntimeError(
                    f"0019: {table}: повтор {key}={duplicate}. "
                    "Нужна ручная сверка; строки не удалялись."
                )

    op.add_column("user_group", sa.Column(
        "data_mode", sa.String(8), nullable=False, server_default="legacy"
    ), schema=SCHEMA)
    op.create_check_constraint(
        "ck_user_group_data_mode", "user_group",
        "data_mode IN ('legacy', 'demo')" if SCHEMA == "diplom_demo"
        else "data_mode IN ('legacy', 'real')", schema=SCHEMA,
    )
    op.create_index("uq_group_identity", "user_group", ["id"], unique=True, schema=SCHEMA)
    op.create_index(
        "uq_group_open_purchase", "user_group_purchase", ["id_user_group"],
        unique=True, postgresql_where=sa.text("actual_date IS NULL"), schema=SCHEMA,
    )
    op.create_index("ix_membership_user_group", "user_group_user",
                    ["id_user", "id_user_group"], schema=SCHEMA)
    op.create_index("uq_purchase_household", "user_group_purchase",
                    ["id", "id_user_group"], unique=True, schema=SCHEMA)
    op.create_foreign_key(
        "fk_purchase_line_owner", "user_group_purchase_product", "user_group_purchase",
        ["id_user_group_purchase", "id_user_group"], ["id", "id_user_group"],
        source_schema=SCHEMA, referent_schema=SCHEMA, postgresql_not_valid=True,
    )
    # Не удаляем и не переадресуем старые строки без владельца.
    for table in GROUP_TABLES:
        op.create_foreign_key(
            f"fk_{table}_household", table, "user_group", ["id_user_group"], ["id"],
            source_schema=SCHEMA, referent_schema=SCHEMA, postgresql_not_valid=True,
        )
    op.execute(f'CREATE VIEW "{SCHEMA}".real_households AS '
               f'SELECT id FROM "{SCHEMA}".user_group WHERE data_mode = \'real\'')


def downgrade():
    op.execute(f'DROP VIEW "{SCHEMA}".real_households')
    op.drop_constraint("fk_purchase_line_owner", "user_group_purchase_product",
                       schema=SCHEMA, type_="foreignkey")
    op.drop_index("uq_purchase_household", table_name="user_group_purchase", schema=SCHEMA)
    for table in GROUP_TABLES:
        op.drop_constraint(f"fk_{table}_household", table, schema=SCHEMA, type_="foreignkey")
    op.drop_index("ix_membership_user_group", table_name="user_group_user", schema=SCHEMA)
    op.drop_index("uq_group_open_purchase", table_name="user_group_purchase", schema=SCHEMA)
    op.drop_index("uq_group_identity", table_name="user_group", schema=SCHEMA)
    op.drop_constraint("ck_user_group_data_mode", "user_group", schema=SCHEMA, type_="check")
    op.drop_column("user_group", "data_mode", schema=SCHEMA)
