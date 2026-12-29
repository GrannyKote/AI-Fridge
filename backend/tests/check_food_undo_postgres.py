"""VOICE-10. Из backend: PYTHONPATH=. python -B tests/check_food_undo_postgres.py."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from check_food_log_postgres import FoodLogFixtures
from check_planning_postgres import temporary_app


@unittest.skipUnless(__name__ == "__main__", "Только отдельный процесс с временным PostgreSQL")
class FoodUndoTest(FoodLogFixtures, unittest.TestCase):
    def undo(self, row, status=200, *, actor=None, log=None):
        operation = row["operation_id"]
        result = self.client.post(f"{log or self.log}/{operation}/undo",
                                  headers=self.owner if actor is None else actor)
        self.assertEqual(result.status_code, status, result.text[:300])
        if status == 200:
            self.assertEqual(result.json(), {"operation_id": operation, "undone": True})

    def costs(self):
        report = self.api(f"/insights?start={self.day}&end={self.day}")
        return report["food"]["amount"], report["waste"]["amount"]

    def test_restore_all_lots_and_personal_portions(self):
        first = self.product(quantity=100)
        self.product(quantity=225)
        second = self.product(name="Гречка", amount=500)
        meal = self.prepared(allocations=[dict(user_id=self.uid, daily=1, slot="Обед")])
        products = self.api("/products")
        summary = self.api("/insights/meals?day=" + self.day)
        body = self.entry(dict(first, expected=325, amount=175), second, meal, member_id=self.uid)
        row = self.submit(body)
        self.assertEqual(self.api("/products")[0]["remaining"], 150)
        self.assertEqual(self.leftovers()[0]["eaten_by_today"], {str(self.uid): 1})
        self.assertGreater(self.costs()[0], 0)
        self.undo(row)
        self.assertEqual(self.history(), [])
        self.assertEqual(self.api("/products"), products)
        restored, = self.leftovers()
        self.assertEqual((restored["remaining"], restored["remaining_g"]), (3, 525))
        self.assertEqual(restored["eaten_today"], 0)
        self.assertFalse(restored["eaten_by_today"])
        self.assertGreater(restored["version"], meal["version"] + 1)
        self.assertEqual(self.api("/insights/meals?day=" + self.day), summary)
        self.assertEqual(self.costs(), (None, None))
        after = self.snapshot()
        self.undo(row)
        self.submit(body, 409)
        self.submit(dict(body, operation_id=str(uuid4())), 409)  # Старая версия блюда.
        self.assertEqual(self.snapshot(), after)

    def test_undo_discard_keeps_previous_eating_and_last_125g(self):
        lot = self.product()
        meal = self.prepared()
        earlier = self.submit(self.entry(lot, dict(meal, amount=2)))
        before = self.api("/insights/meals?day=" + self.day)
        row = self.submit(self.entry(dict(lot, expected=350, amount=350), self.portion(self.leftovers()[0]),
                                     action="discard", slot="Любое время"))
        self.assertEqual(self.api("/products"), [])
        self.assertEqual(self.costs(), (30, 70))
        self.assertEqual(self.leftovers()[0]["remaining_g"], 0)
        self.undo(row)
        self.assertEqual([r["operation_id"] for r in self.history()], [earlier["operation_id"]])
        self.assertEqual(self.api("/products")[0]["remaining"], 350)
        restored, = self.leftovers()
        self.assertEqual((restored["remaining"], restored["remaining_g"], restored["eaten_today"],
                          restored["discarded_today"]), (1, 125, 2, 0))
        self.assertEqual(self.api("/insights/meals?day=" + self.day), before)
        self.assertEqual(self.costs(), (30, None))

    def test_undo_meal_does_not_reverse_cooking_or_unrelated_expense(self):
        self.product(expiry=self.tomorrow)
        other = self.product(name="Гречка")
        plan = self.api("/meals", name="Гарнир", portions=2, planned_at=self.day + "T12:00",
                        ingredients=[dict(name="Рис", amount=100, unit="г")])
        cooked = self.api(f"/meals/{plan['id']}/consume?version={plan['version']}",
                          amounts=[100], best_before=self.tomorrow)
        row = self.submit(self.entry(self.portion(cooked)))
        unrelated = self.submit(self.entry(other))
        self.undo(row)
        self.assertEqual(self.history(), [unrelated])
        self.assertEqual({p["name"]: p["remaining"] for p in self.api("/products")},
                         {"Рис": 400, "Гречка": 350})
        restored, = self.leftovers()
        self.assertEqual((restored["remaining"], restored["eaten_today"]), (2, 0))
        self.assertEqual(self.api("/insights/meals?day=" + self.day)["eaten"]["unknown_weight"], 0)

    def test_only_author_not_family_owner_or_recipient(self):
        _, _, member = self.register()
        _, other_group, other = self.register()
        invitation = self.client.post(self.group + "/family/invitations", headers=self.owner)
        invitation.raise_for_status()
        self.client.post("/api/families/join", headers=member, json={
            "code": invitation.json()["code"], "group_id": self.gid}).raise_for_status()
        row = self.submit(self.entry(self.product(), member_id=self.uid), actor=member)
        self.assertEqual(self.history(), [dict(row, can_undo=False)])
        self.assertEqual(self.history(actor=member), [row])
        before = self.snapshot()
        self.undo(row, 401, actor={})
        self.undo(row, 403, actor=other)
        self.undo(row, 404, actor=other, log=f"/api/groups/{other_group}/food-log")
        self.undo(row, 403)
        self.undo(dict(operation_id=str(uuid4())), 404, actor=member)
        self.assertEqual(self.snapshot(), before)
        self.undo(row, actor=member)
        self.assertEqual(self.history(), [])
        self.assertEqual(self.api("/products")[0]["remaining"], 500)
        self.undo(row, 403)

    def test_midnight_moscow_closes_undo(self):
        row = self.submit(self.entry(self.prepared()))
        before = self.snapshot()
        with patch("app.routers.food_log.datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(self.tomorrow).replace(tzinfo=ZoneInfo("Europe/Moscow"))
            self.assertEqual(self.history(), [dict(row, can_undo=False)])
            self.undo(row, 409)
        self.assertEqual(self.snapshot(), before)

    def test_later_changes_prevent_partial_undo(self):
        for kind in ("meal", "product"):
            with self.subTest(kind=kind):
                lot = self.product(name="Рис" if kind == "meal" else "Гречка")
                meal = self.prepared(name="Каша" if kind == "meal" else "Гарнир")
                row = self.submit(self.entry(lot, meal))
                current = next(m for m in self.leftovers() if m["id"] == meal["id"])
                changed = self.portion(current) if kind == "meal" else dict(lot, expected=350)
                self.submit(self.entry(changed, action="discard"))
                before = self.snapshot(), self.costs()
                self.undo(row, 409)
                self.assertEqual((self.snapshot(), self.costs()), before)

    def test_concurrent_undo_restores_once(self):
        row = self.submit(self.entry(self.product(), self.prepared()))
        barrier = Barrier(2)

        def send():
            barrier.wait(timeout=10)
            self.undo(row)

        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(send) for _ in range(2)]
            for future in futures:
                future.result()
        self.assertEqual(self.history(), [])
        self.assertEqual(self.api("/products")[0]["remaining"], 500)
        self.assertEqual(self.leftovers()[0]["remaining_g"], 525)
        self.assertEqual(self.costs(), (None, None))

    def test_legacy_record_without_undo_data(self):
        # Имитируем запись до 0052 только внутри временного кластера.
        from sqlalchemy import null, update
        from app.database import engine
        from app.models import FoodLog

        row = self.submit(self.entry(self.product()))
        with engine.begin() as connection:
            connection.execute(update(FoodLog).where(
                FoodLog.group_id == self.gid, FoodLog.operation_id == row["operation_id"]
            ).values(undo_data=null()))
        self.assertEqual(self.history(), [dict(row, can_undo=False)])
        before = self.snapshot()
        self.undo(row, 409)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        FoodUndoTest.client = client
        unittest.main(verbosity=2)
