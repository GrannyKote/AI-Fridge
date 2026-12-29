"""PD-39/40: одна сверка, несколько потребностей и разные размерности."""
import unittest
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

from app.schemas import PackageInput
from app.services.packages import contents
from app.services.plan_check import checks


def allocation(portions, unit, amount, until="2030-04-02", *, state="confirmed"):
    rows, meals = [], {}
    for mid, day, quantity, ingredient_unit in portions:
        meals[mid] = SimpleNamespace(
            planned_at=datetime(2030, 4, day), version=1, cancelled=False, consumption=None,
            current=dict(portions=2, base_portions=2, ingredients=[
                dict(name="Рис", amount=quantity, unit=ingredient_unit)]))
        rows.append(dict(id=mid, meal_source=dict(
            ingredient=" РИС ", unit=unit, versions={str(mid): 1})))
    review = SimpleNamespace(stock_snapshot="", detail=dict(
        state=state, amount=amount, best_before=until))
    return checks(rows, meals, {("рис", unit): review}, {}, "2030-04-02")


class AllocationBoundaries(unittest.TestCase):
    def test_one_pool_even_when_rows_arrive_in_reverse_order(self):
        rows = [(2, 2, 360, "г"), (1, 2, 0.36, "кг")]
        for order in (rows, rows[::-1]):
            with self.subTest(order=order):
                result = allocation(order, "г", 100)
                self.assertIn("Не хватает 260 г", result[1])
                self.assertIn("Не хватает 360 г", result[2])

    def test_date_inclusive_not_reusable_tomorrow_or_if_expired_today(self):
        rows = [(3, 3, 0.2, "л"), (4, 2, 100, "мл")]
        result = allocation(rows, "мл", 500)
        self.assertIn("Запаса хватает", result[4])
        self.assertIn("Не хватает 200 мл", result[3])
        past = allocation([(1, 1, 2, "шт")], "шт", 2, "2030-04-01")
        self.assertIn("Не хватает 2 шт", past[1])

    def test_unknown_not_equivalent_to_zero(self):
        rows = [(1, 2, 2, "шт")]
        for state, amount in (("unknown", None), ("stale", None), ("confirmed", 2)):
            with self.subTest(state=state):
                text = allocation(rows, "шт", amount, None, state=state)[1]
                self.assertIn("Уточните остаток", text)
                self.assertNotIn("Не хватает", text)
        self.assertIn("Не хватает 2 шт", allocation(rows, "шт", 0, None)[1])

    def test_incompatible_measurement_does_not_take_from_pool(self):
        result = allocation([(1, 2, 2, "шт"), (2, 2, 10, "г")], "г", 10)
        self.assertIn("Проверьте состав", result[1])
        self.assertIn("Запаса хватает", result[2])

    def test_package_contents_not_package_count(self):
        for size, unit, count, target, expected in [
            ("0.125", "кг", 3, "г", "375"), ("250", "г", 3, "кг", "0.75"),
            ("0.33", "л", 3, "мл", "990"), ("200", "мл", 6, "л", "1.2"),
            ("6", "шт", 2, "шт", "12"),
        ]:
            with self.subTest(unit=unit, target=target):
                pack = PackageInput(size=size, count=count, unit=unit)
                self.assertEqual(contents(pack, target)[2], Decimal(expected))
        for size, unit, target in [(1, "л", "г"), (1, "шт", "мл"),
                                   (1, "уп", "шт"), ("0.5", "шт", "шт")]:
            with self.subTest(unit=unit, target=target), self.assertRaises(ValueError):
                contents(PackageInput(size=size, count=2, unit=unit), target)
