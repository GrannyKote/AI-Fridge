import json
from collections import Counter
from pathlib import Path
import unittest

class DishCatalogTests(unittest.TestCase):
    def test_seed(self):
        rows = json.loads((Path(__file__).parents[1] / "alembic/data/dishes_0038.json").read_text(encoding="utf8"))
        self.assertEqual([d["id"] for d in rows], list(range(1,81)))
        self.assertEqual(len({d["name"].casefold() for d in rows}), 80)
        self.assertEqual(Counter(d["category"] for d in rows),
                         {"Завтрак":20,"Обед":20,"Ужин":24,"Перекус":16})
        units = {}
        for d in rows:
            with self.subTest(dish=d["name"]):
                self.assertEqual(d["base_portions"], 2)
                items = d["ingredients"]
                self.assertGreaterEqual(len(items),2)
                self.assertEqual(len({i["name"].lower() for i in items}),len(items))
                for i in items:
                    self.assertGreater(i["amount"], 0)
                    self.assertIn(i["unit"], ("г","мл","шт"))
                    self.assertEqual(units.setdefault(i["name"],i["unit"]), i["unit"])
        self.assertEqual(len(units),85)
