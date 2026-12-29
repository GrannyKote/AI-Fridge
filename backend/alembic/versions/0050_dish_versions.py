"""ADM-07: версии общего каталога, без ссылок на семейные данные."""
from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0050"
down_revision = "0049"
S = settings.db_schema


def upgrade():
    bind = op.get_bind()
    meta = sa.MetaData(schema=S)
    template = sa.Table("dish_template", meta, autoload_with=bind)
    ingredient = sa.Table("dish_ingredient", meta, autoload_with=bind)
    first_free = (bind.scalar(sa.select(sa.func.max(template.c.id))) or 0) + 1
    workspace = op.create_table(
        "dish_workspace",
        sa.Column("id", sa.Integer, sa.Identity(start=first_free), primary_key=True),
        sa.Column("published", sa.Integer, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.CheckConstraint("published >= 0 AND revision > 0"), schema=S)
    versions = op.create_table(
        "dish_version",
        sa.Column("dish_id", sa.Integer, sa.ForeignKey(f"{S}.dish_workspace.id"), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("content", sa.JSON, nullable=False),
        sa.Column("photo", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("version > 0 AND stage IN ('draft','review','published')"), schema=S)
    rows = {}
    for item in bind.execute(sa.select(template).order_by(template.c.id)).mappings():
        data = dict(item)
        dish_id = data.pop("id")
        rows[dish_id] = dict(data, ingredients=[], yield_g=None, nutrition_source="",
                             allergens=[], per_portion=None)
    for item in bind.execute(sa.select(ingredient).order_by(ingredient.c.position)).mappings():
        rows[item["dish_id"]]["ingredients"].append(
            dict(name=item["name"], amount=float(item["amount"]), unit=item["unit"]))
    if rows:
        bind.execute(workspace.insert(), [dict(id=i, published=1, revision=1) for i in rows])
        bind.execute(versions.insert(), [dict(dish_id=i, version=1, stage="published", content=data)
                                        for i, data in rows.items()])


def downgrade():
    work = sa.table("dish_workspace", sa.column("revision"), sa.column("published"), schema=S)
    if op.get_bind().scalar(sa.select(sa.func.count()).select_from(work).where(
            (work.c.revision != 1) | (work.c.published != 1))):
        raise RuntimeError("Есть изменения общего каталога. Откат 0050 приведёт к потере версий.")
    op.drop_table("dish_version", schema=S)
    op.drop_table("dish_workspace", schema=S)
