import io
import json
from datetime import timedelta
from pathlib import Path
import unittest
from unittest.mock import patch

from benchmark import SPLIT, Visit, load, measure, partition, snapshots, targets


def visit(key, offset, *products, family=1):
    return Visit(family, key, SPLIT + timedelta(days=offset), frozenset(products))


class BenchmarkTests(unittest.TestCase):
    def test_rejects_other_files_before_opening_sqlite(self):
        with patch("benchmark.sqlite3.connect") as connect:
            with self.assertRaises(ValueError):
                load(Path(__file__))
            connect.assert_not_called()

    def test_purge_window_and_final_observation_day(self):
        for offset, expected in ((-15, "train"), (-14, None), (-1, None),
                                 (0, "test"), (46, "test"), (47, None)):
            self.assertEqual(partition(SPLIT + timedelta(days=offset)), expected)
        sample = [visit(1, -15, 4), visit(2, -1, 5), visit(3, 0, 6)]
        self.assertEqual(targets(sample, SPLIT), {1: sample[1], 2: None})
        self.assertEqual([v.visit for v, _, _ in snapshots(sample, "train")], [1])

    def test_no_future_product_or_visit_leaks_into_features(self):
        past = [visit(1, -60, 1), visit(2, -59, 2), visit(3, -5, 3), visit(4, 0, 3, 4)]
        future = [visit(5, 1, 99), visit(6, 8, 2, 4)]
        prefix = next(snapshots(past, "test"))
        self.assertEqual(prefix, next(snapshots(past + future, "test")))
        _, hh, values = prefix
        self.assertEqual(hh[0], 4)
        self.assertEqual(set(values), {2, 3, 4})
        self.assertEqual(values[3][:4], (0.5, 0, 2, 5))
        _, hh, values = next(snapshots(past + future, "test", cold=True))
        self.assertEqual(hh[0], 1)
        self.assertEqual(set(values), {3, 4})

    def test_targets_respect_households_and_horizon(self):
        sample = [visit(1, 0, 10), visit(2, 14, 22), visit(3, 29, 33),
                  visit(4, 1, 44, family=2)]
        future = targets(sample, SPLIT + timedelta(days=61))
        self.assertEqual(future[1], sample[1])
        self.assertIsNone(future[2])
        self.assertIsNone(future[3])
        self.assertIsNone(future[4])
        self.assertEqual(set(list(snapshots(sample, "test"))[-1][2]), {44})
        with self.assertRaises(ValueError):
            list(snapshots(sample[:2][::-1], "test"))

    def test_missing_candidates_count_for_full_recall_and_date_not_conditional_recall(self):
        first, second, third = visit(1, 0, 1), visit(2, 3, 1, 11, 12), visit(3, 7, 99)
        scores = {i: (0.5, i / 11, 1 / i) for i in range(1, 12)}
        outputs = [(v, (n, 1, 2, 3, 4), v.day + timedelta(days=3), scores)
                   for v, n in ((first, 1), (second, 6), (third, 21))]
        forecasts, facts = io.StringIO(), io.StringIO()
        report = measure(outputs, {1: second, 2: third, 3: None}, forecasts, facts)
        group = report["groups"]["all"]
        self.assertEqual((report["origins"], group["next_baskets"], group["evaluated"]), (3, 2, 1))
        self.assertEqual(group["item_coverage"], 2 / 4)
        self.assertEqual(group["coverage"], 1 / 3)
        self.assertEqual(group["recall_at_10"]["frequency"], 0.5)
        self.assertEqual(group["full_recall_at_10"]["catboost"], 1 / 6)
        self.assertEqual(group["date_mae_days"]["catboost"], 0.5)
        self.assertIsNone(report["groups"]["6-20"]["recall_at_10"]["catboost"])
        self.assertEqual(report["groups"]["6-20"]["full_recall_at_10"]["catboost"], 0)
        self.assertIsNone(report["groups"]["21+"]["coverage"])
        rows = [json.loads(line) for line in forecasts.getvalue().splitlines()]
        self.assertEqual(len(rows), 33)
        self.assertTrue(all(r["synthetic"] and not {"actual_date", "product_ids"} & r.keys() for r in rows))
        actuals = [json.loads(line) for line in facts.getvalue().splitlines()]
        self.assertEqual(actuals[0]["product_ids"], [1, 11, 12])
        self.assertIsNone(actuals[2]["actual_date"])
        self.assertEqual(actuals[2]["product_ids"], [])
