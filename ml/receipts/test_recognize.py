"""Проверки публичного распознавателя без загрузки весов или сети."""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

if __package__:
    from . import recognize as r
else:
    import recognize as r


def box(x, y, text, score):
    """Создать фрагмент EasyOCR с координатами левого верхнего угла."""
    return [[(x, y), (x + 20, y), (x + 20, y + 10), (x, y + 10)], text, score]


def segment(text, values=None):
    """Создать сегмент Whisper, при наличии оценок — со словами и вероятностями."""
    words = None if values is None else [
        SimpleNamespace(word=w, probability=p) for w, p in zip(text.split(), values, strict=True)]
    return SimpleNamespace(text=text, words=words)


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        """Зафиксировать версии подменяемых внешних пакетов."""
        patcher = patch.object(r, "version", return_value="1.2.3")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_camera_and_upload_read_fragments_in_print_order(self):
        """Проверить сортировку прямоугольников, обе оценки и независимость источника."""
        reader = Mock()
        reader.readtext.return_value = [
            box(180, 51, "149.80", .821), box(8, 105, "ИТОГО 214.80", .99),
            box(70, 50, "2 шт × 74.90 =", .77), box(10, 52, "MOЛОКО", .761),
            box(12, 72, "Тамаринд 65,00", .4), box(5, 5, "ул. Баумана, 7", .97),
        ]
        prepared = object()
        with patch.object(r, "_reader", return_value=reader), patch.object(
            r.prepare, "frame", return_value=prepared
        ) as frame:
            for source, suffix in (("photo", ".jpg"), ("file", ".webp"), ("file", ".png")):
                with self.subTest(source=source, suffix=suffix):
                    path = Path("receipt" + suffix)
                    engine, (milk, unknown) = r.recognize(path, source)
                    frame.assert_called_with(path)
                    reader.readtext.assert_called_with(prepared, detail=1, paragraph=False)
                    self.assertIn("easyocr/1.2.3:craft+cyrillic_g2[ru,en];w1000", engine)
                    self.assertEqual(milk["raw_text"], "MOЛОКО 2 шт × 74.90 = 149.80")
                    self.assertEqual((milk["quantity"], milk["unit"], milk["price"]),
                                     (2, "шт", 149.8))
                    self.assertEqual((milk["method"], milk["proposed_name"], milk["match_score"]),
                                     ("ocr", "молоко", 1.))
                    self.assertAlmostEqual(milk["read_score"], (.821 + .77 + .761) / 3)
                    self.assertIsNone(unknown["proposed_name"])
                    self.assertGreaterEqual(unknown["match_score"], 0.)
                    self.assertLess(unknown["match_score"], 1.)
                    self.assertEqual(unknown["read_score"], .4)

    def test_service_lines_and_separate_price(self):
        """Отсеять адрес, кассу и итог, оставив неизвестный товар для ручной правки."""
        lines = [
            "ООО Ромашка", "г. Москва", "Москва, ул. Садовая, д. 5", "КАССА 2",
            "ИНН 1234567890", "03.12.2026 12:45", "Молоко 3,2% 930 мл",
            "Цена * кол 74,90 * 2 шт. = 149,80 руб.", "НДС 10%",
            "Признак агента по предмету расчета Агент", "Тлф. поставщика 123456789",
            "123456, Москва, Центральный округ, ул 8", "Марта, д 10, стр 14",
            "Домик в деревне", "94,30", "Яблоки 0,530 кг × 99.00",
            "ИТОГ 296.57", "Оплата картой", "СДАЧА 0.00", "Спасибо за покупку!",
            "Предварительная оплата (аванс) 0.00", "№ авт. X5D", "СНО ОСН",
        ]
        rows = r._receipt(((s, []) for s in lines), "pdf_text")
        self.assertEqual([x["proposed_name"] for x in rows], ["молоко", None, "яблоки"])
        self.assertEqual([(x["quantity"], x["unit"], x["price"]) for x in rows],
                         [(2, "шт", 149.8), (None, None, 94.3), (.53, "кг", 52.47)])
        self.assertEqual(rows[1]["raw_text"], "Домик в деревне\n94,30")
        self.assertTrue(all(x["read_score"] is None for x in rows))

    def test_mixed_pdf_renders_only_the_scan(self):
        """Смешанный PDF сохраняет порядок, растровая страница не подменяет текстовые."""
        doc, pdfium = MagicMock(), Mock()
        pages = [MagicMock() for _ in range(3)]
        for page, text in zip(pages, ("Хлеб 42.00", " \r\n", "Кефир 76,10"), strict=True):
            page.get_textpage.return_value.get_text_bounded.return_value = text
        pages[1].get_size.return_value = 200, 400
        bitmap = pages[1].render.return_value
        bitmap.width, bitmap.height = 500, 1000
        image = bitmap.to_numpy.return_value.reshape.return_value
        pdfium.PdfDocument.return_value = doc
        doc.__len__.return_value = 3
        doc.__getitem__.side_effect = pages
        prepared = object()
        with patch.dict(sys.modules, pypdfium2=pdfium), patch.object(
            r.prepare, "frame", return_value=prepared
        ) as frame, patch.object(
            r, "_ocr", return_value=[("Соль 1 кг 30.50", [.6])]
        ) as ocr:
            engine, rows = r.recognize(Path("receipt.PDF"), "file")
        frame.assert_called_once_with(image)
        ocr.assert_called_once_with(prepared)
        for i in (0, 2):
            pages[i].render.assert_not_called()
        self.assertIn("pypdfium2/1.2.3+easyocr", engine)
        self.assertEqual([(x["proposed_name"], x["method"], x["read_score"]) for x in rows],
                         [("хлеб", "pdf_text", None), ("соль", "ocr", .6),
                          ("кефир", "pdf_text", None)])
        for page in pages:
            page.get_textpage.return_value.close.assert_called_once()
            page.close.assert_called_once()
        bitmap.close.assert_called_once()
        doc.close.assert_called_once()

    def test_numbered_receipt_wraps_name_and_skips_supplier(self):
        """Не превращать перенос названия и реквизиты поставщика в товары."""
        lines = [
            "Москва, площадь 2", "1. Молоко пастеризованное", "3,2%, 930 мл",
            "Цена * Кол", "74.90 * 2 шт. = 149.80", "Признак агента Агент",
            "Тлф. поставщика 123", "2. [М+] Хлеб 6x30г", "ржаной 300 г",
            "Цена * Кол 51.00 * 1 шт. = 51.00", "ИТОГО 200.80",
        ]
        rows = r._receipt(((s, []) for s in lines), "pdf_text")
        self.assertEqual([(v["proposed_name"], v["quantity"], v["unit"], v["price"])
                          for v in rows], [("молоко", 2, "шт", 149.8), ("хлеб", 1, "шт", 51)])
        self.assertIn("3,2%, 930 мл", rows[0]["raw_text"])

    def test_voice_word_scores_and_decimal(self):
        """Сохранить дробное количество; оценка позиции не включает слова соседей."""
        model = Mock()
        model.transcribe.return_value = (iter([
            segment("Молоко 1,5 литра, хлеб и яйца.", [.91, .61, .83, .4, .99, .71]),
            segment("Гуава."),
        ]), None)
        with patch.object(r, "_whisper", return_value=model):
            engine, rows = r.recognize(Path("voice.webm"), "voice")
        model.transcribe.assert_called_once_with("voice.webm", language="ru", word_timestamps=True)
        self.assertIn("faster-whisper/1.2.3:small-int8", engine)
        self.assertEqual([x["proposed_name"] for x in rows], ["молоко", "хлеб", "яйца", None])
        self.assertEqual(rows[0]["raw_text"], "Молоко 1,5 литра")
        self.assertEqual((rows[0]["quantity"], rows[0]["unit"], rows[0]["price"]),
                         (1.5, "л", None))
        self.assertAlmostEqual(rows[0]["read_score"], (.91 + .61 + .83) / 3)
        self.assertEqual([x["read_score"] for x in rows[1:]], [.4, .71, None])
        self.assertTrue(all(x["method"] == "asr" for x in rows))

    def test_spoken_quantities_and_optional_prices(self):
        """Прочитать словесные числа и единицы до и после названия."""
        for text, expected in [
            ("полтора литра молока", ("молоко", 1.5, "л", None)),
            ("две целых пять сотых кг яблок", ("яблоки", 2.05, "кг", None)),
            ("ноль запятая семь килограмма бананов", ("бананы", .7, "кг", None)),
            ("два с половиной литра кефира", ("кефир", 2.5, "л", None)),
            ("пол-литра воды", ("вода", .5, "л", None)),
            ("полкило картошки", ("картофель", .5, "кг", None)),
            ("сто двадцать пять граммов сыра", ("сыр", 125., "г", None)),
            ("яйца десять штук за сто двадцать рублей", ("яйца", 10., "шт", 120.)),
            ("три огурца по десять рублей", ("огурцы", 3., "шт", 30.)),
            ("три огурца", ("огурцы", 3., "шт", None)),
            ("яблоки 1.75 кг", ("яблоки", 1.75, "кг", None)),
            ("гречка", ("гречка", None, None, None)),
        ]:
            with self.subTest(text=text):
                row, = r._voice([segment(text)])
                self.assertEqual(tuple(row[k] for k in ("proposed_name", "quantity", "unit",
                                                         "price")), expected)

    def test_catalog_match_and_version(self):
        """Проверить опечатку, многословное имя и отпечаток фактического каталога."""
        self.assertEqual(r._match("Моллоко 3,2%")[0], "молоко")
        self.assertEqual(r._match("Филе курицы охлаждённое")[0], "куриное филе")
        self.assertEqual(r._match("Творожок детский Агуша Черника")[0], "творог")
        self.assertEqual(r._match("Творожок детский Агуша Клубника-Банан")[0], "творог")
        self.assertIsNone(r._match("Батончик Snickers")[0])
        self.assertIsNone(r._match("термос стальной")[0])
        digest = r.hashlib.sha256(Path(r.__file__).with_name("catalog.txt").read_bytes()).hexdigest()
        self.assertIn(digest[:16], r.MATCHER_VERSION)

    def test_model_loaders_are_local_lazy_and_cpu_only(self):
        """Проверить параметры обоих загрузчиков без создания файлов или сетевого запроса."""
        easyocr, whisper = Mock(), Mock()
        r._reader.cache_clear()
        r._whisper.cache_clear()
        self.addCleanup(r._reader.cache_clear)
        self.addCleanup(r._whisper.cache_clear)
        with patch.dict(sys.modules, easyocr=easyocr, faster_whisper=whisper), patch.dict(os.environ):
            self.assertIs(r._reader(), r._reader())
            self.assertIs(r._whisper(), r._whisper())
            self.assertTrue(Path(os.environ["HF_HOME"]).is_relative_to(r._CACHE))
        easyocr.Reader.assert_called_once()
        kwargs = easyocr.Reader.call_args.kwargs
        self.assertEqual(easyocr.Reader.call_args.args, (["ru", "en"],))
        self.assertFalse(kwargs["gpu"])
        for key in ("model_storage_directory", "user_network_directory"):
            self.assertTrue(Path(kwargs[key]).is_relative_to(r._CACHE))
        whisper.WhisperModel.assert_called_once_with(
            "small", device="cpu", compute_type="int8",
            download_root=str(r._CACHE / "huggingface" / "hub"))


if __name__ == "__main__":
    unittest.main()
