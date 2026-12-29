import unittest

from pilot_decision import NO, UNKNOWN, YES, evaluate


class PilotDecision(unittest.TestCase):
    def check_case(self, first, repeat, expected, **kwargs):
        result = evaluate(160, first, repeat, target=160, **kwargs)
        self.assertEqual((result["H1"], result["H2"], result["overall"]), expected)
        return result

    def test_boundaries(self):
        self.check_case(109, 109, (NO, YES, NO))
        self.check_case(110, 110, (UNKNOWN, YES, UNKNOWN))
        self.check_case(130, 130, (UNKNOWN, YES, UNKNOWN))
        self.check_case(131, 95, (YES, NO, NO))
        self.check_case(131, 96, (YES, UNKNOWN, UNKNOWN))
        self.check_case(131, 113, (YES, UNKNOWN, UNKNOWN))
        self.check_case(131, 114, (YES, YES, YES))
        self.check_case(140, 114, (YES, UNKNOWN, UNKNOWN))

    def test_independent_minimum(self):
        self.check_case(0, 0, (NO, UNKNOWN, NO))
        self.check_case(90, 0, (NO, UNKNOWN, NO))
        self.check_case(99, 99, (NO, UNKNOWN, NO))
        self.check_case(100, 88, (NO, YES, NO))

    def test_wait_for_fixed_size_and_deadlines(self):
        for args in ({}, {"pending_first": 1}):
            self.assertFalse(evaluate(159, 159, 159, target=160, **args)["ready"])
        self.assertFalse(evaluate(160, 150, 149, target=160, pending_second=1)["ready"])

    def test_missing_outcomes(self):
        self.check_case(130, 125, (UNKNOWN, YES, UNKNOWN), unknown_first=1)
        result = self.check_case(131, 114, (YES, UNKNOWN, UNKNOWN), unknown_first=1)
        self.assertTrue(result["sensitive_H2"])
        self.check_case(131, 95, (YES, UNKNOWN, UNKNOWN), unknown_second=1)
        self.check_case(140, 130, (YES, YES, YES), unknown_first=1, unknown_second=1)

    def test_inconsistent(self):
        for args in (dict(target=159), dict(target=0), dict(unknown_first=30),
                     dict(unknown_second=17, pending_second=1), dict(pending_first=-1),
                     dict(unknown_first=True), dict(unknown_second=1.5)):
            with self.assertRaises(ValueError):
                evaluate(160, 131, 114, **{"target": 160, **args})
