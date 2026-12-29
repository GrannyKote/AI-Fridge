import os
import socket
import struct
import unittest
from unittest.mock import patch

from PIL import Image

from app.services import receipt_hybrid as hybrid
import ocr_service


ROW = "Рис 0,3 кг 42,00"
FULL = ROW + "\nИТОГО 42,00"


@patch.dict(os.environ, PD_HYBRID_OCR="1")
class HybridTests(unittest.TestCase):
    def test_second_engine_only_for_paper(self):
        from app.services import recognition_image as images
        with patch.object(images, "_decode", return_value=Image.new("L", (100, 100))), \
                patch.object(images, "_ocr", return_value=ROW), \
                patch.object(hybrid, "_request", return_value=FULL) as request:
            for mode in ("expiry", "product"):
                self.assertEqual(images.read_image(mode, b""), ROW)
            request.assert_not_called()
            self.assertEqual(images.read_image("receipt", b""), FULL)
            request.assert_called_once()

    def test_disabled(self):
        os.environ.pop("PD_HYBRID_OCR")
        with patch.object(hybrid, "_request") as request:
            self.assertEqual(hybrid.recognize(None, ROW), ROW)
            request.assert_not_called()

    def test_error(self):
        for error in (TimeoutError, EOFError, ValueError, OSError):
            with patch.object(hybrid, "_request", side_effect=error):
                self.assertEqual(hybrid.recognize(None, FULL), FULL)

    def test_total_beats_extra_rows_no_merging(self):
        noisy = ROW + "\nМолоко 1 л 50,00\nИТОГО 42,00"
        with patch.object(hybrid, "_request", return_value=FULL):
            self.assertEqual(hybrid.recognize(None, noisy), FULL)
            self.assertEqual(hybrid.recognize(None, ""), FULL)
        with patch.object(hybrid, "_request", return_value=noisy):
            self.assertEqual(hybrid.recognize(None, FULL), FULL)

    def test_tie(self):
        with patch.object(hybrid, "_request", return_value=FULL.replace("Рис", "Сыр")):
            self.assertEqual(hybrid.recognize(None, FULL), FULL)

    def test_dimensions(self):
        with self.assertRaises(ValueError):
            hybrid._request(Image.new("L", (3000, 40)))
        a, b = socket.socketpair()
        with a, b, self.assertRaises(ValueError):
            a.sendall(struct.pack("!II", 999999, 999999))
            ocr_service.handle(b, None)

    def test_incomplete_pixels(self):
        a, b = socket.socketpair()
        with a, b, self.assertRaises(EOFError):
            a.sendall(struct.pack("!II", 100, 100))
            a.shutdown(socket.SHUT_WR)
            ocr_service.handle(b, None)
