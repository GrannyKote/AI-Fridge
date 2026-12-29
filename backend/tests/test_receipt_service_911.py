"""Synthetic fiscal fields mixed with genuine rows. Never deduplicate purchases."""
from unittest import TestCase

from app.services.recognition import preview, Unreadable


class ReceiptServiceRows(TestCase):
    def test_damaged_vat_field_is_not_a_line_total(self):
        for tail in ("НДС 109", "НДС 207", "НДС 10", "HДC 1234"):
            raw = "Картофель 500 г 69,90 "+tail
            row, = preview("receipt",raw)["items"]
            self.assertEqual((row["name"],row["price"],row["quantity"],row["raw"]),
                             ("Картофель",69.9,500,raw))
        for fragment in ("расчета 134", "Расчёта с покупателем 1", "Время расчета 101",
                         "1 - ИТОГ 250", ">> Скидка 19,90"):
            with self.subTest(fragment=fragment), self.assertRaises(Unreadable):
                preview("receipt",fragment)
        row, = preview("receipt", "Кофе Итог 200 г 300,00")["items"]
        self.assertEqual(row["name"], "Кофе итог")

    def test_ocr_receipt_footer_with_decorations(self):
        for footer in ("*** Сумма НДС 10% = 8,80", "1 - СУММА БЕЗ НДС 80,00",
                       ">> Оплата картой 65,00", "СБП: сумма оплаты 160,00",
                       "ТЕРМ.: безналичными = 80,00", "№3 НДС20% 20,00",
                       "Секция 1: итого к оплате 105,00", "A ИTOГO 125,00"):
            with self.subTest(footer=footer), self.assertRaises(Unreadable):
                preview("receipt", footer)
        for item in ("Шоколад Карта 100 г 99,00", "Конфеты Итого 50,00",
                     "Кофе без НДС 10% 250 г 120,00", "Сок наличный 90,00"):
            self.assertEqual(preview("receipt", item)["items"][0]["raw"], item)

    def test_codes_only_removed_from_product_name(self):
        self.assertEqual(preview("receipt", "[М+] Мол паст 900 мл 120,00")["items"][0]["name"], "Молоко паст")
        for raw in ("[М+] Молоко 3,2% 900 мл 120,00", "Артикул 12345 Молоко 3,2% 900 мл 120,00",
                    "4601234567893 Молоко 3,2% 900 мл 120,00"):
            row, = preview("receipt", raw)["items"]
            self.assertEqual(row, dict(name="Молоко 3,2%", raw=raw, quantity=900, unit="мл", price=120))

    def test_payment_noise_never_becomes_food(self):
        for text in ("Экономия 10,00", "Баланс баллов 120,00", "ОКРУГЛЕНИЕ 0,01",
                     "Банковская карта 50,00", "ВСЕГО 50,00", "Всего: 2 шт",
                     "Вес нетто 500 г", "Масса брутто 1 кг", "Позиции 3", "Позиция № 8",
                     "Сумма без скидки 85,00", "Ставка НДС 10% 4,55", "Зачёт предоплаты 50,00",
                     "Накоплено 120", "Баллы к списанию 12", "Списано бонусов 9,00",
                     "Код товара 11111", "Артикул: 34567", "ШК 123456789", "PLU 2345",
                     "Оператор фискальных данных 12345", "Товаров 2", "К оплате 90,00",
                     "Ваша экономия 10,00", "Кешбэк 5,00", "Оплатили картой 80,00"):
            with self.subTest(text=text):
                rows = preview("receipt", "Хлеб 1 шт 50,00\n"+text+"\nИтого 50,00")["items"]
                self.assertEqual([x["name"] for x in rows], ["Хлеб"])
                with self.assertRaises(Unreadable):
                    preview("receipt", text)

    def test_no_crossing_service_boundary_or_dropping_repeats(self):
        raw = "Молоко 1 л 80,00"
        rows = preview("receipt", raw+"\nБаланс баллов\n123,00\n"+raw)["items"]
        self.assertEqual([x["raw"] for x in rows], [raw, raw])

    def test_names_with_similar_words_are_purchases(self):
        for name in ("Молоко Дом в деревне", "Сок Баланс", "Сыр Экономия вкуса",
                     "Кофе Карта мира", "Позиция тестовая", "Артикул 12345 Кефир", "Всего хорошего чай"):
            row, = preview("receipt", name+" 2 шт 50,00")["items"]
            self.assertEqual((row["quantity"], row["price"]), (2, 50))
