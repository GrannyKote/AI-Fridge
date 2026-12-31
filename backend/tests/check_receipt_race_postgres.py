"""FIX-06 / TR-01. Из backend: PYTHONPATH=. python -B tests/check_receipt_race_postgres.py."""
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier

from fastapi.testclient import TestClient
from sqlalchemy import event

from check_planning_postgres import temporary_app


@unittest.skipUnless(__name__ == "__main__", "Только отдельный процесс с временным PostgreSQL")
class ReceiptRaceTest(unittest.TestCase):
    def register(self, login):
        account = self.client.post("/api/auth/register", json=dict(
            login=login, password=secrets.token_urlsafe(18))).raise_for_status().json()
        return account["groups"][0]["id"], {"Authorization": "Bearer " + account["token"]}

    def race(self, direct, checkout):
        from app.database import SessionLocal

        barrier = Barrier(2, timeout=10)
        backend_pids = []

        def synchronize(session, _transaction, connection):
            # Оба HTTP-запроса уже в PostgreSQL, каждый в своей транзакции.
            # Повторное открытие транзакции после commit не ждёт второго участника.
            if session.info.get("synchronized"):
                return
            session.info["synchronized"] = True
            connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
            connection.exec_driver_sql("SET LOCAL statement_timeout = '10s'")
            backend_pids.append(connection.exec_driver_sql("SELECT pg_backend_pid()").scalar_one())
            barrier.wait()

        event.listen(SessionLocal, "after_begin", synchronize)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(self.client.post, self.group + "/products/import",
                                    headers=self.owner, json=direct)
                second = pool.submit(self.client.post, self.group + "/purchase/checkout",
                                     headers=self.member, json=checkout)
                responses = first.result(timeout=25), second.result(timeout=25)
        finally:
            event.remove(SessionLocal, "after_begin", synchronize)
        self.assertEqual(len(set(backend_pids)), 2)
        return responses

    def test_same_receipt_two_family_members(self):
        gid, self.owner = self.register("raceowner")
        _, self.member = self.register("racemember")
        self.group = f"/api/groups/{gid}"
        invitation = self.client.post(self.group + "/family/invitations", headers=self.owner)
        code = invitation.raise_for_status().json()["code"]
        self.client.post("/api/families/join", headers=self.member,
                         json=dict(code=code, group_id=gid)).raise_for_status()

        def get(path):
            return self.client.get(path, headers=self.owner).raise_for_status().json()

        unit = next(row["id"] for row in get("/api/units") if row["name"] == "г")
        rice = dict(name="Рис", category="Крупы и макароны", unit_id=unit, quantity=150)
        plan = self.client.patch(self.group + "/purchase/plan", headers=self.owner,
                                 json=dict(plan_date=date.today().isoformat())).raise_for_status().json()
        self.client.post(self.group + "/purchases", headers=self.owner,
                         json=dict(rice, purchase_id=plan["id"])).raise_for_status()
        rows = get(self.group + "/purchases")
        state = get(self.group + "/purchase/status")
        key = "receipt_" + secrets.token_hex(16)
        details = dict(price=19.5, best_before="2031-10-10", storage_place_id=get("/api/places")[0]["id"])
        direct, checkout = self.race(
            dict(operation_id=key, receipt=True, items=[dict(rice, **details)]),
            dict(operation_id=key, items=[dict(id=rows[0]["id"], quantity=150, **details)]),
        )

        stock = [(p["name"], p["unit"], p["remaining"], p["price"]) for p in get(self.group + "/products")]
        kinds = [a["kind"] for a in get(self.group + "/stock-actions")]
        statuses = direct.status_code, checkout.status_code
        self.assertIn(statuses, [(200, 409), (409, 204)], (stock, kinds))
        self.assertEqual(stock, [("Рис", "г", 150, 19.5)])
        if direct.status_code == 200:
            self.assertEqual(direct.json(), dict(added=1, replayed=False))
            self.assertIn("напрямую", checkout.json()["detail"])
            self.assertEqual(kinds, ["manual"])
            self.assertEqual(get(self.group + "/purchases"), rows)
            self.assertEqual(get(self.group + "/purchase/status"), state)
        else:
            self.assertIn("список", direct.json()["detail"])
            self.assertEqual(kinds, ["purchase"])
            self.assertEqual(get(self.group + "/purchases"), [])
            closed = get(self.group + "/purchase/status")
            self.assertEqual((closed["id"], closed["status"]), (plan["id"], "completed"))


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        ReceiptRaceTest.client = client
        unittest.main(verbosity=2)
