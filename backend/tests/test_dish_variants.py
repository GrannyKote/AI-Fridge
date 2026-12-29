import json
from pathlib import Path
import runpy
import unittest


DATA = Path(__file__).resolve().parents[1] / "alembic" / "data"


def read(name):
    return json.loads((DATA / name).read_text(encoding="utf8"))


class DishVariantsTest(unittest.TestCase):
    def test_snapshots_match_editorial_data(self):
        catalog = runpy.run_path(str(DATA.parents[1] / "tools" / "build_dishes_0039.py"))
        self.assertEqual(catalog["new"], read("dishes_0039.json"))
        self.assertEqual(catalog["guides"], read("preparation_0039.json"))

    def test_dishes_and_guides(self):
        rows = read("dishes_0038.json") + read("dishes_0039.json")
        guides = read("preparation_0039.json")
        self.assertEqual([d["id"] for d in rows], list(range(1, 501)))
        self.assertEqual(set(guides), {str(d["id"]) for d in rows})
        names, compositions, units, methods = set(), set(), {}, set()
        for row in rows:
            with self.subTest(dish=row["name"]):
                self.assertEqual(row["base_portions"], 2)
                self.assertIn(row["category"], ("Завтрак", "Обед", "Ужин", "Перекус"))
                name = row["name"].casefold().replace("ё", "е")
                self.assertNotIn(name, names)
                names.add(name)
                items = row["ingredients"]
                signature = frozenset(i["name"].casefold() for i in items)
                self.assertGreaterEqual(len(items), 2)
                self.assertEqual(len(signature), len(items))
                # Legacy 1 and 68 have the same products in different ratios.
                if row["id"] > 80:
                    self.assertNotIn(signature, compositions, msg=name)
                compositions.add(signature)
                for item in items:
                    self.assertGreater(item["amount"], 0)
                    self.assertIn(item["unit"], ("г", "мл", "шт"))
                    self.assertEqual(units.setdefault(item["name"], item["unit"]), item["unit"])
                guide = guides[str(row["id"])]
                self.assertIn(guide["difficulty"], ("Легко", "Средне", "Сложно"))
                self.assertIs(type(guide["minutes"]), int)
                self.assertTrue(1 <= guide["minutes"] <= 1440)
                steps = guide["steps"]
                self.assertIsInstance(steps, list)
                self.assertGreaterEqual(len(steps), 3)
                self.assertNotIn(tuple(steps), methods)
                methods.add(tuple(steps))
                for step in steps:
                    self.assertIsInstance(step, str)
                    self.assertGreater(len(step.strip()), 12)
                    self.assertNotIn("@", step)
