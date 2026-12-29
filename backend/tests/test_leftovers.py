import unittest
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.database import Base
from app.models import SCHEMA, Meal, UserGroupProductConsumption
from app.routers.meals import portions, leftovers, PortionChange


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
        for v, until in [(2,None),(3,"2002-01-01")]:
            self.change(v,"count",2,until)
            with self.assertRaises(HTTPException):
                self.change(v+1,"eat",1)
        self.meal.consumption = None
        self.db.commit()
        self.assertEqual(leftovers(1,self.db),[])
        with self.assertRaises(HTTPException):
            self.change(4,"count",5)
