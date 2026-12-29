"""9.5.C. Запуск из backend отдельным процессом с одноразовой PostgreSQL."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from fastapi.testclient import TestClient

import check_insights_postgres as helpers
from check_planning_postgres import temporary_app


@unittest.skipUnless(__name__ == "__main__", "Только во временной БД")
class RepeatMeals(unittest.TestCase):
    account = helpers.InsightsTest.account
    setUp = helpers.InsightsTest.setUp
    api = helpers.InsightsTest.api
    buy = helpers.InsightsTest.buy
    undo = helpers.InsightsTest.undo

    def test_double_click_retry_and_family_scope(self):
        data = dict(name="Каша", total_g=525, serving_g=200, best_before=str(self.day),
                    operation_id="prepared_123456789")
        barrier = Barrier(2)
        def submit(_):
            barrier.wait(timeout=10)
            return self.api("/meals/prepared", **data)
        with ThreadPoolExecutor(2) as workers:
            first, second = workers.map(submit, range(2))
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(self.api("/meals/leftovers"), [first])
        self.api(f"/meals/{first['id']}/portions", action="eat", amount=3, version=1,
                 saved_by_reminder=True)
        self.assertEqual(self.api("/meals/leftovers"), [])
        closed, = self.api("/meals/leftovers?include_today=true")
        self.assertEqual((closed["remaining"], closed["eaten_today"], closed["discarded_today"]), (0, 3, 0))
        self.assertEqual(self.api("/meals/prepared", **data)["remaining"], 0)
        self.assertEqual(self.api("/meals/recent"), [
            dict(id=first["id"], name="Каша", total_g=525, serving_g=200)])
        for changes, expected in [(dict(total_g=610), 409), (dict(best_before=None), 422),
                                  (dict(best_before=""), 422), (dict(operation_id="bad"), 422)]:
            r = self.client.post(self.path + "/meals/prepared", headers=self.auth, json=data | changes)
            self.assertEqual(r.status_code, expected)
        self.assertEqual(self.api("/meals/leftovers"), [])
        gid, other = self.account()
        self.assertEqual(self.client.get(self.path + "/meals/recent", headers=other).status_code, 403)
        path = f"/api/groups/{gid}/meals"
        self.assertEqual(self.client.get(path + "/recent", headers=other).json(), [])
        created = self.client.post(path + "/prepared", headers=other, json=data)
        self.assertEqual(created.status_code, 201)
        self.assertNotEqual(created.json()["id"], first["id"])

    def test_recipe_repeat_uses_yield_not_balance_or_ingredients(self):
        self.buy("Рис", 1, 160, unit="кг")
        meal = self.api("/meals", name="Гарнир", planned_at=f"{self.day}T12:00",
                        portions=3, ingredients=[dict(name="Рис", unit="г", amount=250)])
        self.assertEqual(self.api("/meals/recent"), [])
        self.api(f"/meals/{meal['id']}/consume?version=1", amounts=[250], total_g=525,
                 serving_g=200, best_before=str(self.day))
        self.api(f"/meals/{meal['id']}/portions", action="count", amount=1, version=2,
                 total_g=100, serving_g=100, best_before=str(self.day))
        self.api(f"/meals/{meal['id']}/portions", action="eat", amount=1, version=3,
                 saved_by_reminder=True)
        draft, = self.api("/meals/recent")
        self.assertEqual(draft, dict(id=meal["id"], name="Гарнир", total_g=525, serving_g=200))
        before = self.api("/products")
        action = next(a["id"] for a in self.api("/stock-actions") if a["kind"] == "meal")
        path = self.path + "/meals/prepared"
        self.assertEqual(self.client.post(path, headers=self.auth, json=dict(
            name=draft["name"], total_g=525, serving_g=200)).status_code, 422)
        self.assertEqual(self.api("/meals/leftovers"), [])
        repeat = self.api("/meals/prepared", name=draft["name"], total_g=600, serving_g=150,
                          best_before=str(self.day + timedelta(days=1)))
        self.assertEqual((repeat["remaining"], repeat["eaten_today"], repeat["allocations"]), (4, 0, []))
        self.assertEqual(self.api("/products"), before)
        self.assertEqual(self.api("/insights/meals")["saved_by_reminder"]["portions"], 1)
        self.assertEqual(self.api("/meals/recent"), [
            dict(id=repeat["id"], name="Гарнир", total_g=600, serving_g=150)])
        self.undo(action)
        self.assertEqual(self.api("/meals/recent")[0]["id"], repeat["id"])


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        RepeatMeals.client = client
        unittest.main()
