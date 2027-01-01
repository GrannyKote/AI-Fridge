"""9.5.F. From backend: PYTHONPATH=. python -B tests/check_rehearsal_postgres.py

Two synthetic dry-run profiles, one adult per profile, two independently signed-in
clients each. No live services. Logs contain only aggregate test results.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pgserver
import psycopg
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from check_pilot_backup_postgres import snapshot
from check_planning_postgres import temporary_app
from pilot_report import report


class Rehearsal(unittest.TestCase):
    def account(self):
        credentials = dict(login="synthetic" + secrets.token_hex(5), password=secrets.token_urlsafe(18))
        user = self.client.post("/api/auth/register", json=credentials).raise_for_status().json()
        return user, credentials

    def enroll(self, name, grams):
        user, credentials = self.account()
        gid = user["groups"][0]["id"]
        with SessionLocal.begin() as db:
            assign(db, gid, wave="dry_run", build=BUILD, now=pilot.now(), apply=True)
        alternate = self.enterContext(TestClient(app))
        login = alternate.post("/api/auth/login", json=credentials).raise_for_status().json()
        self.assertEqual(login["groups"][0]["id"], gid)
        family = dict(gid=gid, path=f"/api/groups/{gid}", name=name, grams=grams,
                      clients=[(c, {"Authorization": "Bearer " + u["token"]})
                               for c, u in [(self.client, user), (alternate, login)]])
        invite = self.api(family, "/pilot")
        self.assertEqual(invite["state"], "invited")
        self.api(family, "/pilot/consent", dict(accepted=True, eligible=True, research=True,
                                               optional=[], version="v95",
                                               terms_digest=invite["terms_digest"]))
        started = self.api(family, "/pilot/start", {})
        self.assertEqual((started["wave"], started["build"], started["state"]), ("dry_run", BUILD, "active"))
        family["start"] = started["started_at"]
        return family

    def api(self, f, suffix, body=None, *, status=200, peer=0):
        client, headers = f["clients"][peer]
        response = client.request("GET" if body is None else "POST", f["path"] + suffix,
                                  headers=headers, json=body)
        self.assertEqual(response.status_code, status, suffix)
        return response.json() if response.content else None

    def stock(self, f, grams):
        for peer in (0, 1):
            lots = self.api(f, "/products", peer=peer)
            self.assertTrue(all(p["name"] == f["name"] and p["unit"] == "г" for p in lots))
            self.assertEqual(sum(Decimal(str(p["remaining"])) for p in lots), grams)

    def confirm(self, f, pid, status=200, **fields):
        payload = dict(cycle_id=pid, confirmed_main=True, new_plan=True, assistance="none") | fields
        return self.api(f, "/pilot/confirm", payload, status=status)

    def checkout(self, f, line):
        payload = dict(operation_id=secrets.token_hex(12), items=[dict(
            id=line["id"], storage_place_id=self.place, quantity=line["quantity"],
            price=100, best_before=self.expiry)])
        for peer in (0, 1):
            self.api(f, "/purchase/checkout", payload, peer=peer, status=204)
        self.assertEqual(self.api(f, "/purchases"), [])
        self.assertEqual(self.api(f, "/purchase/status")["status"], "completed")
        return payload

    def main_cycle(self, f, number):
        # The second meal needs twice as much; the top-up covers half of it.
        name, grams = f["name"], f["grams"]
        before = grams * (number - 1)
        self.stock(f, before)
        meal = self.api(f, "/meals", dict(name="Гарнир " + str(number), portions=1, base_portions=1,
            planned_at=f"{self.today}T12:00:00", ingredients=[dict(name=name, unit="г", amount=number * grams)]),
            status=201)
        review = self.api(f, "/meals/reviews", dict(name=name, unit="г", state="confirmed",
            amount=before, best_before=self.expiry if before else None), status=201)
        item = self.api(f, "/purchases", dict(name=name, category="Крупы и макароны",
            unit_id=self.gram, quantity=grams, meal_source=dict(ingredient=name, unit="г",
                versions={str(meal["id"]): meal["version"]})), status=201)
        pid = self.api(f, "/purchase/status")["id"]
        saved = self.api(f, f"/purchase/{pid}/approve", dict(pending_ids=[item["id"]]))
        if number == 2:
            self.api(f, "/purchase/checkout", f["first"]["receipt"], status=204, peer=1)
            self.assertEqual([p["id"] for p in self.api(f, "/purchases")], [item["id"]])
        receipt = self.checkout(f, item)
        self.stock(f, grams * number)
        self.confirm(f, pid, status=409, confirmed_main=False)
        self.confirm(f, pid, status=409, new_plan=False)
        for _ in range(2):
            self.confirm(f, pid)
        return dict(pid=pid, meal=meal, review=review["id"], version=saved["id"],
                    item=item["id"], receipt=receipt)

    def cook_race(self, f):
        meal = f["first"]["meal"]
        consume = f"/meals/{meal['id']}/consume?version="
        body = dict(amounts=[f["grams"]], best_before=self.expiry, total_g=600, serving_g=200)
        path = f"/meals?start={self.today}&end={self.today}"
        versions = [self.api(f, path, peer=i)[0]["version"] for i in (0, 1)]
        self.assertEqual(versions, [meal["version"]] * 2)
        barrier = Barrier(2, timeout=10)

        def consume_once(i):
            client, headers = f["clients"][i]
            barrier.wait()
            return client.post(f["path"] + consume + str(versions[i]), headers=headers, json=body).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(consume_once, (0, 1)), [200, 409])
        self.stock(f, 0)
        action, = [r for r in self.api(f, "/stock-actions") if r["kind"] == "meal"]
        self.assertEqual(action["meal_id"], meal["id"])
        undo = f"/stock-actions/{action['id']}/undo"
        self.api(f, undo, {})
        self.api(f, undo, {}, status=409, peer=1)
        self.stock(f, f["grams"])
        self.assertFalse(self.api(f, "/meals/leftovers"))
        refreshed, = self.api(f, path, peer=1)
        self.assertFalse(refreshed["cooked"])
        self.assertEqual(refreshed["version"], meal["version"] + 2)
        self.api(f, consume + str(refreshed["version"]), body, peer=1)
        self.stock(f, 0)
        leftover, = self.api(f, "/meals/leftovers")
        self.assertEqual((leftover["remaining"], leftover["remaining_g"]), (3, 600))

    def top_up(self, f):
        first = f["first"]
        def restore(pid):
            route = f"/purchase/{pid}/repeat/{first['version']}"
            opened = self.api(f, route, {})
            self.api(f, route, {}, status=409, peer=1)
            line, = self.api(f, "/purchases", peer=1)
            self.assertEqual((line["name"], line["quantity"], line["meal_source"]), (f["name"], f["grams"], None))
            return opened["id"], line

        cancelled, _ = restore(first["pid"])
        self.assertEqual(self.api(f, f"/purchase/{cancelled}/cancel", {})["status"], "cancelled")
        self.assertEqual(self.api(f, "/purchases"), [])
        self.confirm(f, cancelled, 409)
        self.stock(f, 0)
        topup, line = restore(cancelled)
        self.api(f, f"/purchase/{topup}/approve", dict(pending_ids=[line["id"]]))
        self.checkout(f, line)
        self.stock(f, f["grams"])
        self.confirm(f, topup, 409)
        f.update(cancelled=cancelled, topup=topup)
        candidates = self.api(f, "/pilot", peer=1)["cycles"]
        self.assertCountEqual([r["cycle_id"] for r in candidates if r["confirmed"]], [first["pid"]])
        self.assertFalse(any(r["can_confirm"] for r in candidates))

    def isolation(self, one, other):
        client, headers = one["clients"][1]
        for path in ["/pilot", "/stock-actions", "/products", "/purchase/versions", "/meals/leftovers"]:
            self.assertEqual(client.get(other["path"] + path, headers=headers).status_code, 403)
        self.assertEqual(client.post(other["path"] + "/purchase/checkout", headers=headers,
                                     json=other["first"]["receipt"]).status_code, 403)
        self.assertEqual(client.get("/api/admin/pilot", headers=headers).status_code, 403)
        self.confirm(one, other["first"]["pid"], 409)

    def reconcile(self, f):
        main = [f["first"], f["second"]]
        first, second = [r["pid"] for r in main]
        received = [first, f["topup"], second]
        started = [first, f["cancelled"], f["topup"], second]
        self.assertEqual(len(set(started)), 4)
        with SessionLocal() as db:
            journal = db.scalars(select(PurchaseEvent).where(PurchaseEvent.household_id == f["gid"])
                                 .order_by(PurchaseEvent.id)).all()
            facts = db.scalars(select(PilotEvent).where(PilotEvent.group_id == f["gid"])
                               .order_by(PilotEvent.at, PilotEvent.id)).all()
            stock = db.scalars(select(StockAction).where(StockAction.group_id == f["gid"])
                               .order_by(StockAction.id)).all()
        self.assertEqual({r.build for r in journal}, {BUILD})
        for kind, ids in [("purchase_started", started), ("purchase_cancelled", [f["cancelled"]]),
                          ("purchase_recorded", received), ("purchase_closed", received)]:
            self.assertEqual([r.cycle_id for r in journal if r.kind == kind], ids)
        purchases = [r for r in stock if r.kind == "purchase" and not r.undone_at]
        self.assertEqual([r.cycle_id for r in purchases], received)
        self.assertEqual([bool(r.undone_at) for r in stock if r.kind == "meal"], [True, False])
        self.assertEqual(len(stock), 5)
        self.assertEqual([r["id"] for r in self.api(f, "/stock-actions")], [r.id for r in reversed(stock)])
        balance = sum((1 if r.kind == "purchase" else -1) * Decimal(line["amount"])
                      for r in stock if not r.undone_at for line in r.lines)
        self.assertEqual(balance, 2 * f["grams"])
        self.stock(f, balance)
        expected = dict(research_started=[0], plan_created=[r["meal"]["id"] for r in main],
            stock_reviewed=[r["review"] for r in main], list_approved=[r["version"] for r in main],
            approved_line=[r["item"] for r in main], purchase_recorded=[r.id for r in purchases if r.cycle_id != f["topup"]],
            cycle_completed=[first, second])
        for kind in ("purchase_started", "purchase_closed"):
            expected[kind] = [r.id for r in journal if r.kind == kind]
        self.assertEqual(Counter(r.kind for r in facts), {k: len(v) for k, v in expected.items()})
        for kind, ids in expected.items():
            self.assertEqual([r.source_id for r in facts if r.kind == kind], ids, kind)
        confirmed = [r for r in facts if r.kind == "cycle_completed"]
        for event in confirmed:
            self.assertEqual(event.assistance, "none")
            self.assertEqual([r.kind for r in facts if r.cycle_id == event.cycle_id], [
                "purchase_started", "list_approved", "approved_line", "purchase_recorded",
                "purchase_closed", "cycle_completed"])
        self.assertEqual(datetime.fromisoformat(f["start"]), facts[0].at)
        return dict(household_id=f["gid"], mode="real", qualified=True, consent=True, pilot=True,
                    started_at=f["start"], events=[dict(kind=r.kind, cycle_id=r.cycle_id, at=r.at.isoformat(),
                    assisted=r.assistance == "guided") for r in confirmed])

    def export(self, expected, *, as_of=None, pending_first=0, pending_second=0):
        with patch.object(pilot, "now", return_value=as_of or self.cutoff):
            data = self.client.get("/api/admin/pilot", headers=self.admin).raise_for_status().json()
        row, = data["cohorts"]
        self.assertEqual(row, dict(wave="dry_run", build=BUILD, version="v95", started=2, plan_created=2,
            stock_reviewed=2, list_approved=2, purchase_recorded=2, cycle_completed=2, n0=2-pending_first,
            n1=2-pending_first, n2=expected, pending_first=pending_first, pending_second=pending_second,
            withdrawn_started=0, unknown_second=0, missing_start=0))
        return data

    def restore_database(self, exported):
        # Created by temporary_app; never derive a backup target from deployment settings.
        src = engine.url.query["host"]
        self.assertTrue(Path(src).is_absolute() and (Path(src) / ".s.PGSQL.5432").is_socket())
        self.assertEqual(engine.url.database, "postgres")
        bindir = Path(pgserver.__file__).parent / "pginstall/bin"
        with TemporaryDirectory() as tmp:
            dest = pgserver.get_server(tmp)
            try:
                self.assertEqual(dest.get_uri(), f"postgresql://postgres:@/postgres?host={tmp}")
                self.assertNotEqual(tmp, src)
                env = dict(PATH="/usr/bin:/bin", HOME=tmp, PGUSER="postgres", PGDATABASE="postgres")
                with psycopg.connect(host=src, dbname="postgres", user="postgres") as db:
                    original = snapshot(db)
                    revision, = db.execute("SELECT version_num FROM diplom_all.alembic_version").fetchone()
                self.assertEqual(len(original["pilot_enrollment"]), 2)
                self.assertEqual(len(original["pilot_event"]), 40)
                dump = subprocess.run([bindir / "pg_dump", "--no-password", "-Fc", "postgres"],
                                      env=env | {"PGHOST": src}, check=True, stdout=subprocess.PIPE).stdout
                with psycopg.connect(host=tmp, dbname="postgres", user="postgres") as db:
                    self.assertIsNone(db.execute("SELECT to_regnamespace('diplom_all')").fetchone()[0])
                    subprocess.run([bindir / "pg_restore", "--no-password", "--no-owner", "--no-privileges",
                        "--single-transaction", "--dbname=postgres"], env=env | {"PGHOST": tmp}, input=dump, check=True)
                    self.assertTrue(snapshot(db) == original, "Restored rows or sequences differ")
                other = create_engine(dest.get_uri().replace("postgresql://", "postgresql+psycopg://"))
                try:
                    with Session(other) as db, patch.object(pilot, "now", return_value=self.cutoff):
                        self.assertEqual(pilot.cohorts(db), exported)
                finally:
                    other.dispose()
                print(f"9.5.F build={BUILD} schema={revision} restored_objects={len(original)} "
                      f"pilot_events={len(original['pilot_event'])} stock_actions={len(original['stock_action'])} "
                      f"purchase_events={len(original['purchase_event'])}")
            finally:
                dest.cleanup()

    def test_rehearsal(self):
        self.today = datetime.now(ZoneInfo("Europe/Moscow")).date()
        self.expiry = str(self.today + timedelta(days=30))
        self.gram = next(u["id"] for u in self.client.get("/api/units").json() if u["name"] == "г")
        self.place = self.client.get("/api/places").json()[0]["id"]
        admin, _ = self.account()
        with SessionLocal.begin() as db:
            actor = db.get(User, admin["id"])
            actor.is_admin, actor.admin_role = True, "owner"
        self.admin = {"Authorization": "Bearer " + admin["token"]}
        families = [self.enroll("Рис", 100), self.enroll("Гречка", 200)]
        for f in families:
            f["first"] = self.main_cycle(f, 1)
            self.cook_race(f)
            self.top_up(f)
        self.cutoff = datetime.now(timezone.utc) + timedelta(days=22)
        self.export(0)
        for i, f in enumerate(families):
            self.isolation(f, families[1-i])
            f["second"] = self.main_cycle(f, 2)
            self.export(i + 1)
        now = datetime.now(timezone.utc)
        self.export(0, as_of=now, pending_first=2)
        self.export(0, as_of=now + timedelta(days=8), pending_second=2)
        exported = self.export(2)
        independent = report([self.reconcile(f) for f in families], self.cutoff.isoformat())
        for key in ("N0", "N1", "N2", "pending_first", "pending_second"):
            self.assertEqual(independent[key], exported["cohorts"][0][key.lower()])
        self.restore_database(exported)
        print("9.5.F N0/N1/N2 after top-ups 2/2/0, then 2/2/1, final 2/2/2. "
              "Balances 200 g and 400 g. Two races: 200+409 each.")


if __name__ == "__main__":
    # Do not inherit an operator's libpq service, host address or password file.
    for key in list(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    BUILD = subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"], text=True).strip()
    os.environ.update(PUSH_ENABLED="false", PUSH_SEND_ENABLED="false", APP_BUILD=BUILD, PILOT_BUILD=BUILD,
                      PILOT_ENABLED="true", PILOT_LIVE_APPROVED="false", PILOT_WAVE="dry_run",
                      PILOT_VERSION="v95", PILOT_TERMS="Тестовая репетиция")
    with temporary_app() as app, TestClient(app) as client:
        from app.database import engine, SessionLocal
        from app.models import PurchaseEvent, StockAction, User
        from app.pilot_models import PilotEvent
        from app.services import pilot
        from assign_pilot import assign
        Rehearsal.client = client
        unittest.main(verbosity=2)
