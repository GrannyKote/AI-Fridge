import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from app.services.nutrition import _FOODS, nutrition


def ingredient(name, amount=100, unit="г"):
    return dict(name=name, amount=amount, unit=unit)


class NutritionTests(TestCase):
    def test_catalog_coverage(self):
        data = Path(__file__).parents[1] / "alembic/data"
        dishes = json.loads((data / "dishes_0038.json").read_text(encoding="utf8"))
        dishes += json.loads((data / "dishes_0039.json").read_text(encoding="utf8"))
        names = {item["name"] for d in dishes for item in d["ingredients"]}
        self.assertEqual(len(dishes), 500)
        self.assertEqual(names, set(_FOODS))
        for name, food in _FOODS.items():
            with self.subTest(food=name):
                self.assertGreater(food["fdc_id"], 0)
                self.assertTrue(food["description"])
                self.assertIsInstance(food["allergens"], list)
                for key in ("kcal", "protein", "fat", "carbs"):
                    self.assertTrue(0 <= food[key] <= (900 if key == "kcal" else 100))
        for dish in dishes:
            with self.subTest(dish=dish["name"]):
                result = nutrition(dish["ingredients"], dish["base_portions"])
                self.assertEqual(result["missing"], [])
                self.assertGreater(result["per_portion"]["kcal"], 0)
                self.assertIn("USDA", result["attribution"])

    def test_mixed_units_and_portions(self):
        items = [ingredient("Овсяные хлопья"), ingredient("Молоко", 240, "мл"),
                 ingredient("Банан", 1, "шт")]
        # 100 g dry oats + 244 g milk + 118 g edible banana; round only at the end.
        result = nutrition(items, 2)
        self.assertEqual(result["per_portion"], dict(
            kcal=316.4, protein=11.1, fat=7.4, carbs=53.2,
        ))
        self.assertEqual(result["allergens"], ["глютен", "молоко"])
        self.assertIn("Банан: средний, 118 г", result["assumptions"])

    def test_piece_and_liquid_measures(self):
        cases = {
            "шт": {"Авокадо": 201, "Апельсин": 131, "Банан": 118, "Груша": 178,
                   "Персик": 150, "Яблоко": 182, "Яйца": 50},
            "мл": {"Кефир": 243, "Лимонный сок": 244, "Молоко": 244,
                   "Оливковое масло": 216, "Растительное масло": 218,
                   "Сливки": 240, "Соевый соус": 255, "Кокосовое молоко": 226},
        }
        for unit, weights in cases.items():
            for name, grams in weights.items():
                with self.subTest(name=name):
                    amount = 1 if unit == "шт" else 240
                    actual = nutrition([ingredient(name, amount, unit)], 1)["per_portion"]
                    self.assertIsNotNone(actual)
                    self.assertEqual(actual, nutrition([ingredient(name, grams)], 1)["per_portion"])

    def test_incomplete_recipe_retains_warnings_not_partial_totals(self):
        items = [ingredient("Молоко"), ingredient("молоко"), ingredient("молоко"),
                 ingredient("Яйца", None, "шт"), ingredient("Рис", 1, "мл")]
        result = nutrition(items, 2)
        self.assertIsNone(result["per_portion"])
        self.assertEqual(result["missing"], ["молоко", "Яйца", "Рис"])
        self.assertEqual(result["allergens"], ["молоко", "яйца"])
        with patch.dict(_FOODS["Молоко"], fat=None):
            self.assertIsNone(nutrition(items[:1], 2)["per_portion"])

    def test_missing_or_invalid_amounts(self):
        self.assertIsNone(nutrition([], 1)["per_portion"])
        for value in (None, True, 0, -3, "?", float("inf"), float("nan")):
            self.assertIsNone(nutrition([ingredient("Рис", value)], 2)["per_portion"])
            self.assertIsNone(nutrition([ingredient("Рис")], value)["per_portion"])
        self.assertEqual(nutrition([ingredient("Сода")], 1)["per_portion"]["kcal"], 0)

    def test_possible_allergens_are_deduplicated_and_not_an_all_clear(self):
        names = ["Соевый соус", "Перловая крупа", "Арахисовая паста", "Грецкие орехи",
                 "Филе минтая", "Хумус", "Творог", "Яйца", "Креветки очищенные",
                 "Стебель сельдерея", "Горчица", "Курага"]
        result = nutrition([ingredient(n) for n in names], 1)
        self.assertCountEqual(result["allergens"], [
            "соя", "глютен", "арахис", "орехи", "рыба", "кунжут", "молоко", "яйца",
            "горчица", "сельдерей", "ракообразные", "сульфиты",
        ])
        result = nutrition([ingredient("Рис")], 1)
        self.assertEqual(result["allergens"], [])
        self.assertIn("неполный", result["warning"])
