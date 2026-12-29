"""VOICE. Из backend отдельным процессом: PYTHONPATH=. python -B tests/check_food_log_postgres.py."""
import os
import secrets
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from check_planning_postgres import temporary_app


class FoodLogFixtures:
    def register(self):
        result = self.client.post("/api/auth/register", json=dict(
            login="voice" + secrets.token_hex(5), password=secrets.token_urlsafe(18)))
        result.raise_for_status()
        user = result.json()
        return user["id"], user["groups"][0]["id"], {"Authorization": "Bearer " + user["token"]}

    def setUp(self):
        self.uid, self.gid, self.owner = self.register()
        self.group = f"/api/groups/{self.gid}"
        self.log = self.group + "/food-log"
        today = datetime.now(ZoneInfo("Europe/Moscow")).date()
        self.day = today.isoformat()
        self.yesterday = (today - timedelta(days=1)).isoformat()
        self.tomorrow = (today + timedelta(days=1)).isoformat()
        self.units = {r["name"]: r["id"] for r in self.client.get("/api/units", headers=self.owner).json()}

    def api(self, path, **body):
        result = self.client.request("POST" if body else "GET", self.group + path,
                                     headers=self.owner, json=body or None)
        self.assertTrue(result.is_success, (path, result.status_code, result.text[:300]))
        return result.json()

    def history(self, day=None, actor=None):
        result = self.client.get(self.log, params={"day": day or self.day}, headers=actor or self.owner)
        self.assertEqual(result.status_code, 200, result.text[:300])
        self.assertIn("no-store", result.headers["cache-control"])
        return result.json()

    def submit(self, body, status=200, actor=None, *, expired=False):
        result = self.client.post(self.log, headers=actor or self.owner, json=body)
        self.assertEqual(result.status_code, status, result.text[:300])
        if status == 200:
            self.assertEqual(result.headers.get("X-Food-Log-Warning"), "expired" if expired else None)
            self.assertEqual(set(result.json()), {"operation_id", "day", "slot", "action", "member_id",
                                                  "items", "can_undo"})
            self.assertIs(result.json()["can_undo"], True)
        return result.json()

    def entry(self, *items, **changes):
        return dict(operation_id=str(uuid4()), day=self.day, slot="Обед", action="eat",
                    member_id=None, items=list(items)) | changes

    def product(self, *, expiry=None, amount=150, quantity=500, unit="г", name="Рис"):
        lot = self.api("/products", name=name, category="Крупы и макароны", quantity=quantity,
                       unit_id=self.units[unit], price=100, best_before=expiry)
        return dict(kind="product", id=lot["id"], amount=amount, expected=lot["remaining"],
                    unit=lot["unit"], best_before=lot["best_before"])

    def prepared(self, **changes):
        data = dict(name="Каша", total_g=525, serving_g=200, best_before=self.tomorrow) | changes
        return self.portion(self.api("/meals/prepared", **data))

    @staticmethod
    def portion(row, amount=1):
        return dict(kind="meal", id=row["id"], amount=amount, version=row["version"])

    def leftovers(self):
        return self.api("/meals/leftovers?include_today=true")

    def snapshot(self):
        return (self.api("/products"), self.leftovers(), self.history(),
                self.api("/stock-actions"), self.api("/insights/meals?day=" + self.day))


@unittest.skipUnless(__name__ == "__main__", "Только отдельный процесс с временным PostgreSQL")
class FoodLogTest(FoodLogFixtures, unittest.TestCase):
    def test_mixed_entry_replay_discard_and_day_summary(self):
        # Запись уже состоявшегося факта допускается и после истечения срока.
        lot = self.product(expiry=self.yesterday)
        meal = self.prepared(best_before=self.yesterday)
        body = self.entry(lot, dict(meal, amount=2), slot="Завтрак")
        first = self.submit(body, expired=True)
        for key in ("operation_id", "day", "slot", "action", "member_id"):
            self.assertEqual(first[key], body[key])
        self.assertEqual(len(first["items"]), 2)
        items = {row["kind"]: row for row in first["items"]}
        for kind, expected in (
            ("product", dict(id=lot["id"], name="Рис", amount=150, unit="г")),
            ("meal", dict(id=meal["id"], name="Каша", amount=2, unit="порц.", grams=400)),
        ):
            self.assertEqual({k: items[kind][k] for k in expected}, expected)
        self.assertEqual(self.api("/products")[0]["remaining"], 350)
        row, = self.leftovers()
        self.assertEqual((row["remaining"], row["remaining_g"], row["eaten_today"]), (1, 125, 2))
        self.assertEqual(row["version"], meal["version"] + 1)
        self.assertEqual(self.history(), [first])
        self.assertEqual(self.history(self.yesterday), [])

        second = self.submit(self.entry(dict(lot, expected=350, amount=100), self.portion(row),
                                        action="discard", slot="Любое время"), expired=True)
        self.assertEqual(second["action"], "discard")
        self.assertEqual(next(r["grams"] for r in second["items"] if r["kind"] == "meal"), 125)
        after = self.snapshot()
        self.assertEqual(self.submit(body, expired=True), first)
        self.submit(dict(body, slot="Перекус"), 409)
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(self.history(), [second, first])
        self.assertEqual(self.api("/products")[0]["remaining"], 250)
        self.assertEqual(self.api("/meals/leftovers"), [])
        closed, = self.leftovers()
        self.assertEqual((closed["remaining"], closed["remaining_g"], closed["eaten_today"],
                          closed["discarded_today"]), (0, 0, 2, 1))
        summary = self.api("/insights/meals?day=" + self.day)
        self.assertEqual(summary["eaten"], dict(portions=2, grams=400, unknown_weight=0))
        self.assertEqual(summary["discarded"], dict(portions=1, grams=125, unknown_weight=0))
        self.assertEqual(summary["saved_by_reminder"]["portions"], 0)
        costs = self.api(f"/insights?start={self.day}&end={self.day}")
        self.assertEqual((costs["food"]["amount"], costs["waste"]["amount"]), (30, 20))

    def test_stale_line_rolls_back_whole_batch(self):
        lot = self.product()
        meal = self.prepared()
        another = self.product(name="Гречка", expiry=self.tomorrow)
        before = self.snapshot()
        body = self.entry(lot, meal, another)
        for bad in (dict(another, expected=499), dict(another, unit="кг"),
                    dict(another, best_before=self.day), dict(another, amount=501)):
            with self.subTest(item=bad):
                self.submit(dict(body, items=[lot, meal, bad]), 409)
                self.assertEqual(self.snapshot(), before)
        self.submit(dict(body, items=[lot, dict(meal, version=meal["version"]+1)]), 409)
        self.assertEqual(self.snapshot(), before)
        # Ошибка не должна занимать ключ операции или менять ожидаемые остатки.
        accepted = self.submit(body)
        self.assertEqual(len(accepted["items"]), 3)
        self.assertEqual(self.history(), [accepted])
        self.assertEqual(sorted(r["remaining"] for r in self.api("/products")), [350, 350])
        self.assertEqual(self.leftovers()[0]["remaining_g"], 325)
        self.submit(self.entry(lot), 409)
        self.submit(self.entry(meal), 409)
        self.assertEqual(self.history(), [accepted])

    def test_validation_and_moscow_business_day(self):
        lot = self.product()
        meal = self.prepared()
        before = self.snapshot()
        for day in (self.yesterday, self.tomorrow):
            self.submit(self.entry(lot, day=day), 409)
        for invalid in (self.entry(), self.entry(lot, lot), self.entry(meal, meal),
                        self.entry(lot, operation_id="not-a-uuid"),
                        self.entry(dict(lot, amount=0)), self.entry(dict(lot, amount=-1)),
                        self.entry(dict(meal, amount=1.5)), self.entry(dict(meal, amount=0)),
                        self.entry(lot, slot="Ночь"), self.entry(lot, action="discard", member_id=self.uid)):
            with self.subTest(invalid=invalid):
                self.submit(invalid, 422)
        self.assertEqual(self.snapshot(), before)

    @unittest.skipUnless(hasattr(time, "tzset"), "Смена часового пояса тестового процесса требует tzset")
    def test_late_moscow_dinner_on_utc_server(self):
        # В таблицах расхода время локальное без зоны, но границы сводки московские.
        previous = os.environ.get("TZ")
        try:
            os.environ["TZ"] = "UTC"
            time.tzset()
            lot = self.product()
            evening = datetime.fromisoformat(self.day + "T23:30:00").replace(tzinfo=ZoneInfo("Europe/Moscow"))
            with patch("app.routers.food_log.datetime") as clock:
                clock.now.return_value = evening
                entry = self.submit(self.entry(lot, slot="Ужин"))
            self.assertEqual(self.history(), [entry])
            today = self.api(f"/insights?start={self.day}&end={self.day}")
            tomorrow = self.api(f"/insights?start={self.tomorrow}&end={self.tomorrow}")
            self.assertEqual(today["food"]["amount"], 30)
            self.assertIsNone(tomorrow["food"]["amount"])
        finally:
            if previous is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = previous
            time.tzset()

    def test_one_visible_product_distributes_across_lots(self):
        first = self.product(quantity=100, expiry=self.day)
        second = self.product(quantity=225, expiry=self.day)
        visible, = self.api("/products")
        self.assertEqual((visible["id"], visible["remaining"]), (first["id"], 325))
        self.submit(self.entry(second), 409)
        self.submit(self.entry(first), 409)
        self.assertEqual(self.history(), [])
        body = self.entry(dict(first, amount=175, expected=325))
        accepted = self.submit(body)
        item, = accepted["items"]
        self.assertEqual((item["id"], item["amount"]), (first["id"], 175))
        remaining, = self.api("/products")
        self.assertEqual((remaining["id"], remaining["remaining"]), (second["id"], 150))
        lines = [line for action in self.api("/stock-actions") if action["kind"] == "consumption"
                 for line in action["lines"]]
        self.assertCountEqual([(line["lot"], float(line["amount"])) for line in lines],
                              [(first["id"], 100), (second["id"], 75)])
        self.assertTrue(all(line["food_log"] for line in lines))
        # При повторе исходная видимая партия уже исчерпана.
        self.assertEqual(self.submit(body), accepted)
        discarded = self.submit(self.entry(dict(second, amount=150, expected=150), action="discard"))
        self.assertEqual(self.api("/products"), [])
        self.assertEqual(self.history(), [discarded, accepted])
        waste, = [action for action in self.api("/stock-actions") if action["kind"] == "waste"]
        self.assertTrue(waste["lines"][0]["food_log"])
        result = self.client.post(self.group + f"/stock-actions/{waste['id']}/undo", headers=self.owner)
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.api("/products"), [])

    def test_members_and_family_scope(self):
        member_id, _, member = self.register()
        other_id, other_group, other = self.register()
        invitation = self.client.post(self.group + "/family/invitations", headers=self.owner)
        invitation.raise_for_status()
        self.client.post("/api/families/join", headers=member, json={
            "code": invitation.json()["code"], "group_id": self.gid}).raise_for_status()
        meal = self.prepared(allocations=[dict(user_id=member_id, daily=1, slot="Обед")])
        lot = self.product()
        body = self.entry(lot, meal, member_id=member_id)
        self.assertEqual(self.client.get(self.log, params={"day": self.day}).status_code, 401)
        self.assertEqual(self.client.get(self.log, params={"day": self.day}, headers=other).status_code, 403)
        self.submit(body, 403, actor=other)
        self.submit(self.entry(lot, member_id=other_id), 422)
        self.submit(self.entry(lot, meal, member_id=self.uid), 422)
        self.submit(self.entry(lot, meal), 422)
        self.assertEqual(self.history(), [])
        self.assertEqual(self.api("/products")[0]["remaining"], 500)
        self.assertEqual(self.leftovers()[0]["remaining_g"], 525)
        row = self.submit(body)
        self.assertEqual(row["member_id"], member_id)
        self.submit(body, 409, actor=member)
        self.assertEqual(self.history(actor=member), [dict(row, can_undo=False)])
        self.assertEqual(self.leftovers()[0]["eaten_by_today"], {str(member_id): 1})
        own_log = f"/api/groups/{other_group}/food-log"
        for foreign in (dict(lot, expected=350), self.portion(self.leftovers()[0])):
            result = self.client.post(own_log, headers=other, json=self.entry(foreign))
            self.assertEqual(result.status_code, 409)
        self.assertEqual(self.client.get(own_log, headers=other, params={"day": self.day}).json(), [])
        self.assertEqual(self.history(), [row])
        self.assertEqual(self.api("/products")[0]["remaining"], 350)
        self.assertEqual(self.leftovers()[0]["remaining_g"], 325)
        extra = self.submit(self.entry(dict(lot, expected=350, amount=50)), actor=member)
        self.assertEqual(self.history(), [dict(extra, can_undo=False), row])
        self.assertEqual(self.api("/products")[0]["remaining"], 300)

    def test_concurrent_replays_and_competing_operations(self):
        def parallel(*bodies):
            barrier = Barrier(len(bodies))

            def send(body):
                barrier.wait(timeout=10)
                return self.client.post(self.log, headers=self.owner, json=body)

            with ThreadPoolExecutor(max_workers=len(bodies)) as pool:
                return list(pool.map(send, bodies))

        lot = self.product(quantity=1, amount=0.25, unit="кг")
        body = self.entry(lot, self.prepared(), slot="Перекус")
        a, b = parallel(body, body)
        self.assertEqual((a.status_code, b.status_code), (200, 200))
        self.assertEqual(a.json(), b.json())
        self.assertEqual(self.history(), [a.json()])
        self.assertEqual(self.api("/products")[0]["remaining"], 0.75)
        self.assertEqual(self.leftovers()[0]["remaining_g"], 325)
        fresh = dict(lot, expected=0.75)
        results = parallel(self.entry(fresh), self.entry(fresh, slot="Ужин"))
        self.assertCountEqual([r.status_code for r in results], [200, 409])
        self.assertEqual(self.api("/products")[0]["remaining"], 0.5)
        self.assertEqual(len(self.history()), 2)

    def test_logged_meal_does_not_consume_ingredients_twice(self):
        lot = self.product(expiry=self.tomorrow)
        plan = self.api("/meals", name="Гарнир", portions=2, planned_at=self.day + "T12:00",
                        ingredients=[dict(name="Рис", amount=100, unit="г")])
        cooked = self.api(f"/meals/{plan['id']}/consume?version={plan['version']}",
                          amounts=[100], best_before=self.tomorrow)
        self.assertEqual(self.api("/products")[0]["remaining"], 400)
        self.submit(self.entry(self.portion(cooked), dict(lot, amount=50, expected=400), slot="Ужин"))
        self.assertEqual(self.api("/products")[0]["remaining"], 350)
        self.assertEqual(self.leftovers()[0]["remaining"], 1)
        self.assertEqual(self.api("/insights/meals?day=" + self.day)["eaten"],
                         dict(portions=1, grams=None, unknown_weight=1))
        # Отмена приготовления или одной строки не должна разорвать общую запись.
        before = self.snapshot()
        actions = self.api("/stock-actions")
        self.assertTrue(any(a["kind"] == "meal" for a in actions))
        self.assertTrue(any(a["kind"] == "consumption" for a in actions))
        for action in actions:
            if action["kind"] != "manual":
                result = self.client.post(self.group + f"/stock-actions/{action['id']}/undo", headers=self.owner)
                self.assertEqual(result.status_code, 409)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        FoodLogTest.client = client
        unittest.main(verbosity=2)
