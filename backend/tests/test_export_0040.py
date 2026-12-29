import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.services.nutrition import nutrition
from export_dishes import export


DATA = Path(__file__).resolve().parents[1] / "alembic/data"


def load(filename):
    return json.loads((DATA / filename).read_text(encoding="utf8"))


class Export0040Tests(TestCase):
    def test_all_dishes_and_preparation_in_read_only_copy(self):
        dishes = load("dishes_0038.json") + load("dishes_0039.json")
        guides = load("preparation_0039.json")
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "v40.sqlite"
            export(path)
            with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (40,))
                self.assertEqual({r[0] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
                )}, {"dish_template", "dish_step", "dish_ingredient", "per_portion",
                     "catalog_notes", "dish_nutrition", "ingredient_nutrition"})
                self.assertEqual(db.execute("SELECT count(*) FROM dish_template").fetchone(), (500,))
                self.assertEqual(db.execute("SELECT count(*) FROM per_portion").fetchone(),
                                 (sum(len(d["ingredients"]) for d in dishes),))
                self.assertEqual(db.execute("""
                    SELECT count(*) FROM dish_ingredient i LEFT JOIN ingredient_nutrition n
                    ON i.name=n.name WHERE n.fdc_id IS NULL
                """).fetchone(), (0,))
                self.assertIn("https://fdc.nal.usda.gov/", db.execute(
                    "SELECT description FROM catalog_notes WHERE topic='Источник'"
                ).fetchone()[0])
                db.row_factory = sqlite3.Row
                for dish in dishes:
                    key = (dish["id"],)
                    with self.subTest(dish=dish["name"]):
                        guide = guides[str(dish["id"])]
                        row = db.execute("""
                            SELECT d.*, n.* FROM dish_template d
                            JOIN dish_nutrition n ON d.id=n.dish_id WHERE d.id=?
                        """, key).fetchone()
                        self.assertEqual(row["name"], dish["name"])
                        self.assertEqual(row["minutes"], guide["minutes"])
                        self.assertEqual(row["difficulty"], guide["difficulty"])
                        steps = db.execute("""
                            SELECT instruction FROM dish_step WHERE dish_id=? ORDER BY position
                        """, key)
                        self.assertEqual([s[0] for s in steps], guide["steps"])
                        expected = nutrition(dish["ingredients"], dish["base_portions"])
                        for name in ("kcal", "protein", "fat", "carbs"):
                            self.assertEqual(row[name], expected["per_portion"][name])
                        for name in ("allergens", "missing", "assumptions"):
                            self.assertEqual(json.loads(row[name]), expected[name])
                        self.assertEqual(row["attribution"], expected["attribution"])
                        self.assertEqual(row["warning"], expected["warning"])

    def test_rejects_incomplete_snapshot_before_creating_file(self):
        with TemporaryDirectory() as tmp, patch("export_dishes._read", side_effect=[[], [], {}]):
            path = Path(tmp) / "invalid.sqlite"
            with self.assertRaises(ValueError):
                export(path)
            self.assertFalse(path.exists())

    def test_unknown_food_does_not_export_partial_totals(self):
        original = load("dishes_0038.json")
        original[0]["ingredients"].append({"name": "Неизвестный продукт", "amount": 5, "unit": "г"})
        snapshots = [original, load("dishes_0039.json"), load("preparation_0039.json"), {}]
        with TemporaryDirectory() as tmp, patch("export_dishes._read", side_effect=snapshots):
            path = Path(tmp) / "partial.sqlite"
            export(path)
            with closing(sqlite3.connect(path)) as db:
                row = db.execute("""
                    SELECT kcal, protein, fat, carbs, missing, allergens
                    FROM dish_nutrition WHERE dish_id=1
                """).fetchone()
                self.assertEqual(row[:4], (None,) * 4)
                self.assertEqual(json.loads(row[4]), ["Неизвестный продукт"])
                self.assertIn("молоко", json.loads(row[5]))
