"""Версионированные общие шаблоны. Семейные блюда остаются снимками."""
import json
from pathlib import Path

from alembic import op
import sqlalchemy as sa

from app.config import settings

revision = "0038"
down_revision = "0037"
S = settings.db_schema


def upgrade():
    dishes = json.loads((Path(__file__).parents[1] / "data/dishes_0038.json").read_text(encoding="utf8"))
    dish = op.create_table("dish_template",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("base_portions", sa.Integer, nullable=False),
        sa.CheckConstraint("base_portions > 0"), schema=S)
    ingredient = op.create_table("dish_ingredient",
        sa.Column("dish_id", sa.Integer, sa.ForeignKey(f"{S}.dish_template.id"), primary_key=True),
        sa.Column("position", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("amount", sa.Numeric(14, 4), nullable=False),
        sa.Column("unit", sa.String(4), nullable=False),
        sa.CheckConstraint("amount > 0 AND position > 0 AND unit IN ('г','мл','шт','кг','л')"),
        sa.UniqueConstraint("dish_id","name"), schema=S)
    op.create_index("ix_dish_ingredient_name", "dish_ingredient", ["name"], schema=S)
    op.bulk_insert(dish, [{k:v for k,v in d.items() if k != "ingredients"} for d in dishes])
    op.bulk_insert(ingredient, [dict(i, dish_id=d["id"], position=n)
        for d in dishes for n,i in enumerate(d["ingredients"], 1)])


def downgrade():
    op.drop_table("dish_ingredient", schema=S)
    op.drop_table("dish_template", schema=S)
