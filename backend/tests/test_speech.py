"""In-process only: no DB, network, microphone or audio files."""
from io import BytesIO
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import wave

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.routers import speech

URL = "/api/groups/17/speech"
MODEL_DIR = os.getenv("TEST_WHISPER_MODEL_DIR")


class SpeechAPI(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(speech.router)
        app.dependency_overrides[speech.require_group_member] = lambda: True
        self.app = app
        self.client = self.enterContext(TestClient(app))
        self.enterContext(patch.dict(os.environ, {"PD_WHISPER_ENABLED": "1"}))
        self.worker = self.enterContext(patch.object(speech, "_worker"))

    def post(self, data=b"audio", kind="audio/webm;codecs=opus", **more):
        return self.client.post(URL, files={"file": ("a.webm", data, kind), **more})

    def test_membership_before_upload(self):
        def deny(group_id: int):
            self.assertEqual(group_id, 17)
            raise HTTPException(403)

        self.app.dependency_overrides[speech.require_group_member] = deny
        self.assertEqual(self.client.get(URL + "/status").status_code, 403)
        self.assertEqual(self.client.post(URL).status_code, 403)
        self.worker.assert_not_called()

    def test_disabled_by_default(self):
        os.environ.pop("PD_WHISPER_ENABLED")
        self.assertEqual(self.client.get(URL + "/status").json(), {"available": False})
        self.assertEqual(self.post().status_code, 503)
        self.worker.assert_not_called()

    def test_status_and_sanitized_result(self):
        self.worker.return_value = {"available": True}
        self.assertEqual(self.client.get(URL + "/status").json(), {"available": True})
        self.worker.return_value = {"text": " молоко ", "extra": "discard"}
        response = self.post()
        self.worker.assert_called_with(b"audio", "audio/webm")
        self.assertEqual(response.json(), {"text": "молоко"})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_limits(self):
        self.assertEqual(self.post(b"").status_code, 422)
        self.assertEqual(self.post(extra=("other", b"x", "audio/mp4")).status_code, 422)
        self.assertEqual(self.post(kind="text/plain").status_code, 415)
        self.assertEqual(self.post(b"x" * (speech.MAX_FILE + 1)).status_code, 413)
        self.assertEqual(self.post(b"x" * speech.MAX_FORM).status_code, 413)
        self.worker.assert_not_called()

    def test_fail_closed(self):
        self.worker.side_effect = speech.failure(504)
        self.assertEqual(self.client.get(URL + "/status").json(), {"available": False})
        self.assertEqual(self.post().status_code, 504)
        self.worker.side_effect = None
        self.worker.return_value = {"text": ""}
        self.assertEqual(self.post().status_code, 422)


def wav(pcm, rate):
    data = BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", ""))
        stream.writeframes(pcm)
    return data.getvalue()


def synthetic_phrase():
    import ctypes as c
    import espeakng_loader

    lib = espeakng_loader.load_library()
    rate = lib.espeak_Initialize(2, 0, os.fsencode(espeakng_loader.get_data_path()), 0)
    pcm = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def collect(samples, count, events):
        if samples:
            pcm.extend(c.string_at(samples, 2 * count))
        return 0

    lib.espeak_SetSynthCallback(collect)
    try:
        if rate <= 0 or lib.espeak_SetVoiceByName(b"ru") != 0:
            raise RuntimeError("eSpeak Russian voice unavailable")
        phrase = "Купи молоко, хлеб и два килограмма картошки.".encode()
        if lib.espeak_Synth(phrase, len(phrase) + 1, 0, 1, 0, 1, None, None):
            raise RuntimeError("eSpeak synthesis failed")
        lib.espeak_Synchronize()
    finally:
        lib.espeak_Terminate()
    return wav(pcm, rate)


@unittest.skipUnless(MODEL_DIR, "Set TEST_WHISPER_MODEL_DIR for offline CPU checks")
class OfflineWorker(unittest.TestCase):
    def test_reject_audio(self):
        from tools import whisper_server as worker

        for data, code in [(b"bad", 415), (wav(bytes(32000), 16000), 422),
                           (wav(bytes(13 * 16000), 8000), 413)]:
            with self.assertRaises(HTTPException) as exc:
                worker.decode(data, "audio/wav")
            self.assertEqual(exc.exception.status_code, code)
        with worker.SLOT, self.assertRaises(HTTPException) as exc:
            worker.recognize(None, b"", "audio/wav")
        self.assertEqual(exc.exception.status_code, 429)

    def test_russian_cpu(self):
        from tools import whisper_server as worker

        model = worker.load_model(Path(MODEL_DIR))
        with patch.object(worker, "load_model", return_value=model), TestClient(worker.app) as client:
            self.assertEqual(client.get("/health").json(), {"available": True})
            response = client.post("/transcribe", content=synthetic_phrase(),
                                   headers={"Content-Type": "audio/wav"})
            self.assertEqual(response.status_code, 200, response.json())
            # Smoke test for Russian speech, not an accuracy benchmark.
            self.assertIn("картошки", response.json()["text"].lower())


if __name__ == "__main__":
    unittest.main()
