from io import BytesIO
import os
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from app.dependencies import require_group_member
from app.routers.recognition import router
from app.services import receipt_region as region, receipt_bounds, recognition_image
import ml_service


class ReceiptRegion(unittest.TestCase):
    url = "/api/groups/1/recognition/"

    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[require_group_member] = lambda: True
        self.app = app
        self.client = self.enterContext(TestClient(app))
        stream = BytesIO()
        frame = Image.new("L", (400, 800), 255)
        frame.paste(0, (50, 200, 350, 600))
        frame.save(stream, format="PNG")
        self.files = {"file": ("private.png", stream.getvalue(), "image/png")}

    def test_no_network_by_default_and_no_anonymous_access(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(region, "HTTPConnection") as conn:
            self.assertFalse(region.available())
            self.assertEqual(self.client.post(self.url+"bounds", files=self.files).status_code, 422)
            self.app.dependency_overrides.clear()
            self.assertEqual(self.client.post(self.url+"bounds", files=self.files).status_code, 401)
            conn.assert_not_called()

    def test_proposal_sends_only_gray_pixels(self):
        with patch.dict(os.environ, PD_RECEIPT_BOUNDS_ENABLED="1"), patch.object(region, "HTTPConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            reply.getheader.return_value = "application/json"
            reply.read.return_value = b'{"box":[0.25,0.875,0.75,0.125]}'
            response = self.client.post(self.url+"bounds", files=self.files)
            self.assertEqual(response.json(), {"box": [.25,.875,.75,.125]})
            self.assertEqual(response.headers["cache-control"], "no-store")
            request = conn.return_value.request.call_args
            self.assertEqual(request.args, ("POST", "/v1/receipt-bounds"))
            self.assertEqual(len(request.kwargs["body"]), 50176)
            reply.read.return_value = b'{"box":[0,NaN,1,0]}'
            self.assertEqual(self.client.post(self.url+"bounds", files=self.files).status_code, 422)

    def test_explicit_crop_before_preprocessing_and_stable_identity(self):
        with patch.object(recognition_image, "prepare_receipt", side_effect=lambda img: img) as prep, \
                patch.object(recognition_image, "_ocr", return_value="Рис 1 кг 60,00"):
            full = self.client.post(self.url+"receipt", files=self.files)
            self.assertEqual(prep.call_args.args[0].size, (400, 800))
            cropped = self.client.post(self.url+"receipt", files=self.files,
                                       data={"crop": "[0.25,0.875,0.75,0.125]"})
            area = prep.call_args.args[0]
            self.assertEqual(area.size, (300, 400))
            self.assertEqual(area.getextrema(), (0, 0))
            self.assertEqual(full.json()["operation_id"], cropped.json()["operation_id"])
            self.assertIn("выделенная", cropped.json()["warning"])

    def test_invalid_box_and_other_channels_rejected(self):
        for value in ("[]", "null", "oops", "[0,1,1,true]", "[0,1,1,-1]", "[0,1,0.01,0]",
                      "[0,1,1,0.94]", "[0,1,NaN,0]", "[1,1,0,0]", "{}"):
            response = self.client.post(self.url+"receipt", files=self.files, data={"crop": value})
            self.assertEqual(response.status_code, 422)
        for mode in ("qr", "product", "bounds"):
            self.assertEqual(self.client.post(self.url+mode, files=self.files,
                                              data={"crop": "[0,1,1,0]"}).status_code, 422)
        pdf = {"file": ("a.pdf", b"%PDF-x", "application/pdf")}
        self.assertEqual(self.client.post(self.url+"receipt", files=pdf,
                                          data={"crop": "[0,1,1,0]"}).status_code, 415)

    def test_worker_protocol_and_shared_capacity(self):
        path = "/v1/receipt-bounds"
        with patch.object(receipt_bounds, "local_session", return_value=object()), \
                patch.object(receipt_bounds, "predict_frame", return_value=(0, 1, 1, 0)), \
                TestClient(ml_service.app) as worker:
            self.assertEqual(worker.get(path).json(), {"available": True})
            def send(n):
                return worker.post(path, content=bytes(n), headers={"content-type":"application/octet-stream"})
            self.assertEqual(worker.post(path, json={}).status_code, 415)
            self.assertEqual(send(50175).status_code, 413)
            self.assertEqual(send(50177).status_code, 413)
            with ml_service._slot:
                self.assertEqual(send(50176).status_code, 503)
            self.assertEqual(send(50176).json(), {"box":[0, 1, 1, 0]})
