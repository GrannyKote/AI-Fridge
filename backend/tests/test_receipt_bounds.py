"""Synthetic fixtures only. Real CPU smoke test is opt-in."""
from importlib.util import find_spec
import os
from tempfile import NamedTemporaryFile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from app.services import receipt_bounds as bounds


def sample():
    image = Image.new("RGB", (448, 896), "white")
    image.paste("black", (0, 0, 16, 16))
    image.info["comment"] = "not transmitted"
    return image


class BoundsTests(unittest.TestCase):
    def test_missing_or_corrupted_weights_disable_only_this_model(self):
        with patch.dict(os.environ, PD_RECEIPT_BOUNDS_MODEL=""):
            self.assertIsNone(bounds.local_session())
        with NamedTemporaryFile() as f, patch.dict(os.environ, PD_RECEIPT_BOUNDS_MODEL=f.name):
            f.write(b"not an onnx model")
            f.flush()
            self.assertIsNone(bounds.local_session())

    def test_grayscale_exact_size_no_center_crop(self):
        frame = bounds.prepare_frame(sample())
        self.assertEqual(len(frame), 224 * 224)
        self.assertEqual((frame[0], frame[-1]), (0, 255))
        self.assertIsNone(bounds.predict_frame(frame, None))
        for data in (frame[:-1], frame + b"x"):
            with self.assertRaises(ValueError):
                bounds.predict_frame(data, Mock())

    @unittest.skipUnless(find_spec("numpy"), "Optional ML dependencies")
    def test_normalization_order_and_rejected_rectangles(self):
        import numpy as np

        model = Mock()
        self.assertIsNone(bounds.predict_frame(bytes(224 ** 2), model))
        model.run.assert_not_called()
        valid = (0.125, 0.875, 0.625, 0.25)
        model.run.return_value = [np.array([valid])]
        self.assertEqual(bounds.predict_box(sample(), model), valid)
        outputs, inputs = model.run.call_args.args
        self.assertEqual(outputs, ["bounds"])
        tensor = inputs["image"]
        self.assertEqual(tensor.shape, (1, 3, 224, 224))
        self.assertEqual(tensor.dtype, np.float32)
        np.testing.assert_allclose(tensor[0, :, 0, 0], [-.485/.229, -.456/.224, -.406/.225], rtol=1e-6)
        for bad in ((0., 1., .07, .3), (.4, .2, .8, .15), (.6, .8, .2, .1),
                    (-.1, 1., .9, .1), (0., 1.01, .9, .1), (0., 1., np.nan, .1),
                    (0., np.inf, .9, .1), (0., .9, .8)):
            model.run.return_value = [np.array([bad])]
            self.assertIsNone(bounds.predict_box(sample(), model))

    @unittest.skipUnless(os.environ.get("PD_RECEIPT_BOUNDS_MODEL"), "Set PD_RECEIPT_BOUNDS_MODEL")
    def test_real_onnx_cpu(self):
        session = bounds.local_session()
        self.assertIsNotNone(session)
        self.assertEqual(session.get_providers(), ["CPUExecutionProvider"])
        box = bounds.predict_box(sample(), session)
        self.assertIsNotNone(box)
        self.assertEqual(box, bounds.predict_frame(bounds.prepare_frame(sample()), session))


if __name__ == "__main__":
    unittest.main()
