"""Synthetic, isolated tests; no fixture receipts or product dictionary."""
import unittest

from app.services.receipt_title import clean_title


class ReceiptTitle(unittest.TestCase):
    def test_labelled_numbers_and_article_codes(self):
        for prefix in ("Артикул: АБ-12345", "АРТ. № 12872", "арт 0123", "арт.0051",
                       "SKU: A117Z", "PLU 00124", "Код товара 88445", "код: 4451",
                       "(арт. 1245)", "[Код позиции 7886]"):
            with self.subTest(prefix=prefix):
                self.assertEqual(clean_title(prefix + " Чай чёрный 1 сорт"), "Чай чёрный 1 сорт")

    def test_suffixes_and_separators(self):
        title = "Сыр «Город» 45%, сорт Экстра 200 г"
        for suffix in (" (арт. № 0087)", " [SKU: 0123]", ", артикул 1234", " | PLU 7788",
                       " код товара: 2345", " НДС 10%", " Без НДС"):
            with self.subTest(suffix=suffix):
                self.assertEqual(clean_title(title + suffix), title)

    def test_valid_barcodes(self):
        for prefix in ("4601234567893", "96385074", "036000291452", "Ш/К 4601234567893",
                       "Штрих-код: 96385074", "EAN-13: 4601234567893", "UPC-A 036000291452"):
            with self.subTest(prefix=prefix):
                self.assertEqual(clean_title(prefix + " Крупа № 2"), "Крупа № 2")
        self.assertEqual(clean_title("Печенье (EAN: 96385074)"), "Печенье")

    def test_unknown_or_invalid_codes_remain(self):
        for value in ("4601234567894 Хлеб", "00000000 Молоко", "001234 Печенье",
                      "EAN-13: 96385074 Молоко", "ШК: 96385073 Сок", "Чай 96385074",
                      "96385074А Хлеб", "Код да Винчи", "Арт кофе", "Вода SKU TEA",
                      "Код: 450 мл молоко", "арт 20% Сыр", "Арт 100г Печенье",
                      "Печение (арт. 1234]", "Чай (другая метка 088)", "Бренд А-245",
                      "Печенье арт 1123 с орехами", "Кофе (код: неизвестен)"):
            with self.subTest(value=value):
                self.assertEqual(clean_title(value), value)

    def test_markers_do_not_damage_brand_pack_or_fat(self):
        title = "Молоко Дом в деревне 3,2% 2 × 900 мл"
        for mark in ("[м]", "[М+]", "[М-]", "[M+]", "[m-]"):
            self.assertEqual(clean_title(mark + title), title)
            self.assertEqual(clean_title(title + " " + mark), title)
        for value in ("Молоко [М+] ГОСТ 3.5%", "Молоко [МХ]", "Сыр M 50% 0,25 кг",
                      "М&М 90 г", "Дом в деревне 1 л", "Яйцо C0 10 шт", "Товар дня",
                      "7 дней 2,5%", "Мука ГОСТ 26574-2017", "Сыр 100% НДС 13%"):
            self.assertEqual(clean_title(value), value)

    def test_multiple_annotations_and_idempotence(self):
        name = "Кефир Марка 2,5% 1 л"
        annotated = "Товар: [М+] 4601234567893 " + name + " (SKU: 0042) НДС 10%"
        self.assertEqual(clean_title(annotated), name)
        self.assertEqual(clean_title(clean_title(annotated)), name)
        self.assertEqual(clean_title("Наименование товара: Вода 1,5 л"), "Вода 1,5 л")

    def test_no_title_no_edit(self):
        for value in ("", "  ", "SKU 1234", "[М+] 000", "[М+] SKU 1234", "Артикул: 22 250 мл",
                      "арт 1234 2,5%", "Товар: [М+]", "ШК: 96385074",
                      "Чай\nSKU 1234", "арт 1234 " + "а" * 513):
            self.assertEqual(clean_title(value), value)


if __name__ == "__main__":
    unittest.main()
