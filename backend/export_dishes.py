"""Экспорт только статического каталога. Нет подключения к приложению или PostgreSQL."""
import argparse
import json
from pathlib import Path
import sqlite3
from contextlib import closing


def export(path: Path):
    rows = json.loads((Path(__file__).parent / "alembic/data/dishes_0038.json").read_text(encoding="utf8"))
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        PRAGMA user_version=38;
        CREATE TABLE dish_template (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
          base_portions INTEGER NOT NULL CHECK(base_portions > 0));
        CREATE TABLE dish_ingredient (
          dish_id INTEGER NOT NULL REFERENCES dish_template(id),
          position INTEGER NOT NULL CHECK(position > 0), name TEXT NOT NULL,
          amount NUMERIC NOT NULL CHECK(amount > 0), unit TEXT NOT NULL CHECK(unit IN ('г','мл','шт','кг','л')),
          PRIMARY KEY(dish_id,position), UNIQUE(dish_id,name));
        CREATE INDEX ingredient_name ON dish_ingredient(name);
        CREATE VIEW per_portion AS SELECT d.id AS dish_id, d.name AS dish, d.category,
          i.position, i.name AS ingredient, i.amount * 1.0 / d.base_portions AS amount, i.unit
          FROM dish_template d JOIN dish_ingredient i ON d.id=i.dish_id;
        CREATE TABLE catalog_notes (topic TEXT PRIMARY KEY, description TEXT NOT NULL);
        INSERT INTO catalog_notes VALUES
          ('Назначение','ПродуктыДома. Авторские примеры для списка покупок, не медицинские рекомендации.'),
          ('Количество','Состав на base_portions. Для N порций умножить amount в per_portion на N.'),
          ('Допущения','Крупы и макароны указаны сухими. Вода, соль и специи по вкусу могут быть опущены.'),
          ('Ограничения','Проверьте состав, аллергены и размер упаковки. КБЖУ и выход готового блюда не оценивались.');
        """)
        with db:
            for d in rows:
                db.execute("INSERT INTO dish_template VALUES (:id,:name,:category,:base_portions)",d)
                db.executemany("INSERT INTO dish_ingredient VALUES (?,?,?,?,?)",
                    [(d["id"],n,i["name"],i["amount"],i["unit"]) for n,i in enumerate(d["ingredients"],1)])
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Ошибка целостности каталога")
        # Эксклюзивное создание: не перезаписываем пользовательскую БД.
        with path.open("xb") as out:
            out.write(db.serialize())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    export(parser.parse_args().output)
