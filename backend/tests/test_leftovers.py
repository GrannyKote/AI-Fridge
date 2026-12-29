import unittest
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.database import Base
from app.models import SCHEMA, Meal, UserGroupProductConsumption
from app.routers.meals import portions, leftovers, PortionChange, Usage, prepared, Prepared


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
        self.assertIsNone(self.db.scalar(select(UserGroupProductConsumption)))
        self.assertEqual(self.meal.consumption["amounts"],["100"])

    def test_unknown_expired_other_family_and_undo(self):
        self.assertEqual(leftovers(2,self.db),[])
        with self.assertRaises(HTTPException):
            self.change(2,"count",1,group=2)
        for until in [None,"2002-01-01"]:
            with self.assertRaises(HTTPException):
                self.change(2,"count",2,until)
            self.meal.consumption = dict(self.meal.consumption,
                                         portions=dict(remaining=2, best_before=until))
            self.db.commit()
            with self.assertRaises(HTTPException):
                self.change(2,"eat",1)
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
        with self.assertRaises(HTTPException):
            prepared(3, Prepared(name="Каша", total_g=600, serving_g=200,
                                 best_before="2020-11-17"), self.db)
        self.assertEqual(leftovers(3, self.db), [])
