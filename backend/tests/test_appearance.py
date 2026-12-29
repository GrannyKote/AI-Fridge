"""Offline tests. No model, example photo or network access needed for default CI."""
import os
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from PIL import Image

import install_appearance
from app.dependencies import require_group_member
from app.routers.recognition import router
from app.services import appearance

try:
    from fastapi.testclient import TestClient
except (RuntimeError, ImportError):
    TestClient = None


class AppearanceTests(unittest.TestCase):
    def test_download_must_match_published_checksum(self):
        with TemporaryDirectory() as tmp, patch.object(install_appearance, "urlopen") as download:
            path = Path(tmp) / "model.onnx"
            download.return_value = BytesIO(b"wrong version")
            with self.assertRaises(ValueError):
                install_appearance.install(path)
            self.assertFalse(path.exists())
            path.touch()
            with self.assertRaises(FileExistsError):
                install_appearance.install(path)
            self.assertEqual(download.call_count, 1)
            with patch.dict(os.environ, PD_APPEARANCE_MODEL=str(path)):
                self.assertIsNone(appearance.session())

    @unittest.skipUnless(find_spec("numpy"), "Install requirements-appearance.txt for score tests")
    def test_scores_consider_all_classes_and_refuse_weak_or_ambiguous_matches(self):
        scores = [0.0] * 1000
        scores[954] = 1.0
        self.assertIsNone(appearance._candidate(scores))
        scores[954] = 20.0
        self.assertEqual(appearance._candidate(scores), "Банан")
        scores[937] = 19.7
        self.assertIsNone(appearance._candidate(scores))
        scores[7] = 40.0  # A non-food object must win over even a high banana score.
        self.assertIsNone(appearance._candidate(scores))
        scores[7] = float("nan")
        self.assertIsNone(appearance._candidate(scores))


@unittest.skipUnless(TestClient, "Install httpx2 for router tests")
class AppearanceRouterTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_group_member] = lambda: None
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.base = "/api/groups/1/recognition/"
        data = BytesIO()
        Image.new("RGB", (100, 100), "red").save(data, format="PNG")
        self.files = {"file": ("photo.png", data.getvalue(), "image/png")}

    def test_disabled_no_implicit_install_and_no_manual_override(self):
        with patch.dict(os.environ, PD_APPEARANCE_MODEL=""), patch.object(install_appearance, "urlopen") as download:
            self.assertEqual(self.client.get(self.base + "status").json(), {"appearance": False})
            self.assertEqual(self.client.post(self.base + "appearance", files=self.files).status_code, 503)
            self.assertEqual(self.client.post(self.base + "appearance", data={"text": "Банан"}).status_code, 422)
            download.assert_not_called()

    def test_display_name_is_not_an_amount_or_a_purchase(self):
        with patch.object(appearance, "session", return_value=object()), patch.object(appearance, "classify") as infer:
            self.assertEqual(self.client.get(self.base + "status").json(), {"appearance": True})
            infer.return_value = None
            self.assertEqual(self.client.post(self.base + "appearance", files=self.files).status_code, 422)
            infer.return_value = "Брокколи"
            result = self.client.post(self.base + "appearance", files=self.files).json()
            self.assertEqual(infer.call_args.args[0].mode, "RGB")
            self.assertEqual(result["items"], [dict(name="Брокколи", raw="Брокколи", quantity=None,
                                                    unit=None, price=None)])
            self.assertIn("Предположение", result["warning"])

    @unittest.skipUnless(os.environ.get("PD_APPEARANCE_MODEL"), "Set PD_APPEARANCE_MODEL to test local weights")
    def test_real_session_rejects_blank_image(self):
        self.assertTrue(self.client.get(self.base + "status").json()["appearance"])
        self.assertEqual(self.client.post(self.base + "appearance", files=self.files).status_code, 422)
