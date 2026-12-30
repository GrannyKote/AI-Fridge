"""Synthetic OCR words and receipt previews only."""
import subprocess
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from app.services import receipt_geometry as g
from app.services.recognition import preview


def word(text, line=1, x=10, y=20, w=50, h=12, conf=95, block=1, number=1):
    return f"5\t1\t{block}\t1\t{line}\t{number}\t{x}\t{y}\t{w}\t{h}\t{conf}\t{text}\n"


def layout(frame, tsv, text, improve=False):
    with patch.object(g, "_tsv", return_value=tsv):
        return g.analyze(frame, text, improve)


class ReceiptGeometry(unittest.TestCase):
    def setUp(self):
        self.frame = Image.new("L", (200, 100), 255)

    def test_rows_and_repeated_block_local_ids(self):
        raw = word("Хлеб") + word("45,00", x=140, number=2) + word("Итого", y=60, block=2)
        result = layout(self.frame, raw, "Хлеб   45,00\nИтого")
        self.assertEqual(result.text, "Хлеб   45,00\nИтого")
        self.assertEqual([line.text for line in result.lines], ["Хлеб 45,00", "Итого"])
        draft = preview("receipt", result.text)
        self.assertIs(g.attach_boxes(draft, result), draft)
        self.assertEqual(draft["items"][0]["boxes"], [[.2, .95, .32, .05]])

    def test_distinct_source_boxes_for_multiline_raw(self):
        text = "Молоко\n1 л 90.00"
        result = layout(self.frame, word("Молоко") + word("1", 2, 15, 50, 8) +
                        word("л", 2, 30, 50, 8, number=2) +
                        word("90.00", 2, 150, 50, 40, number=3), text)
        draft = preview("receipt", result.text)
        g.attach_boxes(draft, result)
        self.assertEqual(draft["items"][0]["boxes"], [[.2, .3, .32, .05], [.5, .95, .62, .075]])

    def test_inverse_crop_and_manual_region(self):
        self.frame.info["pd_geometry"] = ((400, 200), 0, (400, 200), (100, 50))
        result = layout(self.frame, word("Тест", x=0, y=0, w=200, h=100), "Тест")
        draft = {"items": [{"raw": "Тест"}]}
        g.attach_boxes(draft, result, region=(.1, .9, .7, .3))
        self.assertEqual(draft["items"][0]["boxes"], [[.25, .75, .55, .45]])

    def test_inverse_expanded_rotation_on_real_pixels(self):
        for degrees in (5, -5):
            frame = Image.new("L", (400, 300))
            ImageDraw.Draw(frame).rectangle((240, 50, 330, 69), fill=255)
            turned = frame.rotate(degrees, expand=True)
            x, y, right, bottom = turned.getbbox()
            turned.info["pd_geometry"] = (frame.size, degrees, turned.size, (0, 0))
            result = layout(turned, word("Тест", x=x, y=y, w=right-x, h=bottom-y), "Тест")
            top, right, bottom, left = result.lines[0].boxes[0]
            self.assertAlmostEqual((top+bottom)/2, 60/300, delta=.005)
            self.assertAlmostEqual((right+left)/2, 285.5/400, delta=.005)

    def test_same_baseline_reversed_columns_are_opt_in(self):
        text = "45.00\nХлеб"
        tsv = word("45.00", x=140) + word("Хлеб", line=2)
        self.assertEqual(layout(self.frame, tsv, text).text, text)
        result = layout(self.frame, tsv, text, True)
        self.assertEqual(result.text, "Хлеб 45.00")
        draft = preview("receipt", result.text)
        g.attach_boxes(draft, result)
        self.assertEqual(draft["items"][0]["price"], 45)
        self.assertEqual(len(draft["items"][0]["boxes"]), 2)

    def test_ambiguous_or_unrelated_lines_are_not_joined(self):
        for name, y, conf in [("Итого", 20, 95), ("НДС", 20, 95), ("Хлеб", 60, 95),
                              ("Касса", 20, 95), ("Хлеб", 20, 20)]:
            raw = word("40.00", x=140, y=y, conf=conf) + word(name, line=2)
            text = "40.00\n" + name
            self.assertEqual(layout(self.frame, raw, text, True).text, text)
        tsv = word("45.00", x=140) + word("Хлеб", line=2)
        self.assertEqual(layout(self.frame, tsv, "Мука 100.00", True).text, "Мука 100.00")

    def test_verified_table_below_title_only(self):
        for total, expected in [("40.00", 1), ("45.00", 2)]:
            raw = (word("Чай") + word("2", 2, 70, 35, 10) +
                   word("20.00", 2, 90, 35, 35, number=2) +
                   word(total, 2, 150, 35, 35, number=3))
            rows = g._rows(raw, self.frame.size)
            lines = tuple(g.Line(" ".join(w.text for w in row), ()) for row in rows)
            self.assertEqual(len(g._rebuild(rows, lines)), expected)

    def test_strict_improvement_and_totals(self):
        self.assertFalse(g._better("Хлеб 30.00", "Чай 90.00\nРис 10.00"))
        self.assertFalse(g._better("Рис 10.00", "Рис 99.00\nМука 20.00"))
        self.assertFalse(g._better("Хлеб 30.00\nИТОГО 40.00",
                                   "Хлеб 30.00\nРис 20.00\nИТОГО 40.00"))
        self.assertTrue(g._better("Хлеб 30.00\nИТОГО 40.00",
                                  "Хлеб 30.00\nРис 10.00\nИТОГО 40.00"))
        self.assertFalse(g._better("Хлеб 30.00\nХлеб 30.00",
                                   "Хлеб 30.00\nРис 10.00\nСоль 5.00"))

    def test_duplicate_or_overlapping_claims_are_unbound(self):
        for raw, items in [(word("Чай") + word("Чай", line=2, y=50), ["Чай"]),
                           (word("Чай"), ["Чай", "Чай"]),
                           (word("Чай") + word("45.00", line=2, y=50), ["Чай\n45.00", "45.00"])]:
            draft = {"items": [{"raw": s} for s in items]}
            g.attach_boxes(draft, layout(self.frame, raw, "\n".join(items)))
            self.assertFalse(any("boxes" in row for row in draft["items"]))

    def test_fail_closed(self):
        for raw in ["", "5\tbroken", word("Тест", x=-1), word("Тест", x=190),
                    word("Тест", conf="nan"), word("я"*513), "x"*(g.MAX_TSV+1)]:
            self.assertEqual(layout(self.frame, raw, "original", True), g.GeometryResult("original"))
        for exc in [subprocess.TimeoutExpired("test", 10), OSError("missing")]:
            with patch.object(g.subprocess, "run", side_effect=exc) as run:
                self.assertEqual(g.analyze(self.frame, "original", True), g.GeometryResult("original"))
                self.assertEqual(run.call_args.kwargs["timeout"], 10)
        self.frame.info["pd_geometry"] = ((400, 300), 20, (400, 300), (0, 0))
        self.assertFalse(layout(self.frame, word("Чай"), "Чай").lines)


if __name__ == "__main__":
    unittest.main()
