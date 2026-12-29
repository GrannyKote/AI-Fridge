"""Экспорт статического каталога без сети, PostgreSQL и персональных данных."""
import argparse
import json
from pathlib import Path
import sqlite3
from contextlib import closing

from app.services.nutrition import nutrition


_BACKEND = Path(__file__).resolve().parent
_DATA = _BACKEND / "alembic/data"


def _read(path):
    return json.loads(path.read_text(encoding="utf8"))


def _save_dish(db, dish, guide):
    dish_id = dish["id"]
    if not guide["steps"] or not isinstance(guide["steps"], list) or not dish["ingredients"]:
        raise ValueError(f"Нет состава или шагов: {dish_id}")
    db.execute("INSERT INTO dish_template VALUES (?, ?, ?, ?, ?, ?)", (
        dish_id, dish["name"], dish["category"], dish["base_portions"],
        guide["minutes"], guide["difficulty"],
    ))
    db.executemany("INSERT INTO dish_ingredient VALUES (?, ?, ?, ?, ?)", (
        (dish_id, n, item["name"], item["amount"], item["unit"])
        for n, item in enumerate(dish["ingredients"], 1)
    ))
    db.executemany("INSERT INTO dish_step VALUES (?, ?, ?)", (
        (dish_id, n, step) for n, step in enumerate(guide["steps"], 1)
    ))
    result = nutrition(dish["ingredients"], dish["base_portions"])
    values = result["per_portion"] or {}
    db.execute("INSERT INTO dish_nutrition VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
        dish_id, values.get("kcal"), values.get("protein"), values.get("fat"), values.get("carbs"),
        json.dumps(result["allergens"], ensure_ascii=False),
        json.dumps(result["missing"], ensure_ascii=False),
        json.dumps(result["assumptions"], ensure_ascii=False),
        result["attribution"], result["warning"],
    ))


def export(path: Path):
    original = _read(_DATA / "dishes_0038.json")
    extra = _read(_DATA / "dishes_0039.json")
    guides = _read(_DATA / "preparation_0039.json")
    if ([d["id"] for d in original] != list(range(1, 81))
            or [d["id"] for d in extra] != list(range(81, 501))
            or set(guides) != {str(i) for i in range(1, 501)}):
        raise ValueError("Нужны шаблоны 1–80, 81–500 и инструкции ко всем 500 блюдам")
    foods = _read(_BACKEND / "app/data/nutrition.json")
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
        PRAGMA foreign_keys=ON;
        PRAGMA user_version=40;
        CREATE TABLE dish_template (
          id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
          base_portions INTEGER NOT NULL CHECK(base_portions > 0),
          minutes INTEGER NOT NULL CHECK(minutes > 0),
          difficulty TEXT NOT NULL CHECK(difficulty IN ('Легко','Средне','Сложно')));
        CREATE TABLE dish_step (
          dish_id INTEGER NOT NULL REFERENCES dish_template(id),
          position INTEGER NOT NULL CHECK(position > 0),
          instruction TEXT NOT NULL CHECK(length(trim(instruction)) > 0),
          PRIMARY KEY(dish_id,position));
        CREATE TABLE dish_nutrition (
          dish_id INTEGER PRIMARY KEY REFERENCES dish_template(id),
          kcal REAL, protein REAL, fat REAL, carbs REAL,
          allergens TEXT NOT NULL, missing TEXT NOT NULL, assumptions TEXT NOT NULL,
          attribution TEXT NOT NULL, warning TEXT NOT NULL);
        CREATE TABLE ingredient_nutrition (
          name TEXT PRIMARY KEY, fdc_id INTEGER NOT NULL, description TEXT NOT NULL,
          kcal REAL, protein REAL, fat REAL, carbs REAL,
          grams_per_piece REAL, grams_per_cup REAL);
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
          ('Ограничения','Время ориентировочное. Проверьте состав на упаковке. Выход после готовки не измерялся.'),
          ('КБЖУ','dish_nutrition: на порцию по исходным ингредиентам, ккал и граммы. NULL при неполных данных.'),
          ('Списки','allergens, missing и assumptions содержат массивы JSON. Аллергены указаны не исчерпывающе.'),
          ('Сырьё','ingredient_nutrition: на 100 г съедобной части. grams_per_cup на 240 мл, grams_per_piece на штуку.'),
          ('Источник','USDA SR Legacy 04/2018, CC0 1.0. https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip'),
          ('Лицензия','https://fdc.nal.usda.gov/api-guide/'),
          ('Объём чашки','FDA, 240 мл: https://www.fda.gov/media/133699/download'),
          ('Аллергены','Подсказки проекта. Группы: https://eur-lex.europa.eu/eli/reg/2011/1169/oj/eng');
        """)
        with db:
            for dish in original + extra:
                _save_dish(db, dish, guides[str(dish["id"])])
            db.executemany("INSERT INTO ingredient_nutrition VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                (name, food["fdc_id"], food["description"], food["kcal"], food["protein"],
                 food["fat"], food["carbs"], food.get("grams_per_piece"), food.get("grams_per_cup"))
                for name, food in foods.items()
            ))
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Ошибка целостности каталога")
        # Эксклюзивное создание: не перезаписываем пользовательскую БД.
        with path.open("xb") as out:
            out.write(db.serialize())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    export(parser.parse_args().output)
