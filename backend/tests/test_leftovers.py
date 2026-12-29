import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.database import Base
from app.models import SCHEMA, Meal, UserGroupProductConsumption, UserGroupUser
from app.routers.meals import consume, portions, leftovers, PortionChange, Usage, prepared, Prepared, recent
from app.services.servings import adjust


class Leftovers(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://").execution_options(schema_translate_map={SCHEMA: None})
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        self.meal = Meal(id=1, group_id=1, original={}, current=dict(name="Плов", portions=4),
                         version=2, planned_at=datetime.now(), cancelled=False,
                         consumption={"time":datetime.now().isoformat(), "records":[], "amounts":["100"]})
        self.db.add(self.meal)
        self.db.add_all(UserGroupUser(id_user_group=group, id_user=user)
                        for group, user in [(1, 7), (1, 8), (2, 9)])
        self.parts = [dict(user_id=7, daily=1, slot="Обед"), dict(user_id=8, daily=2, slot="Ужин")]
        self.db.commit()

    def change(self, version, action, amount, until=None, group=1):
        body = PortionChange(version=version, action=action, amount=amount, best_before=until)
        return portions(group, 1, body, self.db, 7)

    def test_actual_count_then_eat_and_discard(self):
        self.assertIsNone(leftovers(1,self.db)[0]["remaining"])
        self.assertEqual(self.change(2,"count",3,"2099-01-01")["remaining"],3)
        self.assertEqual(self.change(3,"eat",2)["remaining"],1)
        with self.assertRaises(HTTPException) as error:
            self.change(3,"eat",1)
        self.assertEqual(error.exception.status_code,409)
        with self.assertRaises(HTTPException):
            self.change(4,"discard",2)
        self.assertEqual(self.change(4,"discard",1)["remaining"],0)
        self.assertEqual(leftovers(1,self.db),[])
        closed, = leftovers(1, self.db, include_today=True)
        self.assertEqual((closed["eaten_today"], closed["discarded_today"]), (2, 1))
        self.assertEqual(leftovers(2, self.db, include_today=True), [])
        self.assertIsNone(self.db.scalar(select(UserGroupProductConsumption)))
        self.assertEqual(self.meal.consumption["amounts"],["100"])

    def test_today_ignores_recounts_and_previous_days(self):
        self.change(2, "count", 4, "2099-01-01")
        self.change(3, "count", 0)
        self.assertEqual(leftovers(1, self.db, include_today=True), [])
        stock = dict(remaining=1, best_before="2001-01-01", changes=[
            dict(action=action, at="2001-01-01T22:30:00+03:00", amount=2)
            for action in ("discard", "eat")])
        self.meal.consumption = dict(self.meal.consumption, portions=stock)
        self.db.commit()
        row, = leftovers(1, self.db, include_today=True)
        self.assertEqual((row["discarded_today"], row["eaten_today"]), (0, 0))
        self.change(4, "discard", 1)
        row, = leftovers(1, self.db, include_today=True)
        self.assertEqual((row["discarded_today"], row["eaten_today"]), (1, 0))

    def test_unknown_expired_other_family_and_undo(self):
        self.assertEqual(leftovers(2,self.db),[])
        with self.assertRaises(HTTPException):
            self.change(2,"count",1,group=2)
        with self.assertRaises(HTTPException):
            self.change(2,"count",2,None)
        self.meal.consumption = dict(self.meal.consumption, portions=dict(remaining=2, best_before=None))
        self.db.commit()
        with self.assertRaises(HTTPException):
            self.change(2,"eat",1)
        self.change(2,"count",2,"2002-01-01")
        row = self.change(3,"eat",1)
        self.assertEqual((row["remaining"], row["eaten_today"], row["discarded_today"]), (1, 1, 0))
        self.assertEqual(self.meal.consumption["portions"]["changes"][-1]["best_before"], "2002-01-01")
        self.meal.consumption = None
        self.db.commit()
        self.assertEqual(leftovers(1,self.db),[])
        with self.assertRaises(HTTPException):
            self.change(4,"count",5)

    def test_prepared_weighed_partial_and_isolation(self):
        for weight, last in [(600, 200), (525, 125)]:
            data = Prepared(name="Каша", total_g=weight, serving_g=200, best_before="2099-01-01",
                            slot="Завтрак")
            row = prepared(3, data, self.db)
            self.assertEqual((row["remaining"], row["remaining_g"]), (3, weight))
            self.assertEqual(len(leftovers(1, self.db)), 1)
            def take(version):
                return portions(3, row["id"], PortionChange(version=version, action="eat", amount=1),
                                self.db, 8)
            self.assertEqual(take(1)["remaining_g"], weight-200)
            with self.assertRaises(HTTPException):
                take(1)
            self.assertEqual(take(2)["remaining_g"], last)
            final = take(3)
            self.assertEqual((final["remaining_g"], final["eaten_today"]), (0, 3))
            self.assertEqual(leftovers(3, self.db), [])
            self.assertIsNone(self.db.scalar(select(UserGroupProductConsumption)))

    def test_mandatory_expiry_valid_weights(self):
        with self.assertRaises(ValueError):
            Usage(amounts=[20])
        for bad in [dict(total_g=100), dict(total_g=3000, serving_g=1), dict(daily=0),
                    dict(total_g=600, serving_g=True), dict(slot="abc")]:
            with self.assertRaises(ValueError):
                Usage(amounts=[20], best_before="2099-01-01", **bad)
        with self.assertRaises(ValueError):
            Prepared(name="Каша", total_g=600, serving_g=200)
        with self.assertRaises(HTTPException):
            Usage(amounts=[10], best_before="2020-11-17").stock(
                1, datetime(2020, 11, 17).date(), datetime(2020, 11, 18))
        self.assertEqual(leftovers(3, self.db), [])

    def test_personal_schedule_shared_weight_and_history(self):
        data = Prepared(name="Каша", total_g=525, serving_g=200, best_before="2099-01-01",
                        daily=3, allocations=self.parts)
        row = prepared(1, data, self.db)
        self.assertEqual(row["allocations"], self.parts)
        def take(version, amount, person):
            body = PortionChange(version=version, action="eat", amount=amount, eat_for=person)
            return portions(1, row["id"], body, self.db, 7)

        for person in [None, 9]:
            with self.assertRaises(HTTPException):
                take(1, 1, person)
        first = take(1, 2, 8)
        self.assertEqual((first["remaining"], first["remaining_g"]), (1, 125))
        self.assertEqual(first["eaten_by_today"], {8: 2})
        self.assertIn(first, leftovers(1, self.db))
        for version, amount in [(1, 1), (2, 2)]:
            with self.assertRaises(HTTPException):
                take(version, amount, 7)
        last = take(2, 1, 7)
        self.assertEqual((last["remaining"], last["remaining_g"], last["eaten_today"]), (0, 0, 3))
        self.assertEqual(last["eaten_by_today"], {7: 1, 8: 2})
        events = self.db.get(Meal, row["id"]).consumption["portions"]["changes"]
        self.assertEqual([(e["user_id"], e["eat_for"], e["grams"]) for e in events],
                         [(7, 8, 400), (7, 7, 125)])
        self.assertIsNone(self.db.scalar(select(UserGroupProductConsumption)))

    def test_count_keeps_assignments_until_explicit_reset(self):
        def update(version, **kwargs):
            return portions(1, 1, PortionChange(version=version, **kwargs), self.db, 7)

        count = dict(action="count", amount=4, best_before="2099-01-01")
        update(2, **count, allocations=self.parts, daily=3, slot="Ужин")
        update(3, action="eat", amount=1, eat_for=8)
        with self.assertRaises(HTTPException):
            update(4, **count, daily=1)
        corrected = update(4, **count)
        self.assertEqual((corrected["allocations"], corrected["slot"], corrected["daily"]),
                         (self.parts, "Ужин", 3))
        self.assertEqual(corrected["eaten_by_today"], {8: 1})
        single = update(5, **count, allocations=self.parts[:1])
        self.assertEqual(single["allocations"], self.parts[:1])
        with self.assertRaises(HTTPException):
            update(6, action="eat", amount=1, eat_for=8)
        self.assertEqual(update(6, **count, allocations=[])["allocations"], [])
        with self.assertRaises(HTTPException):
            update(7, action="eat", amount=1, eat_for=9)
        family = update(7, action="eat", amount=1)
        self.assertEqual(family["eaten_today"], 2)
        self.assertEqual(family["eaten_by_today"], {8: 1})

    def test_legacy_and_yesterday_not_attributed_to_actor(self):
        now = datetime.now(ZoneInfo("Europe/Moscow"))
        old = dict(action="eat", user_id=7, at=now.isoformat(), amount=1)
        changes = [old, dict(old, eat_for=7, at=(now - timedelta(days=1)).isoformat()),
                   dict(old, eat_for=8), dict(old, eat_for=8, amount=2), dict(old, action="discard")]
        self.meal.consumption = dict(self.meal.consumption, portions=dict(remaining=2, changes=changes))
        self.db.commit()
        row, = leftovers(1, self.db)
        self.assertEqual(row["allocations"], [])
        self.assertEqual(row["eaten_today"], 4)
        self.assertEqual(row["eaten_by_today"], {8: 3})

    def test_recent_legacy_yield_is_exact_or_unknown(self):
        stock = dict(remaining=0, remaining_g=0, serving_g=200, changes=[
            dict(action="eat", amount=2, grams=400), dict(action="discard", amount=1, grams=125)])
        self.meal.consumption = dict(self.meal.consumption, portions=stock)
        self.db.commit()
        self.assertEqual(recent(1, self.db), [dict(id=1, name="Плов", total_g=525, serving_g=200)])
        corrected = dict(stock, changes=[dict(action="count", amount=3), *stock["changes"]])
        self.meal.consumption = dict(self.meal.consumption, portions=corrected)
        self.db.commit()
        self.assertEqual(recent(1, self.db), [dict(id=1, name="Плов", total_g=None, serving_g=None)])
        self.meal.consumption = None
        self.db.commit()
        self.assertEqual(recent(1, self.db), [])

    def test_recent_five_distinct_names_latest_first(self):
        for name in ["Рис", "Щи", "Суп", "Каша", "Пирог", "Паста", "сУп"]:
            prepared(1, Prepared(name=name, total_g=500, serving_g=200, best_before="2099-01-01"), self.db)
        self.assertEqual([r["name"] for r in recent(1, self.db)], ["сУп", "Паста", "Пирог", "Каша", "Щи"])

    def test_membership_and_allocation_validation(self):
        part = self.parts[0]
        for bad in [dict(user_id=True), dict(user_id="7"), dict(daily=0), dict(daily=True),
                    dict(slot="ночь"), dict(extra=1)]:
            with self.assertRaises(ValueError):
                Usage(amounts=[10], best_before="2099-01-01", allocations=[dict(part, **bad)])
        for parts in [[part, part], self.parts]:
            with self.assertRaises(ValueError):
                Usage(amounts=[10], best_before="2099-01-01", daily=2, allocations=parts)
        for bad in [False, 0, "7"]:
            with self.assertRaises(ValueError):
                PortionChange(version=2, action="eat", amount=1, eat_for=bad)
        for action in ["discard", "count"]:
            with self.assertRaises(ValueError):
                PortionChange(version=2, action=action, amount=1, eat_for=7)
        foreign = dict(allocations=[dict(part, user_id=9)], best_before="2099-01-01")
        with self.assertRaises(HTTPException):
            prepared(1, Prepared(name="Рис", total_g=200, serving_g=100, **foreign), self.db)
        with self.assertRaises(HTTPException):
            portions(1, 1, PortionChange(version=2, action="count", amount=2, **foreign), self.db, 7)
        with self.assertRaises(HTTPException) as error:
            consume(1, 1, 2, Usage(amounts=[10], **foreign), self.db)
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(self.meal.version, 2)
        self.assertEqual(len(leftovers(1, self.db)), 1)
        self.assertNotIn("portions", self.meal.consumption)

    def test_reminder_expiry_snapshot_and_strict_flag(self):
        now = datetime.fromisoformat("2026-12-31T23:59:59+03:00")
        def eat(**kwargs):
            return PortionChange(action="eat", amount=1, version=1, **kwargs)

        for bad in [1, 0, "true", "false", None]:
            with self.assertRaises(ValueError):
                eat(saved_by_reminder=bad)
        for action in ["count", "discard"]:
            with self.assertRaises(ValueError):
                PortionChange(action=action, amount=1, version=1, saved_by_reminder=True)
        marked = eat(saved_by_reminder=True)
        for expiry in [None, "2026-12-30", "2027-01-02"]:
            stock = dict(remaining=2, best_before=expiry)
            with self.assertRaises(HTTPException):
                adjust(stock, marked, now, 7)
            self.assertEqual(stock, dict(remaining=2, best_before=expiry))
        for expiry in ["2026-12-31", "2027-01-01"]:
            stock = dict(remaining=3, best_before=expiry)
            with self.assertRaises(HTTPException):
                adjust(stock, eat(best_before="2027-01-01"), now, 7)
            stock = adjust(stock, marked, now, 7)
            stock = adjust(stock, eat(), now, 7)
            correction = PortionChange(action="count", amount=1, version=3, best_before="2027-01-03")
            stock = adjust(stock, correction, now, 7)
            self.assertEqual(stock["best_before"], "2027-01-03")
            for event, flag in zip(stock["changes"], [True, False]):
                self.assertIs(event["saved_by_reminder"], flag)
                self.assertIsNone(event["grams"])
                self.assertEqual((event["best_before"], event["at"]), (expiry, now.isoformat()))
