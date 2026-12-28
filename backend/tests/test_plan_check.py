from datetime import datetime
from types import SimpleNamespace
import unittest

from app.services.plan_check import checks


class SharedReview(unittest.TestCase):
    def calculate(self, amount=100, until="2030-01-04", snapshot=""):
        meals = {mid: SimpleNamespace(cancelled=False, consumption=None, version=1,
            planned_at=datetime(2030,1,day), current=dict(portions=2, base_portions=2,
            ingredients=[dict(name="Рис", unit="кг", amount=0.36)]))
            for mid,day in [(1,3),(2,1),(3,4)]}
        rows = [dict(id=5,meal_source=None)] + [dict(id=i,meal_source=dict(
            ingredient="  РИС ", unit="г", versions={str(mid):1 for mid in ids}))
            for i,ids in [(1,[1]),(2,[2,3])]]
        review = SimpleNamespace(stock_snapshot=snapshot,
            detail=dict(state="confirmed", amount=amount, best_before=until))
        return checks(rows, meals, {("рис","г"):review}, {}, "2030-01-01")

    def test_shared_stock_once(self):
        result = self.calculate()
        self.assertNotIn(5, result)
        self.assertIn("Не хватает 360 г",result[1])
        self.assertIn("Не хватает 620 г",result[2])

    def test_interleaved_dates(self):
        result = self.calculate(500)
        self.assertIn("Не хватает 220 г", result[1])
        self.assertIn("Не хватает 360 г", result[2])

    def test_expired_and_stale(self):
        result = self.calculate(1000,"2030-01-02")
        self.assertTrue(all("Не хватает 360 г" in v for v in result.values()))
        self.assertTrue(all("Уточните остаток" in v for v in self.calculate(snapshot="old").values()))
