"""Проверки сжатия до 1000 px и выравнивания листа без EasyOCR."""

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

import prepare


class PrepareTests(unittest.TestCase):
    def test_tall_receipt_stays_portrait_after_resize(self):
        """Не переворачивать уже вертикальный чек из-за штрихов текста."""
        image = np.full((2000, 800), 240, np.uint8)
        image[:, 40:50] = 20
        image[:, 400:408] = 20
        frame = prepare.frame(image)
        self.assertEqual(frame.shape[1], 1000)
        self.assertGreater(frame.shape[0], frame.shape[1])

    def test_wide_photo_is_resized_to_1000(self):
        """Сжать широкий кадр до ширины 1000, сохранив пропорцию."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wide.png"
            Image.fromarray(np.full((400, 2000), 200, np.uint8)).save(path)
            frame = prepare.frame(path)
        self.assertEqual(frame.shape[1], 1000)
        self.assertEqual(frame.shape[0], 200)

    def test_tilted_receipt_quad_becomes_upright_page(self):
        """Выровнять белый лист на сером фоне в прямоугольник шириной 1000."""
        canvas = np.full((900, 700), 80, np.uint8)
        quad = np.array([[180, 80], [620, 140], [560, 820], [90, 740]], np.float32)
        cv2.fillConvexPoly(canvas, quad.astype(np.int32), 245)
        frame = prepare.frame(canvas)
        self.assertEqual(frame.shape[1], 1000)
        inner = frame[frame.shape[0] // 4: 3 * frame.shape[0] // 4,
                      frame.shape[1] // 4: 3 * frame.shape[1] // 4]
        self.assertGreater(int(inner.mean()), 200)
