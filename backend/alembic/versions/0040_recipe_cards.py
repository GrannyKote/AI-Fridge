"""Расширить общий каталог, не изменяя снимки семейных блюд."""
import json
from pathlib import Path
from alembic import op
import sqlalchemy as sa
from app.config import settings

revision = "0040"
down_revision = "0039"
S = settings.db_schema
DATA = Path(__file__).parents[1] / "data"


def upgrade():
    rows = json.loads((DATA / "dishes_0039.json").read_text(encoding="utf8"))
    guides = json.loads((DATA / "preparation_0039.json").read_text(encoding="utf8"))
    if [row["id"] for row in rows] != list(range(81,501)) or set(guides) != set(map(str,range(1,501))):
        raise ValueError("Неполный снимок каталога")
    for name, kind in (("minutes",sa.Integer),("difficulty",sa.String(30)),("steps",sa.JSON)):
        op.add_column("dish_template",sa.Column(name,kind),schema=S)
    bind = op.get_bind()
    meta = sa.MetaData(schema=S)
    dish = sa.Table("dish_template",meta,autoload_with=bind)
    ingredient = sa.Table("dish_ingredient",meta,autoload_with=bind)
    bind.execute(dish.insert(), [{k:v for k,v in d.items() if k != "ingredients"} for d in rows])
    bind.execute(ingredient.insert(),[dict(i,dish_id=d["id"],position=n)
        for d in rows for n,i in enumerate(d["ingredients"],1)])
    bind.execute(dish.update().where(dish.c.id == sa.bindparam("target")).values(
        minutes=sa.bindparam("mins"), difficulty=sa.bindparam("level"), steps=sa.bindparam("guide")),
        [dict(target=int(k),mins=g["minutes"],level=g["difficulty"],guide=g["steps"])
         for k,g in guides.items()])
    for key in ("minutes","difficulty","steps"):
        op.alter_column("dish_template",key,nullable=False,schema=S)
    op.create_check_constraint("ck_dish_minutes","dish_template","minutes > 0",schema=S)


def downgrade():
    for name, key in (("dish_ingredient","dish_id"),("dish_template","id")):
        table = sa.table(name,sa.column(key),schema=S)
        op.execute(table.delete().where(table.c[key].between(81,500)))
    op.drop_constraint("ck_dish_minutes","dish_template",schema=S)
    for key in ("minutes","difficulty","steps"):
        op.drop_column("dish_template",key,schema=S)
