"""PD-124: отдельный процесс из backend, только временный кластер с вымышленными данными."""
import secrets
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import update

from check_planning_postgres import temporary_app


class HelpChannelTest(unittest.TestCase):
    def register(self, name):
        result = self.client.post("/api/auth/register", json={
            "login": name, "password": secrets.token_urlsafe(16)})
        result.raise_for_status()
        return {"Authorization": "Bearer " + result.json()["token"]}

    def test_message_with_attachment_and_personal_reply(self):
        from app.database import SessionLocal
        from app.models import User

        c = self.client
        author, reader, admin = (self.register(name) for name in ("author", "reader", "support"))
        with SessionLocal.begin() as session:
            session.execute(update(User).where(User.login == "support").values(is_admin=True, admin_role="support"))
        message = "Как уточнить количество молока?"
        picture = ("images", ("sample.gif", bytes.fromhex(
            "47494638396101000100800000000000ffffff2c000000000100010000020144003b"), "image/gif"))
        endpoint = "/api/feedback"
        self.assertEqual(c.post(endpoint, headers=author, data={"text":"   "}).status_code,422)
        self.assertEqual(c.post(endpoint, headers=author, data={"text":message},
                                files=[picture] * 4).status_code,422)
        sent = c.post(endpoint, headers=author, data={"text":message}, files=[picture])
        self.assertEqual(sent.status_code,201)
        ticket = "/api/admin/feedback/" + str(sent.json()["id"])
        detail = c.get(ticket, headers=admin).json()
        self.assertEqual(detail["feedback_text"],message)
        self.assertEqual(len(detail["items"]),1)
        image = ticket + "/items/" + str(detail["items"][0]["id"])
        self.assertEqual(c.get(image,headers=admin).content,picture[1][1])
        self.assertEqual(c.get(image,headers=reader).status_code,403)
        body = "Откройте карточку и уточните остаток."
        reply = c.post(ticket+"/reply",headers=admin,json={"header":"Ответ на отзыв","body":body})
        self.assertEqual(reply.status_code,201)
        path = "/api/news/personal/" + str(reply.json()["id"]) + "/seen"
        self.assertEqual(c.post(path,headers=reader).status_code,404)
        received = c.post(path,headers=author).json()
        self.assertTrue(received["is_personal"])
        self.assertEqual(received["body"],body)


if __name__ == "__main__":
    with temporary_app() as app, TestClient(app) as client:
        HelpChannelTest.client = client
        unittest.main()
