import unittest
from shadow_forecast import evaluate


class ShadowTest(unittest.TestCase):
    def test_macro_and_ties(self):
        rows = [(1, 1, p, 3, p in (1, 11), 0, p, -p) for p in range(1, 12)]
        rows += [(2, 1, 1, 30, True, 1, 1, 1), (2, 2, 1, 31, False, 1, 1, 1)]
        result = evaluate(rows)
        self.assertEqual(result["all"]["n"], 2)
        self.assertEqual(result["all"]["frequency"], .75)
        self.assertEqual(result["1-5"]["model"], .5)
        self.assertIsNone(result["6-20"]["model"])

    def test_no_bad_scores_or_duplicate_items(self):
        item = (1, 1, 1, 1, True, 1, 0, 0)
        self.assertRaises(ValueError, evaluate, [item, item])
        self.assertRaises(ValueError, evaluate, [(*item[:-1], float("nan"))])
