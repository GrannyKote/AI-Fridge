"""Synthetic examples only. No upstream files, app settings, network or database."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.services import receipt_dictionary as dictionary
from app.services.receipt_dictionary import suggest_name
from tools import export_receipt_dictionary as exporter


class Suggestions(unittest.TestCase):
    def test_bundle_contains_only_reviewed_names(self):
        names = json.loads(dictionary.RESOURCE.read_text(encoding="utf-8"))
        self.assertEqual(len(names), 263)
        self.assertTrue(dictionary.approved(names))
        self.assertFalse(dictionary.approved(names + ["новое имя"]))
        self.assertFalse(dictionary.approved([{"name": "кефир"}]))
        self.assertEqual(set(dictionary._load().values()), set(names))
        self.assertTrue(all(suggest_name(name.upper()) is None for name in names))
        for key, target in dictionary._load().items():
            if key != target:
                self.assertEqual(suggest_name(key), target.capitalize())

    def test_abbreviations_and_whole_words(self):
        for text, expected in [
            ("Филе КУРИНОЕ", "Куриное филе"), ("Гречневая крупа", "Гречка"),
            ("Соус соевый", "Соевый соус"), ("  ЧЁРНЫЙ   РИС ", "Рис черный"),
            ("Кур. грудка", "Куриная грудка"), ("Яйцо куриное С1", "Яйца"),
            ("ОГУР.", "Огурцы"), ("Овсяное молоко", "Молоко овсяное"),
            ("Яйца перепелиные", "Перепелиные яйца"), ("Козье молоко", "Молоко козье"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(suggest_name(text), expected)

    def test_explicit_percent_only_on_supported_dairy(self):
        for text, expected in [
            ("КЕФ. 2.5 %", "Кефир"), ("Творог 5%", "Творог"), ("Сметана 15%", "Сметана"),
            ("Мол. 3,2%", "Молоко"), ("Молоко ультрапаст 1,5%", "Молоко ультрапастеризованное"),
            ("Безлактозное молоко 2%", "Молоко безлактозное"),
            ("Масло сливочное 82,5%", "Сливочное масло"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(suggest_name(text), expected)
        for text in ["Гречка 5%", "Молоко 89,90%", "Молоко 3,2", "Сметана 15% 200г", "Кефир 3,2% 99,00"]:
            self.assertIsNone(suggest_name(text))

    def test_no_fuzzy_guess_or_identity(self):
        for text in ["Мол", "МОЛ.", "Рис", "Масло", "Сыр", "Твор. сырок", "Кефер", "Греч. хлопья",
                     "Кефир", "КЕФИР.", "Молоко 3,2% Марка", "Молоко кокосовое 5%",
                     "Рис с овощами", "Филе", "Ирис", "Молоко + кефир", "Кефир\n2%",
                     "Мoлоко 2%", "Кефир 2%\x00", "а" * 513, "", None, 123, {}]:
            with self.subTest(text=text):
                self.assertIsNone(suggest_name(text))

    def test_competing_candidates_removed_regardless_of_order(self):
        names = ["соевый соус", "соус соевый"]
        for batch in (names, names[::-1]):
            self.assertEqual(dictionary._index(batch), {})

    def test_no_breakage_when_resource_missing_invalid_or_unreviewed(self):
        self.addCleanup(dictionary._load.cache_clear)
        for result in [FileNotFoundError(), ValueError(), "{", '["кефир"]', '[1]', '{"name":"кефир"}']:
            with patch.object(Path, "read_text", side_effect=[result]) as read:
                dictionary._load.cache_clear()
                self.assertIsNone(suggest_name("КЕФ."))
                self.assertIsNone(suggest_name("КЕФ."))
                read.assert_called_once()


class Audit(unittest.TestCase):
    def setUp(self):
        self.h1 = Path(self.enterContext(TemporaryDirectory()))
        self.folder = self.h1 / "md"
        self.folder.mkdir()
        self.current = self.folder / "catalog.csv"
        self.previous = self.folder / "catalog-v2.csv"
        initial = ",,,2026-11-01T00:00:00+03:00,до отсечек\n"
        self.current.write_text(
            "молоко" + initial + "паста" + initial + "картофель" + initial + "тест42" + initial
            + "условный пример,,,2026-11-02T00:00:00+03:00,до отсечек\n"
            + "другой пример,,,2026-11-01T00:00:00+03:00,другой источник\n"
            + "ещё пример,1,шкаф,2026-11-01T00:00:00+03:00,до отсечек\n", encoding="utf-8")
        self.previous.write_text(
            "Молоко,,\nПаста,,\nТест42,,\nУсловный пример,,\nДругой пример,,\nЕщё пример,,\n",
            encoding="utf-8")

    def test_only_initial_unannotated_names_in_both_snapshots(self):
        names, counts = exporter.select_names(self.h1)
        self.assertEqual(names, ["молоко"])
        self.assertEqual(counts, dict(current=7, previous=6, current_excluded=3, initial=4,
                                      common=3, invalid=1, skipped=1, exported=1))

    def test_changed_snapshot_never_written_or_echoed(self):
        output = io.StringIO()
        with patch.object(sys, "argv", ["export", str(self.h1), "--write"]), \
                patch.object(Path, "write_bytes") as write, redirect_stdout(output), redirect_stderr(output):
            with self.assertRaises(SystemExit) as error:
                exporter.main()
        self.assertEqual(error.exception.code, 2)
        write.assert_not_called()
        self.assertNotIn("условный пример", output.getvalue())
        self.assertNotIn("молоко", output.getvalue())

    def test_bad_width_duplicate_and_symlink_fail_closed(self):
        for payload in ["Тест,примечание\n", "Тест,,\nТЕСТ,,\n"]:
            self.previous.write_text(payload, encoding="utf-8")
            with self.assertRaises(ValueError):
                exporter.select_names(self.h1)
        self.previous.unlink()
        self.previous.symlink_to(self.current)
        with self.assertRaises(ValueError):
            exporter.select_names(self.h1)
