"""Изолированная проверка PostgreSQL и двух одновременных подтверждений через API."""

import tempfile
import unittest
import uuid
from datetime import datetime, timedelta
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pgserver
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import test_shopping
from app.models import UserGroup, UserGroupUser
from app.routers import shopping
from app.services import stats
from app.models import UserGroupProduct, UserGroupProductConsumption, UserGroupProductWaste


class ConcurrentCheckout(test_shopping.CheckoutTests):
    def test_stats_against_rows(self):
        self.checkout((1, 300))
        lot = self.db.query(UserGroupProduct).one()
        start = datetime(2026, 1, 1)
        for model in (UserGroupProductConsumption, UserGroupProductWaste):
            self.db.bulk_insert_mappings(model, [
                dict(id_user_group_product=lot.id, quantity="0.01",
                     date_time=start+timedelta(minutes=i-1),
                     undone_at=start if i % 11 == 0 else None) for i in range(10000)])
            self.db.commit()
            t0 = perf_counter()
            raw = stats._fetch(self.db, model, 1, start)
            reference = stats._series(raw, start, 7)
            t1 = perf_counter()
            grouped = stats._fetch(self.db, model, 1, start, 7)
            result = stats._series(grouped, start, 7)
            t2 = perf_counter()
            self.assertEqual(result, reference)
            self.assertEqual(len(raw), 9090)
            self.assertEqual(len(grouped), 12)
            self.assertEqual(stats._fetch(self.db, model, 2, start, 7), [])
            print(model.__tablename__, len(raw), len(grouped),
                  "raw_ms=%.1f sql_ms=%.1f" % ((t1-t0)*1000, (t2-t1)*1000), flush=True)

    def test_same_request_twice(self):
        self._race(None, [204, 422])

    def test_lost_response(self):
        self._race("checkout_1", [204, 204])

    def test_receipt_replay(self):
        self._race("receipt_" + uuid.uuid4().hex, [204, 204])

    def _race(self, key, expected):
        self.db.add_all([
            UserGroup(id=1, name="Тест"),
            UserGroupUser(id_user=1, id_user_group=1),
        ])
        self.db.commit()
        app = FastAPI()
        app.include_router(shopping.router)
        app.dependency_overrides[shopping.current_user_id] = lambda: 1

        def get_session():
            with Session(self.engine, autoflush=False, expire_on_commit=False) as db:
                yield db

        app.dependency_overrides[shopping.get_session] = get_session
        barrier = Barrier(2)

        def submit(_):
            with TestClient(app) as client:
                barrier.wait(timeout=10)
                return client.post("/api/groups/1/purchase/checkout", json={"operation_id": key, "items": [{
                    "id": 1, "quantity": 125.5, "storage_place_id": 1,
                    "best_before": "2027-01-01",
                }]}).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit, range(2))), expected)
        with TestClient(app) as client:
            if key:
                changed = {"operation_id": key, "items": [{
                    "id": 1, "quantity": 100, "storage_place_id": 1, "best_before": "2027-01-01",
                }]}
                self.assertEqual(client.post("/api/groups/1/purchase/checkout", json=changed).status_code, 409)
            response = client.get("/api/groups/1/purchases")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                {item["name"]: item["quantity"] for item in response.json()},
                {"Рис": 174.5, "Гречка": 300},
            )
        self.assertEqual(self.stock(), [125.5])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        server = pgserver.get_server(directory)
        try:
            def isolated_database(_):
                name = "checkout_" + uuid.uuid4().hex
                server.psql("CREATE DATABASE " + name)
                return create_engine(server.get_uri(name).replace("postgresql://", "postgresql+psycopg://"))

            with patch.object(test_shopping, "create_engine", isolated_database):
                unittest.main(verbosity=2)
        finally:
            server.cleanup()
