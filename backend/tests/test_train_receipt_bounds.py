"""Synthetic tests; never read the H1 dataset, checkpoints or application settings."""
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import train_receipt_bounds as training


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        self.labels = [Path(f"item{i}.straight.json") for i in range(39)]
        self.old = [Path(f"purchase-from-item{i}.straight.pt") for i in (1, 11)]

    def test_control_is_stable_and_excludes_legacy_images(self):
        train, control = training.partition(self.labels, self.old)
        self.assertEqual((len(train), len(control)), (31, 8))
        self.assertEqual(set(train) | set(control), set(self.labels))
        self.assertTrue(set(train).isdisjoint(control))
        self.assertTrue({self.labels[1], self.labels[11]} <= set(train))
        self.assertEqual((train, control), training.partition(self.labels[::-1], self.old[::-1]))

    def test_fail_closed_on_duplicate_originals_or_unknown_legacy(self):
        with self.assertRaises(ValueError):
            training.partition(self.labels[:-1] + [Path("item2.other.json")], self.old)
        with self.assertRaises(ValueError):
            training.partition(self.labels, self.old[:1] + [Path("purchase-from-unknown.pt")])

    def test_iou_is_not_target_coverage(self):
        target = (0.25, 0.75, 0.75, 0.25)
        self.assertEqual(training.overlap(None, target), (0, 0))
        self.assertEqual(training.overlap((0, 1, 1, 0), target), (.25, 1))
        self.assertEqual(training.overlap(target, target), (1, 1))
        self.assertEqual(training.overlap((.25, .75, .5, .25), target), (.5, .5))

    @unittest.skipUnless(find_spec("numpy"), "Requires offline NumPy")
    def test_augmented_rectangle_tracks_pixels(self):
        import numpy as np

        frame = np.zeros((224, 224), dtype=np.uint8)
        frame[56:168, 28:168] = 255
        box = (.25, .75, .75, .125)
        samples = list(training.variants(frame.tobytes(), box, np.random.default_rng(910)))
        self.assertEqual(len(samples), 32)
        self.assertEqual(samples[0][1], box)
        for pixels, label in samples:
            y, x = np.nonzero(pixels > .5)
            measured = np.array([y.min(), x.max() + 1, y.max() + 1, x.min()]) / 224
            np.testing.assert_allclose(measured, label, atol=1 / 224, rtol=0)

    @unittest.skipUnless(find_spec("torch"), "Offline training environment only")
    def test_both_heads_change_but_backbone_stays_frozen(self):
        import torch
        from torch import nn

        class Head(nn.Module):
            def __init__(self):
                super().__init__()
                self.reduce = nn.Conv2d(3, 2, 1)
                self.out = nn.Linear(8, 4)

            def forward(self, x):
                return self.out(self.reduce(x).flatten(1)).sigmoid()

        model = nn.Module()
        model.features = nn.Sequential(nn.AvgPool2d(112), nn.Conv2d(3, 3, 1))
        model.first, model.second = Head(), Head()
        initial = {name: weight.clone() for name, weight in model.named_parameters()}
        prior = (.25, .75, .75, .25)
        rows = [(bytes([128]) * 224**2, (.15, .8, .85, .2))]
        with patch.object(training, "EPOCHS", 3), patch.object(training, "VIEWS", 2):
            training.fit(model, rows, prior)
        self.assertFalse(model.training)
        for key, weight in model.named_parameters():
            if key.startswith("features."):
                self.assertTrue(torch.equal(weight, initial[key]))
                self.assertFalse(weight.requires_grad)
            else:
                self.assertFalse(torch.equal(weight, initial[key]), key)


if __name__ == "__main__":
    unittest.main()
