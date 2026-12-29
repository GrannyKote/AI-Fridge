"""ADM-03. Из backend: PYTHONPATH=. python tests/check_support_queue_postgres.py."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import secrets
from threading import Barrier
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import update

from check_planning_postgres import temporary_app


class SupportQueueTest(unittest.TestCase):
    def account(self, name, role=None):
        from app.database import SessionLocal
        from app.models import User

        result = self.client.post("/api/auth/register", json={
            "login": name, "password": secrets.token_urlsafe(16)})
        result.raise_for_status()
        data = result.json()
        if role:
            with SessionLocal.begin() as session:
                session.execute(update(User).where(User.id == data["id"]).values(is_admin=True, admin_role=role))
        return data["id"], {"Authorization": "Bearer " + data["token"]}

    def test_support(self):
        from app.database import SessionLocal
        from app.models import Feedback, User
        from app.routers.admin_support import queue_counts

        c = self.client
        author_id, author = self.account("author")
        admin_id, owner = self.account("owner", "owner")
        handler_id, support = self.account("handler", "support")
        analyst_id, analyst = self.account("analyst", "analyst")
        gif = bytes.fromhex("47494638396101000100800000000000ffffff2c000000000100010000020144003b")
        message = "Вопрос о моём завтраке"
        sent = c.post("/api/feedback", headers=author, data={"text": message},
                      files={"images": ("frame.gif", gif, "image/gif")})
        sent.raise_for_status()
        ticket_id = sent.json()["id"]
        queue = "/api/admin/support"
        ticket = f"{queue}/{ticket_id}"
        original = f"/api/admin/feedback/{ticket_id}"
        now = datetime.now(timezone.utc)
        payload = dict(expected_version=0, status="in_progress", assignee_id=handler_id,
                       priority="urgent", due_at=(now - timedelta(hours=1)).isoformat())

        def items(key, headers=support, **params):
            response = c.get(queue, headers=headers, params={"filter": key, **params})
            response.raise_for_status()
            return response.json()["items"]

        def counts():
            with SessionLocal() as session:
                return queue_counts(session)

        def change(status=200, **changes):
            result = c.patch(ticket, headers=support, json={**payload, **changes})
            self.assertEqual(result.status_code, status, result.text)
            return result.json()

        for headers in (author, analyst):
            self.assertEqual(c.get(queue, headers=headers).status_code, 403)
            self.assertEqual(c.get(ticket, headers=headers).status_code, 403)
            self.assertEqual(c.patch(ticket, headers=headers, json=payload).status_code, 403)
        self.assertEqual(c.get(queue).status_code, 401)
        self.assertEqual(c.get(ticket + "0", headers=owner).status_code, 404)
        self.assertEqual(c.get(queue + "?filter=invalid", headers=owner).status_code, 422)
        initial, = items("new")
        self.assertFalse(initial["is_seen"])
        self.assertNotIn("feedback_text", initial)
        self.assertEqual(initial["version"], 0)
        self.assertEqual(counts(), dict(open=1, overdue=0, unanswered=1, unassigned=1, urgent=0))
        with SessionLocal.begin() as session:
            session.execute(update(Feedback).where(Feedback.id == ticket_id)
                            .values(datetime_created=datetime.now() - timedelta(days=2)))
        self.assertEqual(items("overdue")[0]["id"], ticket_id)
        detail = c.get(ticket, headers=support).json()
        self.assertTrue(detail["is_seen"])
        self.assertEqual(detail["status"], "new")
        self.assertEqual(detail["feedback_text"], message)
        self.assertEqual(detail["replies"], [])
        self.assertCountEqual(detail["staff"], [
            {"id": admin_id, "admin_role": "owner"}, {"id": handler_id, "admin_role": "support"}])
        image = f'{original}/items/{detail["items"][0]["id"]}'
        self.assertEqual(c.get(image, headers=support).content, gif)
        self.assertEqual(items("new")[0]["id"], ticket_id)
        self.assertEqual(counts()["unanswered"], 1)
        for bad in (author_id, analyst_id, True, 999999):
            change(422, assignee_id=bad)
        change(422, priority="invalid")
        change(422, due_at="2026-12-29T00:00")
        change(422, free_text="forbidden")
        barrier = Barrier(2)

        def save(headers):
            barrier.wait(timeout=10)
            return c.patch(ticket, headers=headers, json=payload).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(save, [owner, support]), [200, 409])
        self.assertEqual(items("mine")[0]["version"], 1)
        self.assertEqual(items("mine", owner), [])
        self.assertEqual(counts(), dict(open=1, overdue=1, unanswered=1, unassigned=0, urgent=1))
        self.assertEqual(items("unassigned"), [])
        self.assertEqual(items("urgent")[0]["id"], ticket_id)
        self.assertEqual(items("in_progress")[0]["id"], ticket_id)
        for actor in (support, owner):
            reply = c.post(original + "/reply", headers=actor, json={"header": "Ответ", "body": "Личный текст"})
            self.assertEqual(reply.status_code, 201)
        detail = c.get(ticket, headers=support).json()
        self.assertEqual(detail["status"], "in_progress")
        self.assertEqual([row["actor_id"] for row in detail["replies"]], [handler_id, admin_id])
        self.assertTrue(all(row["body"] == "Личный текст" for row in detail["replies"]))
        self.assertEqual(items("unanswered"), [])
        self.assertEqual(counts()["unanswered"], 0)
        payload.update(expected_version=1, status="waiting", due_at=(now + timedelta(days=1)).isoformat())
        self.assertFalse(change()["overdue"])
        self.assertEqual(items("waiting")[0]["id"], ticket_id)
        payload.update(expected_version=2, status="resolved", due_at=(now - timedelta(hours=1)).isoformat())
        self.assertFalse(change()["overdue"])
        self.assertFalse(items("open"))
        self.assertEqual(items("resolved")[0]["id"], ticket_id)
        self.assertFalse(any(counts().values()))
        payload.update(expected_version=3, status="in_progress")
        self.assertTrue(change()["overdue"])
        with SessionLocal.begin() as session:
            session.execute(update(User).where(User.id == handler_id).values(is_admin=False, admin_role=None))
        self.assertEqual(c.get(queue, headers=support).status_code, 403)
        self.assertIsNone(items("unassigned", owner)[0]["assignee_id"])
        audit = c.get("/api/admin/audit?limit=100", headers=owner)
        audit.raise_for_status()
        self.assertNotIn("Личный текст", audit.text)
        self.assertNotIn(message, audit.text)
        self.assertTrue(any(row["action"] == "update_support_ticket" and row["object_id"] == ticket_id
                            and row["result"] == "success" for row in audit.json()["items"]))


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        SupportQueueTest.client = client
        unittest.main()
