"""Изолированные синтетические упражнения CLI без моделей и пользовательских данных."""
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import shadow_monitor as monitor
from shadow_forecast import evaluate


def prediction(visit=1, product=1, **changes):
    row = dict(synthetic=True, schema_version=1, model_version="pd103-catboost-v1",
               household_id=123456789, visit_id=visit, cutoff="2026-08-01", horizon_days=14,
               product_id=product, history_trips=6, frequency=1/product,
               recency=1/product, catboost=product/20, predicted_date="2026-08-04")
    return {**row, **changes}


def actual(visit=1, **changes):
    row = dict(synthetic=True, household_id=123456789, visit_id=visit, cutoff="2026-08-01",
               actual_date="2026-08-06", product_ids=[1])
    return {**row, **changes}


class MonitorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = self.root / "monitor"
        self.mode = ["--synthetic", "--store", str(self.store)]

    def write(self, data):
        path = self.root / "fixture.jsonl"
        with path.open("w", encoding="utf8") as stream:
            for row in data:
                print(json.dumps(row), file=stream)
        return str(path)

    def record(self, *rows):
        return monitor.run(["record", *self.mode, "--predictions", self.write(rows)])

    def mature(self, *rows, through="2026-08-15"):
        return monitor.run(["mature", *self.mode, "--actuals", self.write(rows), "--through", through])

    def report(self, *options):
        result = monitor.run(["report", *self.mode, *options])
        self.assertTrue(result["shadow_only"] and result["synthetic"])
        self.assertNotIn("123456789", json.dumps(result))
        return result["groups"]

    def test_journal_immutable_atomic_and_private(self):
        rows = [prediction(), prediction(product=2)]
        self.assertEqual(self.record(*rows)["added"], 1)
        self.assertEqual(self.record(*reversed(rows))["unchanged"], 1)
        self.assertRaises(ValueError, self.record, prediction(2), prediction(catboost=.9))
        self.assertEqual(self.report()[0]["current"]["recorded"], 1)
        file = next(self.store.iterdir())
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        with sqlite3.connect(file) as db:
            saved, outcome, data = db.execute("SELECT saved_at,outcome,forecast FROM predictions").fetchone()
            self.assertTrue(saved)
            self.assertIsNone(outcome)
            self.assertNotIn("actual_date", data)
        db.close()
        self.assertRaises(ValueError, self.mature, actual(), actual(99))
        self.assertEqual(self.report()[0]["current"]["settled"], 0)
        self.assertEqual(self.mature(actual())["settled"], 1)
        self.assertEqual(self.mature(actual())["unchanged"], 1)
        self.assertRaises(ValueError, self.mature, actual(product_ids=[3]))
        self.assertRaises(ValueError, self.record, prediction(3))
        self.assertRaises(ValueError, self.mature, actual(), through="2026-08-14")
        file.chmod(0o644)
        self.assertRaises(ValueError, self.report)

    def test_end_boundary_no_trip_and_missing_are_distinct(self):
        self.record(prediction(), prediction(2), prediction(3), prediction(horizon_days=7))
        result = self.mature(actual(), through="2026-08-08")
        self.assertEqual((result["settled"], result["deferred"]), (1, 1))
        shorter, longer = self.report()
        self.assertEqual(shorter["horizon_days"], 7)
        self.assertEqual(longer["current"]["pending"], 3)
        self.mature(actual(), actual(2, actual_date=None, product_ids=[]))
        report = self.report()[1]
        current = report["current"]
        self.assertEqual(current["baskets"], 1)
        self.assertEqual(current["no_visit"], 1)
        self.assertEqual(current["awaiting_actual"], 1)
        self.assertEqual(current["date_mae_days"], 2)
        self.assertIn("missing_actuals", report["warnings"])
        self.mature(actual(3, actual_date="2026-08-15"))
        self.assertEqual(self.report()[1]["current"]["baskets"], 2)

    def test_horizon_and_version_isolation(self):
        self.record(prediction(), prediction(horizon_days=7), prediction(model_version="other-v2"))
        self.mature(actual(actual_date="2026-08-09"))
        groups = self.report()
        self.assertEqual(len(groups), 3)
        self.assertEqual([r["current"]["baskets"] for r in groups], [1, 0, 1])
        self.assertIsNone(groups[1]["current"]["coverage"])
        self.assertIn("insufficient_recall_data", groups[1]["warnings"])

    def test_macro_conditional_recall_matches_pd27_and_coverage_counts_unseen(self):
        self.record(*(prediction(product=i, catboost=.5) for i in range(1, 12)),
                    prediction(2, predicted_date=None), prediction(3, predicted_date=None))
        self.mature(actual(product_ids=[1, 11, 12]), actual(2), actual(3, product_ids=[999]))
        current = self.report()[0]["current"]
        legacy = evaluate([(1, 1, i, 6, i in (1, 11), .5, .5, .5) for i in range(1, 12)]
                          + [(1, 2, 1, 6, True, .5, .5, .5), (1, 3, 1, 6, False, .5, .5, .5)])
        self.assertEqual(current["recall_n"], legacy["all"]["n"])
        self.assertEqual(current["recall_at_10"]["catboost"], legacy["all"]["model"])
        self.assertAlmostEqual(current["full_recall_at_10"]["catboost"], 4/9)
        self.assertAlmostEqual(current["coverage"], 5/9)
        self.assertAlmostEqual(current["item_coverage"], 3/5)
        self.assertEqual(current["date_n"], 1)

    def test_drift_vs_prior_and_paired_frequency_only_on_sufficient_data(self):
        prior = [prediction(1, i, predicted_date="2026-08-06") for i in range(1, 12)]
        latest = [prediction(2, i, cutoff="2026-09-01", predicted_date="2026-09-02") for i in range(1, 12)]
        self.record(*prior, *latest)
        self.mature(actual(product_ids=[11]),
                    actual(2, cutoff="2026-09-01", actual_date="2026-09-06", product_ids=[1, 99]),
                    through="2026-09-15")
        split = ["--split-at", "2026-09-01"]
        self.assertIn("insufficient_comparison_data", self.report(*split)[0]["warnings"])
        group = self.report(*split, "--min-visits", "1")[0]
        self.assertEqual(group["current"]["recall_at_10"]["catboost"], 0)
        self.assertEqual(group["prior"]["recall_at_10"]["catboost"], 1)
        self.assertCountEqual(group["warnings"], ["below_frequency", "recall_degradation",
                              "coverage_degradation", "full_recall_degradation", "date_mae_degradation"])
        self.assertRaises(ValueError, self.report, "--max-drop", "nan")

    def test_reject_leakage_duplicates_and_invalid_dates(self):
        for fields in (dict(actual_date=None), dict(email="private"), dict(product_id=True),
                       dict(catboost=float("nan")), dict(recency=float("inf")), dict(horizon_days=0),
                       dict(cutoff="2026-02-29"), dict(predicted_date="2026-08-01"),
                       dict(predicted_date="2026-08-16"), dict(synthetic=False), dict(schema_version=2)):
            with self.subTest(fields=fields):
                self.assertRaises(ValueError, self.record, prediction(**fields))
        self.assertRaises(ValueError, self.record, prediction(), prediction())
        self.assertRaises(ValueError, self.record, prediction(), prediction(product=2, history_trips=9))
        self.assertFalse(self.store.exists())
        self.record(prediction())
        for fields in (dict(actual_date="2026-08-01"), dict(actual_date="2026-08-16"),
                       dict(product_ids=[1, 1]), dict(actual_date=None), dict(product_ids=[])):
            self.assertRaises(ValueError, self.mature, actual(**fields))
        self.assertRaises(ValueError, self.mature, actual(), actual())
        self.assertEqual(self.report()[0]["current"]["settled"], 0)

    def test_cli_requires_explicit_mode_and_never_prints_rows(self):
        path = self.write([prediction(secret_label="do_not_print")])
        args = [sys.executable, "-B", monitor.__file__, "record", "--store", str(self.store), "--predictions", path]
        for option in ([], ["--synthetic"], ["--allow-authorized-anonymized"]):
            result = subprocess.run(args+option, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("do_not_print", result.stderr + result.stdout)
        self.assertFalse(self.store.exists())
        self.write([prediction()])
        result = subprocess.run([*args, "--synthetic"], check=True, capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)["added"], 1)
        self.assertRaises(ValueError, monitor.run, ["report", "--store", str(self.store),
                                                   "--allow-authorized-anonymized"])

    def test_authorization_guards_using_generated_fixtures_only(self):
        today = date(2026, 8, 1)
        fake = prediction(synthetic=False)
        for flags in ({}, {"authorized": True}, {"anonymized": True}):
            path = Path(self.write([{**fake, **flags}]))
            self.assertRaises(ValueError, monitor.forecasts, path, False, today)
        path = Path(self.write([dict(fake, authorized=True, anonymized=True)]))
        self.assertRaises(ValueError, monitor.forecasts, path, False, today+timedelta(days=1))
        self.assertRaises(ValueError, monitor.forecasts, path, False, today-timedelta(days=1))
        self.assertEqual(len(monitor.forecasts(path, False, today)), 1)
        self.assertRaises(ValueError, monitor.forecasts, path, True, today)


if __name__ == "__main__":
    unittest.main()
