import unittest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Product, SCHEMA, User, UserGroupProduct, UserGroupProductConsumption
from app.services import pantry, stats, users


class RegistrationStarterDataTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://").execution_options(
            schema_translate_map={SCHEMA: None}
        )
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_registration_populates_pantry_and_visible_history(self):
        user, group = users.create_with_group(self.session, "first", "password")
        items = pantry.list_products(self.session, group.id)
        self.assertEqual(len(items), 15)
        self.assertTrue(all(item["remaining"] == item["quantity"] for item in items))
        for period in stats.PERIOD_DAYS:
            with self.subTest(period=period):
                result = stats.usage(self.session, group.id, period)
                self.assertEqual(len(result["products"]), 15)
                self.assertTrue(all(p["consumption"]["total"] > 0 for p in result["products"]))
        moments = self.session.scalars(select(UserGroupProductConsumption.date_time)).all()
        self.assertTrue(all(moment <= datetime.now() for moment in moments))
        users.record_login_attempt(self.session, user.login, is_success=True)
        self.assertEqual(len(pantry.list_products(self.session, group.id)), 15)

        _, second_group = users.create_with_group(self.session, "second", "password")
        self.assertEqual(len(pantry.list_products(self.session, second_group.id)), 15)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(Product)), 15)
        first_ids = {item["id"] for item in items}
        second_ids = {item["id"] for item in pantry.list_products(self.session, second_group.id)}
        self.assertFalse(first_ids & second_ids)

    def test_failed_population_does_not_commit_user(self):
        with patch("app.services.users.starter_data.populate", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                users.create_with_group(self.session, "failed", "password")
        self.session.rollback()
        self.assertEqual(self.session.scalar(select(func.count()).select_from(User)), 0)
        self.assertEqual(self.session.scalar(select(func.count()).select_from(UserGroupProduct)), 0)


if __name__ == "__main__":
    unittest.main()
