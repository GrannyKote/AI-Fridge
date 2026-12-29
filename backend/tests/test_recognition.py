import shutil
import unittest
from io import BytesIO
from unittest.mock import patch

from fastapi import FastAPI
from PIL import Image, ImageDraw, ImageFont

from app.dependencies import require_group_member
from app.routers.recognition import router
from app.services.recognition import Unreadable, preview
from app.services.recognition_image import MAX_BYTES, read_image

try:
    from fastapi.testclient import TestClient
except (RuntimeError, ImportError):
    TestClient = None


QR = "t=20261229T0700&s=123.45&fn=1234567890123456&i=123&fp=1234567890&n=1"
EAN = "4601234567893"


def png(im):
    data = BytesIO()
    im.save(data, format="PNG")
    return data.getvalue()


def printed(text):
    im = Image.new("RGB", (1050, 310), "white")
    font = ImageFont.truetype("DejaVuSans.ttf", 54)
    ImageDraw.Draw(im).multiline_text((42, 36), text, fill="black", font=font, spacing=25)
    return png(im)


def symbol(text, fmt):
    import zxingcpp as zx
    grid = zx.write_barcode_to_image(zx.create_barcode(text, getattr(zx.BarcodeFormat, fmt)), scale=4)
    return png(Image.frombytes("L", (grid.shape[1], grid.shape[0]), bytes(grid)))


class RecognitionTest(unittest.TestCase):
    def test_qr_is_metadata_only(self):
        result = preview("qr", QR)
        self.assertEqual(result["receipt"], {"date": "2026-12-29", "total": 123.45})
        self.assertEqual(result["items"], [])
        self.assertEqual(result["operation_id"], preview("qr", "&".join(reversed(QR.split("&"))))["operation_id"])
        self.assertNotEqual(result["operation_id"], preview("qr", QR.replace("i=123", "i=124"))["operation_id"])
        for invalid in (QR + "&n=1", QR.replace("1229", "0230"), QR[:-5], "https://example.org/?" + QR):
            with self.assertRaises(Unreadable):
                preview("qr", invalid)

    def test_barcode_not_a_product_database(self):
        for code in (EAN, "96385074", "036000291452"):
            result = preview("barcode", code)
            self.assertEqual(result["code"], code)
            self.assertEqual(result["items"], [])
        upc = read_image("barcode", symbol("036000291452", "UPCA"))
        self.assertEqual(preview("barcode", upc)["code"], "036000291452")
        for code in (EAN[:-1] + "4", "00000000", "1234"):
            with self.assertRaises(Unreadable):
                preview("barcode", code)

    def test_explicit_expiry_only(self):
        for text in ("Изготовлено 04.10.27\nГоден до 30.11.27", "EXP: 2027-11-30",
                     "Употребить до\n30/11/2027"):
            self.assertEqual(preview("expiry", text)["best_before"], "2027-11-30")
        for text in ("30.11.2027", "Изготовлено 10.09.27", "Годен до 31.02.2027",
                     "Годен до 10.10.2027 Годен до 11.10.2027", "Срок годности 30 суток"):
            with self.assertRaises(Unreadable):
                preview("expiry", text)

    def test_lines_and_price_per_line(self):
        text = ("КАССОВЫЙ ЧЕК\nРис 0,3 кг 42,00\nХлеб 2 шт × 30,00 = 60,00\n"
                "Молоко\n2 x 500 мл 89.99\nЧай 55.00\nИТОГО 246.99")
        result = preview("receipt", text)
        self.assertEqual([(r["name"], r["quantity"], r["unit"], r["price"]) for r in result["items"]], [
            ("Рис", 0.3, "кг", 42), ("Хлеб", 2, "шт", 60),
            ("Молоко", 1000, "мл", 89.99), ("Чай", None, None, 55),
        ])
        self.assertRegex(result["operation_id"], "^receipt_[a-f0-9]{32}$")
        ambiguous = preview("receipt", "Рис 89.90 * 2 = 179.80")["items"][0]
        self.assertEqual((ambiguous["name"], ambiguous["price"]), ("Рис", 179.80))
        self.assertIsNone(ambiguous["quantity"])
        for invalid in ("ИТОГО 123,00", " ", "a" * 513, "Молоко 1 л\n" * 501):
            with self.assertRaises(Unreadable):
                preview("receipt", invalid)

    def test_photo_retry_uses_original_bytes_not_ocr(self):
        a = preview("receipt", "Рис 500 г", photo=b"first")
        b = preview("receipt", "Рис 600 г", photo=b"first")
        c = preview("receipt", "Рис 500 г", photo=b"second")
        self.assertEqual(a["operation_id"], b["operation_id"])
        self.assertNotEqual(a["operation_id"], c["operation_id"])

    def test_real_code_images(self):
        for mode, value, fmt in (("qr", QR, "QRCode"), ("barcode", EAN, "EAN13")):
            data = symbol(value, fmt)
            self.assertEqual(read_image(mode, data), value)
        with self.assertRaises(Unreadable):
            read_image("barcode", symbol(QR, "QRCode"))

    @unittest.skipUnless(shutil.which("tesseract"), "Install Tesseract rus+eng and DejaVu Sans for image tests")
    def test_real_russian_ocr(self):
        def read(mode, text):
            data = printed(text)
            return preview(mode, read_image(mode, data), photo=data)

        receipt = read("receipt", "Молоко 900 мл 89.90\nХлеб 2 шт 60.00\nИТОГО 149.90")
        self.assertEqual([(i["name"], i["quantity"], i["price"]) for i in receipt["items"]],
                         [("Молоко", 900, 89.9), ("Хлеб", 2, 60)])
        self.assertEqual(read("expiry", "Годен до 29.12.2027")["best_before"], "2027-12-29")
        item = read("product", "МОЛОКО 900 мл")["items"][0]
        self.assertEqual((item["name"], item["quantity"], item["unit"]), ("Молоко", 900, "мл"))
        with self.assertRaises(Unreadable):
            read("product", "")


@unittest.skipUnless(TestClient, "Install httpx2 to run router tests")
class RecognitionRouterTest(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router)
        self.app.dependency_overrides[require_group_member] = lambda: None
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.url = "/api/groups/1/recognition/"

    def test_requires_membership_before_reading(self):
        self.app.dependency_overrides.clear()
        with patch("app.routers.recognition.read_image") as read:
            response = self.client.post(self.url + "qr", files={"file": ("x.png", b"bad")})
            self.assertEqual(response.status_code, 401)
            read.assert_not_called()

    def test_multipart_and_header(self):
        response = self.client.post(self.url + "barcode", files={"file": ("x.png", symbol(EAN, "EAN13"))})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["code"], EAN)
        response = self.client.post(self.url + "qr", files={"text": (None, QR)})
        self.assertEqual(response.json()["receipt"]["total"], 123.45)

    def test_invalid_files_no_external_processing(self):
        path = self.url + "product"
        bad = {"file": ("upload.jpg", b"not an image", "image/jpeg")}
        self.assertEqual(self.client.post(path, files=bad).status_code, 415)
        self.assertEqual(self.client.post(path, files=bad, data={"text": "test"}).status_code, 422)
        oversized = {"file": ("large.png", b"1" * (MAX_BYTES + 1))}
        self.assertEqual(self.client.post(path, files=oversized).status_code, 413)
        with patch("app.services.recognition_image.subprocess.run", side_effect=FileNotFoundError):
            photo = {"file": ("label.png", png(Image.new("L", (50, 50))))}
            self.assertEqual(self.client.post(path, files=photo).status_code, 503)
            manual = self.client.post(path, files={"text": (None, "Молоко 1 л")})
            self.assertEqual(manual.json()["items"][0]["quantity"], 1)
