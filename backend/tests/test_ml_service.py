"""OPS-ML: private service contract. Integration uses real weights only when supplied."""
from contextlib import contextmanager
from io import BytesIO
import os
import socket
from threading import Event, Thread
import unittest
from unittest.mock import patch

from PIL import Image

from app.services import appearance, recognition_image
from app.services.recognition import Unreadable
import ml_service

try:
    from fastapi.testclient import TestClient
except (ImportError, RuntimeError):
    TestClient = None


def _image():
    img = Image.new("RGB", (420, 275), color="green")
    img.paste("yellow", (120, 40, 250, 220))
    img.info["comment"] = "no metadata on the wire"
    return img


class ClientTests(unittest.TestCase):
    def test_default_does_not_contact_worker(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(appearance, "HTTPConnection") as conn:
            self.assertIsNone(appearance.session())
            conn.assert_not_called()

    def test_invalid_status_and_timeout_never_fall_back_to_local_model(self):
        with (patch.dict(os.environ, PD_APPEARANCE_MODE="service"),
              patch.object(appearance, "local_session") as local,
              patch.object(appearance, "HTTPConnection") as conn):
            response = conn.return_value.getresponse.return_value
            response.status = 302
            self.assertIsNone(appearance.session())
            response.status = 200
            response.getheader.return_value = "application/json"
            for value in (b'{"ready":false}', b'not-json', b'x' * 513):
                response.read.return_value = value
                self.assertIsNone(appearance.session())
            conn.return_value.request.side_effect = TimeoutError()
            self.assertIsNone(appearance.session())
            conn.assert_called_with("ml", 8081, timeout=1)
            self.assertEqual(conn.return_value.close.call_count, 5)
            local.assert_not_called()

    def test_only_fixed_rgb_is_sent_and_only_a_known_label_accepted(self):
        with (patch.dict(os.environ, PD_APPEARANCE_MODE="service"),
              patch.object(appearance, "HTTPConnection") as conn):
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = "application/json"
            response.read.return_value = b'{"ready":true}'
            model = appearance.session()
            self.assertIsNotNone(model)
            response.read.return_value = '{"name":"Банан"}'.encode()
            self.assertEqual(appearance.classify(_image(), model), "Банан")
            conn.assert_called_with("ml", 8081, timeout=5)
            call = conn.return_value.request.call_args
            self.assertEqual(call.args, ("POST", "/v1/appearance"))
            self.assertEqual(call.kwargs["headers"], {"Content-Type": "application/octet-stream"})
            self.assertEqual(len(call.kwargs["body"]), 224 * 224 * 3)
            self.assertNotIn(b"no metadata", call.kwargs["body"])
            for data in (b'{"name":"unknown"}', b'{"name":null,"extra":true}', b'{}'):
                response.read.return_value = data
                with self.assertRaises(RuntimeError):
                    appearance.classify(_image(), model)

    def test_public_adapter_distinguishes_absent_label_and_worker_failure(self):
        out = BytesIO()
        _image().save(out, format="PNG")
        with (patch.dict(os.environ, PD_APPEARANCE_MODE="service"),
              patch.object(appearance, "_exchange") as exchange):
            exchange.side_effect = [{"ready": True}, {"name": None}, {"ready": True}, TimeoutError()]
            with self.assertRaises(Unreadable):
                recognition_image.read_image("appearance", out.getvalue())
            with self.assertRaises(recognition_image.Unavailable):
                recognition_image.read_image("appearance", out.getvalue())


@unittest.skipUnless(TestClient, "Install test HTTP client")
class WorkerTests(unittest.TestCase):
    frame = bytes(224 * 224 * 3)
    headers = {"content-type": "application/octet-stream"}

    def test_no_weights(self):
        with patch.object(appearance, "local_session", return_value=None), TestClient(ml_service.app) as client:
            self.assertEqual(client.get("/health").status_code, 503)
            self.assertEqual(client.post("/v1/appearance", content=self.frame, headers=self.headers).status_code, 503)

    def test_protocol_and_capacity(self):
        with (patch.object(appearance, "local_session", return_value=object()),
              patch.object(appearance, "classify_crop", return_value="Банан") as classify,
              TestClient(ml_service.app) as client):
            def send(body=self.frame):
                return client.post("/v1/appearance", content=body, headers=self.headers)

            self.assertEqual(client.get("/health").json(), {"ready": True})
            self.assertEqual(client.get("/docs").status_code, 404)
            self.assertEqual(client.post("/v1/appearance", json={"path": "unused"}).status_code, 415)
            self.assertEqual(send(b"").status_code, 413)
            self.assertEqual(send(self.frame + b"x").status_code, 413)
            with ml_service._slot:
                self.assertEqual(send().status_code, 503)
            classify.assert_not_called()
            self.assertEqual(send().json(), {"name": "Банан"})
            self.assertEqual(classify.call_args.args[0].size, (224, 224))
            classify.side_effect = RuntimeError("private diagnostic")
            failed = send()
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn("private diagnostic", failed.text)
            classify.side_effect = None
            classify.return_value = None
            self.assertEqual(send().json(), {"name": None})


@contextmanager
def _loopback():
    import uvicorn

    ready = Event()

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            ready.set()

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        address = sock.getsockname()
        config = uvicorn.Config(ml_service.app, log_level="error", access_log=False, ws="none")
        server = LocalServer(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            if not ready.wait(10) or not server.started:
                raise RuntimeError("Worker did not start")
            with patch.object(appearance, "_ADDRESS", address):
                yield
        finally:
            server.should_exit = True
            thread.join(5)
            if thread.is_alive():
                raise RuntimeError("Worker did not stop")


@unittest.skipUnless(os.environ.get("PD_APPEARANCE_MODEL"), "Set PD_APPEARANCE_MODEL for real inference")
class ParityTest(unittest.TestCase):
    def test_local_and_loopback_outputs_match_for_all_classes(self):
        import numpy as np

        candidate = appearance._candidate
        outputs = []

        def capture(logits):
            outputs.append(logits.copy())
            return candidate(logits)

        with patch.object(appearance, "_candidate", side_effect=capture):
            with patch.dict(os.environ, PD_APPEARANCE_MODE="local"):
                local = appearance.session()
                self.assertIsNotNone(local)
                expected = appearance.classify(_image(), local)
            with patch.dict(os.environ, PD_APPEARANCE_MODE="service"), _loopback():
                remote = appearance.session()
                self.assertIsNotNone(remote)
                self.assertEqual(appearance.classify(_image(), remote), expected)
                self.assertIsNone(appearance.classify(Image.new("RGB", (320, 240)), remote))
            self.assertEqual(len(outputs), 2)
            self.assertEqual(outputs[0].size, 1000)
            np.testing.assert_array_equal(*outputs)


if __name__ == "__main__":
    unittest.main()
