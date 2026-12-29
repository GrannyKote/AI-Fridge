"""Отдельный процесс с временным PostgreSQL, без настроек рабочей базы."""
import unittest
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

import check_insights_postgres as helpers
from check_planning_postgres import temporary_app


@unittest.skipUnless(__name__ == "__main__", "Только изолированный процесс")
class ProgressTest(unittest.TestCase):
    account = helpers.InsightsTest.account
    setUp = helpers.InsightsTest.setUp
    api = helpers.InsightsTest.api
    buy = helpers.InsightsTest.buy
    undo = helpers.InsightsTest.undo
    endpoint = "/insights/meals"

    def test_scope(self):
        _, other = self.account()
        path = self.path + self.endpoint
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get(path, headers=other).status_code, 403)
        self.assertEqual(self.client.get(path + "?day=9999-12-31", headers=self.auth).status_code, 422)
        result = self.client.get(path + "?day=2027-01-03", headers=self.auth)
        self.assertIn("no-store", result.headers["cache-control"])
        self.assertEqual(result.json()["week"], dict(start="2026-12-28", end="2027-01-03",
                                                     planned=0, completed=0))
        self.assertEqual(result.json()["group_id"], self.gid)

    def test_real_plan_and_undo(self):
        self.buy("Рис", 1, 160, unit="кг")
        def plan():
            return self.api("/meals", name="Гарнир", planned_at=f"{self.day}T12:00",
                            base_portions=2, portions=2,
                            ingredients=[dict(name="Рис", unit="г", amount=250)])["id"]
        mid = plan()
        self.api(f"/meals/{mid}/consume?version=1", amounts=[250], best_before=str(self.day))
        self.client.post(self.path + f"/meals/{plan()}/cancel?version=1", headers=self.auth).raise_for_status()
        meal, = self.api("/meals/leftovers")
        self.api(f"/meals/{mid}/portions", action="eat", amount=2, version=meal["version"])
        data = self.api(self.endpoint)
        self.assertEqual(data["lifetime"], dict(cooked=1, eaten=1))
        self.assertEqual(data["week"]["planned"], 1)
        self.assertEqual(data["week"]["completed"], 1)
        self.assertEqual(data["eaten"], dict(portions=2, grams=None, unknown_weight=2))
        self.undo(next(a["id"] for a in self.api("/stock-actions") if a["kind"] == "meal"))
        after = self.api(self.endpoint)
        self.assertEqual(after["week"]["planned"], 1)
        self.assertEqual(after["week"]["completed"], 0)
        self.assertEqual(after["lifetime"], dict(cooked=0, eaten=0))
        self.assertEqual(after["eaten"]["portions"], 0)

    def test_expired_meal_is_loggable_but_not_a_reminder_save(self):
        yesterday = str(self.day - timedelta(days=1))
        row = self.api("/meals/prepared", name="Каша", total_g=325, serving_g=200,
                       best_before=yesterday)
        path = f"/meals/{row['id']}/portions"
        body = dict(version=row["version"], action="eat", amount=1)
        failed = self.client.post(self.path + path, headers=self.auth, json=dict(body, saved_by_reminder=True))
        self.assertEqual(failed.status_code, 422)
        result = self.api(path, **body)
        self.assertEqual((result["best_before"], result["remaining_g"], result["eaten_today"]),
                         (yesterday, 125, 1))
        self.assertEqual(self.client.post(self.path + path, headers=self.auth, json=body).status_code, 409)
        self.api(path, action="discard", amount=1, version=result["version"])
        final, = self.api("/meals/leftovers?include_today=true")
        self.assertEqual((final["remaining"], final["eaten_today"], final["discarded_today"]), (0, 1, 1))
        report = self.api(self.endpoint)
        self.assertEqual((report["eaten"]["grams"], report["discarded"]["grams"]), (200, 125))
        for key in ("at_risk", "near_expiry", "saved_by_reminder"):
            self.assertEqual(report[key]["portions"], 0)

    def test_expired_portions_from_plan_do_not_consume_ingredients_twice(self):
        self.buy("Рис", 500, 80)
        meal = self.api("/meals", name="Рисовая каша", planned_at=f"{self.day}T08:00",
                        portions=2, ingredients=[dict(name="Рис", unit="г", amount=100)])
        path = f"/meals/{meal['id']}"
        cooked = self.api(f"{path}/consume?version={meal['version']}", amounts=[100],
                          total_g=325, serving_g=200, best_before=str(self.day), slot="Завтрак")
        self.assertFalse(cooked["prepared_only"])
        self.assertEqual(float(self.api("/products")[0]["remaining"]), 400)
        # Срок уточнили после готовки, не меняя часы сервера.
        yesterday = str(self.day - timedelta(days=1))
        portions = path + "/portions"
        self.api(portions, action="count", version=cooked["version"], amount=2,
                 total_g=325, serving_g=200, best_before=yesterday, slot="Завтрак", daily=1)
        row, = self.api("/meals/leftovers?include_today=true")
        self.assertEqual((row["id"], row["remaining_g"]), (meal["id"], 325))
        eaten = self.api(portions, action="eat", amount=1, version=row["version"])
        self.assertEqual((eaten["remaining_g"], eaten["best_before"]), (125, yesterday))
        self.api(portions, action="discard", amount=1, version=eaten["version"])
        final, = self.api("/meals/leftovers?include_today=true")
        self.assertEqual((final["remaining"], final["eaten_today"], final["discarded_today"]), (0, 1, 1))
        self.assertEqual(float(self.api("/products")[0]["remaining"]), 400)
        report = self.api(self.endpoint)
        self.assertEqual((report["week"]["planned"], report["week"]["completed"]), (1, 1))
        self.assertEqual((report["eaten"]["grams"], report["discarded"]["grams"]), (200, 125))
        self.assertEqual(report["saved_by_reminder"]["portions"], 0)

    def test_prepared_and_partial(self):
        row = self.api("/meals/prepared", name="Суп", total_g=650, serving_g=300,
                       best_before=str(self.day + timedelta(days=1)))
        path = f"/meals/{row['id']}/portions"
        row = self.api(path, version=row["version"], action="eat", amount=2, saved_by_reminder=True)
        data = self.api(self.endpoint)
        self.assertEqual(data["week"]["planned"], 0)
        self.assertEqual(data["lifetime"], dict(cooked=0, eaten=1))
        self.assertEqual(data["at_risk"]["grams"], 50)
        self.assertEqual(data["near_expiry"]["grams"], 600)
        self.assertEqual(data["saved_by_reminder"], dict(portions=2, grams=600, unknown_weight=0))
        self.assertEqual(data["risk_items"][0]["name"], "Суп")
        self.api(path, version=row["version"], action="discard", amount=1)
        data = self.api(self.endpoint)
        self.assertEqual(data["risk_items"], [])
        self.assertEqual(data["discarded"]["grams"], 50)
        self.assertEqual(data["discarded_cost"], dict(amount=None, priced=0, missing=1))
        self.assertEqual(data["eaten"]["grams"], 600)

    def cook(self, *, weighted=True):
        meal = self.api("/meals", name="Гарнир", planned_at=f"{self.day}T12:00",
                        base_portions=4, portions=4,
                        ingredients=[dict(name=name, unit="г", amount=200) for name in ("Рис", "Гречка")])
        weights = dict(total_g=600, serving_g=150) if weighted else {}
        self.api(f"/meals/{meal['id']}/consume?version=1", amounts=[400, 100],
                 best_before=str(self.day), **weights)
        row = next(item for item in self.api("/meals/leftovers") if item["id"] == meal["id"])
        return f"/meals/{meal['id']}/portions", row["version"]

    def test_discard_value_and_undo(self):
        # Фактически списано 0,4 кг по 200 ₽ за кг и 100 г из 200 г за 80 ₽.
        self.buy("Рис", 1, 200, unit="кг")
        self.buy("Гречка", 200, 80)
        path, version = self.cook()
        action = next(a["id"] for a in self.api("/stock-actions") if a["kind"] == "meal")
        before = self.api(self.report)
        self.assertEqual(before["food"]["amount"], 120)
        # Сверка не заменяет исходный выход 600 г остатком 300 г.
        row = self.api(path, action="count", amount=2, version=version, total_g=300,
                       serving_g=150, best_before=str(self.day))
        self.api(path, action="discard", amount=1, version=row["version"])
        data = self.api(self.endpoint)
        self.assertEqual(data["discarded"]["grams"], 150)
        self.assertEqual(data["discarded_cost"], dict(amount=30, priced=1, missing=0))
        after = self.api(self.report)
        for metric in ("spending", "food", "waste"):
            self.assertEqual(before[metric], after[metric])
        previous = self.api(self.endpoint + "?day=" + str(self.day - timedelta(days=7)))
        self.assertEqual(previous["discarded_cost"], dict(amount=None, priced=0, missing=0))
        self.undo(action)
        self.assertEqual(self.api(self.endpoint)["discarded_cost"], dict(amount=None, priced=0, missing=0))

    def test_missing_price_and_unknown_yield(self):
        self.buy("Рис", 1, 200, unit="кг")
        self.buy("Гречка", 100, None)
        path, version = self.cook()
        self.api(path, action="discard", amount=1, version=version)
        self.assertEqual(self.api(self.endpoint)["discarded_cost"], dict(amount=None, priced=0, missing=1))
        self.buy("Гречка", 100, 40)
        path, version = self.cook(weighted=False)
        # Даже когда вес известен после сверки, исходный выход не определён.
        row = self.api(path, action="count", amount=2, version=version, total_g=300,
                       serving_g=150, best_before=str(self.day))
        self.api(path, action="discard", amount=1, version=row["version"])
        self.assertEqual(self.api(self.endpoint)["discarded_cost"], dict(amount=None, priced=0, missing=2))

    def test_free_and_mixed_costs(self):
        self.buy("Рис", 1, 0, unit="кг")
        self.buy("Гречка", 100, 0)
        path, version = self.cook()
        self.api(path, action="discard", amount=1, version=version)
        self.assertEqual(self.api(self.endpoint)["discarded_cost"], dict(amount=0, priced=1, missing=0))
        row = self.api("/meals/prepared", name="Каша", total_g=525, serving_g=200,
                       best_before=str(self.day))
        self.api(f"/meals/{row['id']}/portions", action="discard", amount=3, version=row["version"])
        self.assertEqual(self.api(self.endpoint)["discarded_cost"], dict(amount=0, priced=1, missing=1))

    def test_shared_schedule_two_clients_no_double_count(self):
        _, second = self.account()
        code = self.client.post(self.path + "/family/invitations", headers=self.auth
                                ).raise_for_status().json()["code"]
        self.client.post("/api/families/join", headers=second,
                         json=dict(code=code, group_id=self.gid)).raise_for_status()
        people = {p["role"]: p["user_id"] for p in self.api("/family")["members"]}
        a, b = people["owner"], people["member"]
        row = self.api("/meals/prepared", name="Каша", total_g=525, serving_g=200, daily=2,
                       best_before=str(self.day + timedelta(days=1)),
                       allocations=[dict(user_id=a, daily=1, slot="Завтрак"),
                                    dict(user_id=b, daily=1, slot="Ужин")])
        action = f"/meals/{row['id']}/portions"
        first = self.api(action, version=row["version"], action="eat", amount=1,
                         eat_for=a, saved_by_reminder=True)
        self.assertEqual(first["remaining_g"], 325)
        dinner = dict(version=row["version"], action="eat", amount=1, eat_for=b)
        # На втором устройстве ещё открыт старый план. Повтор после обновления.
        self.assertEqual(self.client.post(self.path + action, headers=second, json=dinner).status_code, 409)
        current, = self.client.get(self.path + "/meals/leftovers", headers=second).raise_for_status().json()
        self.assertEqual(current, first)
        dinner["version"] = current["version"]
        result = self.client.post(self.path + action, headers=second, json=dinner).raise_for_status().json()
        self.assertEqual(result["eaten_by_today"], {str(a): 1, str(b): 1})
        self.assertEqual(result["remaining_g"], 125)
        report = self.api(self.endpoint)
        self.assertEqual(report["week"]["planned"], 0)
        self.assertEqual(report["eaten"]["grams"], 400)
        self.assertEqual(report["near_expiry"]["grams"], 400)
        self.assertEqual(report["saved_by_reminder"]["grams"], 200)
        self.assertEqual(report["at_risk"]["grams"], 125)
        self.assertEqual(report["eaten"]["grams"] + report["at_risk"]["grams"], 525)

    def test_dates_and_snapshot(self):
        from app.services.meal_progress import summarize
        today = date(2027, 1, 3)
        event = dict(action="eat", amount=1, at="2026-12-27T21:00:00Z", grams=50,
                     best_before="2026-12-29", saved_by_reminder=True)
        stock = dict(remaining=2, best_before="2027-01-02", changes=[
            event, dict(event, at="2026-12-27T20:59:59Z"), dict(event, action="count"),
            dict(event, best_before=None, grams=None), dict(event, best_before="2026-12-30"),
            dict(event, best_before="2026-12-28", saved_by_reminder="true"),
            dict(event, undone_at="2026-12-29T12:00:00Z")])
        rows = [(datetime(2026, 12, 1), "Рис", dict(portions=stock), active) for active in (True, False)]
        data = summarize(rows, today, date(2026, 12, 28), today)
        self.assertEqual(data["lifetime"], dict(cooked=1, eaten=5))
        self.assertEqual(data["week"]["planned"], 0)
        self.assertEqual(data["eaten"], dict(portions=4, grams=150, unknown_weight=1))
        self.assertEqual(data["unknown_expiry"], 1)
        self.assertEqual(data["near_expiry"]["portions"], 2)
        self.assertEqual(data["saved_by_reminder"]["portions"], 1)
        self.assertEqual(data["at_risk"]["portions"], 0)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        ProgressTest.client = client
        unittest.main()
