"""Synthetic paper receipts. No real photos, network requests or database reads."""
from io import BytesIO
import shutil
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from app.services import receipt_photo, recognition_image
from app.services.recognition import preview


def jpeg(skew=4, *, frame=True, faint=True):
    paper = Image.new("RGB", (920, 440), "#ebebeb" if faint else "#fffef8")
    draw = ImageDraw.Draw(paper)
    font = ImageFont.truetype("DejaVuSansMono.ttf", 44)
    lines = ("КАССОВЫЙ ЧЕК", "Молоко 900 мл", "2 шт  х 89,90 = 179,80",
             "Рис 0,3 кг 42,00", "ИТОГО 221,80")
    for index, line in enumerate(lines):
        draw.text((60, 36 + 72 * index), line, font=font, fill="#ababab" if faint else "#242424")
    if frame:
        photo = Image.new("RGB", (1200, 720), "#353535")
        photo.paste(paper, (140, 140))
        paper = photo.rotate(skew, Image.Resampling.BICUBIC, fillcolor="#353535")
    stream = BytesIO()
    paper.save(stream, format="JPEG", quality=83 if faint else 90)
    return stream.getvalue()


class ReceiptPhotoTest(unittest.TestCase):
    def test_rotation_crop_contrast_and_original(self):
        for skew in (4, -3.5, 0):
            with self.subTest(skew=skew):
                source = recognition_image._decode(jpeg(skew))
                before = source.tobytes()
                result = receipt_photo.prepare_receipt(source)
                self.assertEqual(before, source.tobytes())
                self.assertLess(abs(result.width - 920), 10)
                self.assertLess(abs(result.height - 440), 10)
                self.assertLess(receipt_photo._percentile(result, .02), 60)
                self.assertGreater(receipt_photo._percentile(result, .90), 245)
                self.assertEqual(result.mode, "L")

    def test_fallback_without_evidence_or_budget(self):
        for source in (Image.new("L", (300, 300), 150), Image.new("L", (80, 80), 90),
                       Image.new("L", (2601, 300)), Image.new("RGB", (300, 300))):
            self.assertIs(receipt_photo.prepare_receipt(source), source)
        source = recognition_image._decode(jpeg())
        with patch.object(receipt_photo, "monotonic", side_effect=[0, 1]):
            self.assertIs(receipt_photo.prepare_receipt(source), source)
        with patch.object(receipt_photo, "_sample", side_effect=MemoryError):
            self.assertIs(receipt_photo.prepare_receipt(source), source)
        large_skew = recognition_image._decode(jpeg(10))
        self.assertEqual(receipt_photo.prepare_receipt(large_skew).size, large_skew.size)

    def test_only_receipt_calls_preprocessor_once(self):
        data = jpeg()
        with patch.object(recognition_image, "prepare_receipt", side_effect=lambda im: im) as prepare, \
                patch.object(recognition_image, "_ocr", return_value="text") as ocr, \
                patch.object(recognition_image, "_codes", return_value="code"):
            for mode in ("barcode", "qr", "product", "expiry"):
                recognition_image.read_image(mode, data)
            prepare.assert_not_called()
            ocr.reset_mock()
            self.assertEqual(recognition_image.read_image("receipt", data), "text")
            prepare.assert_called_once()
            ocr.assert_called_once()

    @unittest.skipUnless(shutil.which("tesseract"), "Install local Tesseract rus+eng")
    def test_real_tesseract_multiline_receipt(self):
        for label, data in (("left", jpeg(4)), ("right", jpeg(-3.5)),
                            ("clean", jpeg(0, frame=False, faint=False))):
            with self.subTest(label=label):
                text = recognition_image.read_image("receipt", data)
                draft = preview("receipt", text, photo=data)
                self.assertEqual([(i["name"], i["quantity"], i["unit"], i["price"])
                                  for i in draft["items"]],
                                 [("Молоко", 1800, "мл", 179.80), ("Рис", .3, "кг", 42)], text)
                self.assertEqual(draft["source"], "photo")
                self.assertIsNone(draft["receipt"])


if __name__ == "__main__":
    unittest.main()
