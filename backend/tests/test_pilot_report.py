import unittest
from pilot_report import report

END = "2027-01-22T00:00:00+00:00"


def family(i):
    return dict(household_id=i, mode="real", consent=True, pilot=True, qualified=True,
                started_at="2027-01-01T00:00:00Z", events=[
                    dict(kind="cycle_completed", cycle_id=1, at="2027-01-08T03:00:00+03:00", assisted=False),
                    dict(kind="cycle_completed", cycle_id=2, at=END, assisted=False)])


class Pilot(unittest.TestCase):
    def test_windows_and_dedup(self):
        a,b,c,d = map(family, range(1,5))
        a["events"].append(a["events"][0])
        b["events"][1]["assisted"] = True
        c["events"][0]["at"] = "2027-01-08T00:00:01Z"
        d["events"] = [{"kind":"purchase_closed"}]
        r = report([a,b,c,d], END)
        self.assertEqual((r["N0"],r["N1"],r["N2"]), (4,2,1))
        self.assertEqual(r["CR2_mature"]["percent"], 50)

    def test_open_and_excluded(self):
        r = report([family(1), dict(family(2),mode="demo"), dict(family(3),consent=False),
                    dict(family(4),started_at="2027-01-09T00:00:00Z")], "2027-01-10T00:00:00Z")
        self.assertEqual((r["pending_first"],r["pending_second"],r["excluded"]), (1,1,2))
        self.assertIsNone(r["CR2_mature"])

    def test_minimum_and_bounds(self):
        self.assertEqual(report([family(i+1) for i in range(99)], END)["decision"], "недостаточно данных")
        r = report([family(i+1) for i in range(100)], END)
        self.assertEqual(r["decision"], "пороги достигнуты")
        self.assertAlmostEqual(r["CR1"]["low"], 96.30065, places=4)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            report([family(1),family(1)], END)
        with self.assertRaises(ValueError):
            report([family(1)], "2027-01-22")
