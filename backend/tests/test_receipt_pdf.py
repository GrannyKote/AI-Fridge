"""Synthetic, in-memory documents only. No DB, H1, network or live receipts."""
from io import BytesIO
import os
import subprocess
import unittest
from unittest.mock import patch

from app.services import receipt_pdf as pdf
from app.services.recognition import Unreadable
from app.services.recognition_image import Unavailable, Unsupported


def document(*strings):
    """Minimal Helvetica PDF; a blank string produces a genuinely empty page."""
    children = " ".join(f"{4 + 2*i} 0 R" for i in range(len(strings)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{children}] /Count {len(strings)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for string in strings:
        contents = f"BT /F1 16 Tf 20 100 Td ({string}) Tj ET" if string else ""
        objects.extend([
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)+2} 0 R >>",
            f"<< /Length {len(contents)} >>\nstream\n{contents}\nendstream",
        ])
    body = "%PDF-1.4\n"
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{index} 0 obj\n{obj}\nendobj\n"
    xref = len(body)
    body += f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n"
    body += "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    body += f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return body.encode("ascii")


class ReceiptPDF(unittest.TestCase):
    def test_native_order_up_to_ten_pages(self):
        lines = [f"Milk {i} 50.00" for i in range(10)]
        self.assertEqual(pdf.read_pdf(document(*lines)).splitlines(), lines)

    def test_empty_or_partially_readable_is_not_a_draft(self):
        for content in [document(""), document("Bread 90.00", ""), document("", "Milk")]:
            with self.assertRaisesRegex(Unreadable, "Не все страницы"):
                pdf.read_pdf(content)

    def test_bad_input(self):
        for content in [b"", b"not a pdf", b"%PDF-" + bytes(pdf.MAX_BYTES)]:
            with self.assertRaises(Unsupported):
                pdf.read_pdf(content)
        with self.assertRaisesRegex(Unreadable, "10 страниц"):
            pdf.read_pdf(document(*["Tea"] * 11))
        with self.assertRaises(Unreadable):
            pdf.read_pdf(b"%PDF-1.7 broken")

    def test_busy_and_timeout_fail_closed(self):
        with pdf._SLOT, self.assertRaises(Unavailable):
            pdf.read_pdf(document("Milk"))
        with patch.object(pdf, "TIMEOUT", 0), self.assertRaises(Unavailable):
            pdf.read_pdf(document("Milk"))
        self.assertEqual(pdf.read_pdf(document("Bread")), "Bread")

    def test_ocr_timeout(self):
        with patch("app.services.receipt_pdf.subprocess.Popen") as popen:
            child = popen.return_value.__enter__.return_value
            child.communicate.return_value = (b'{"error":"timeout"}', None)
            child.returncode = 0
            with self.assertRaisesRegex(Unavailable, "времени"):
                pdf.read_pdf(document("Milk"))

    @unittest.skipUnless(os.getenv("PDF_TEST_OCR_BIN"), "Optional real local OCR")
    def test_three_scanned_pages(self):
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (800, 250), "white")
        font = ImageFont.truetype("DejaVuSans.ttf", 64)
        ImageDraw.Draw(image).text((25, 70), "МОЛОКО 12345", font=font, fill="black")
        data = BytesIO()
        image.save(data, "PDF", save_all=True, append_images=[image, image])
        original = subprocess.Popen

        def local_worker(*args, **kwargs):
            kwargs["env"]["PATH"] = os.environ["PDF_TEST_OCR_BIN"] + ":" + kwargs["env"]["PATH"]
            return original(*args, **kwargs)

        with patch.object(subprocess, "Popen", local_worker):
            result = pdf._inspect(data.getvalue())
        self.assertEqual(result["native"], 0)
        self.assertEqual(result["ocr"], 3)
        self.assertEqual(pdf._complete(result).count("12345"), 3)


if __name__ == "__main__":
    unittest.main()
