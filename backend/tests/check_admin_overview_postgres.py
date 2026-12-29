"""ADM-04. Синтетическая группа на изолированной базе."""
import unittest
from fastapi.testclient import TestClient
from check_planning_postgres import temporary_app
from check_admin_analytics_postgres import AnalyticsTest as Fixtures, STAMP, DAY


class Overview(unittest.TestCase):
    actor = Fixtures.actor
    family = Fixtures.family

    def test_overview(self):
        path = "/api/admin/overview"
        self.assertEqual(self.client.get(path).status_code, 401)
        for role in [None, "analyst", "operator", "editor", "support"]:
            self.assertEqual(self.client.get(path, headers=self.actor(role)).status_code, 403)
        actor = self.actor("owner")
        self.family()
        self.family([("research_started", STAMP - 3 * DAY)])
        self.family(withdrawn=True)
        response = self.client.get(path, headers=actor).raise_for_status()
        self.assertNotIn("private", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        result = response.json()
        self.assertEqual(result["support"]["open"], 0)
        self.assertEqual(result["health"]["api"], "ok")
        row, = result["cohorts"]
        self.assertEqual((row["started"], row["missing_start"]), (2, 1))
        self.assertEqual(self.client.get("/api/admin/pilot", headers=actor).json()["cohorts"], [row])


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        Overview.client = client
        unittest.main(defaultTest="Overview", verbosity=2)
