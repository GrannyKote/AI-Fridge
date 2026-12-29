"""Only synthetic receipts, unrelated to the contents of the H1 corpus."""
import unittest

from app.services.receipt_tables import rebuild_tables
from app.services.recognition import _items, _receipt_total, preview


class RebuildTables(unittest.TestCase):
    def test_user_sees_original_columns_and_wraps_even_on_repeats(self):
        first = "1. Рис\nбурый\nЦена * Кол 50.00 * 2 шт = 100.00"
        second = "1. Рис бурый\nЦена * Кол\n50.00 * 2 шт = 100.00"
        third = "3. Чай\nзелёный\n70.00\n2 шт\n140.00"
        text = first + "\nПредмет расчета Товар\n" + second + "\nТовар Цена Количество Сумма\n" + third
        rows = preview("receipt", text)["items"]
        self.assertEqual([i["raw"] for i in rows], [first, second, third])
        self.assertEqual([i["price"] for i in rows], [100, 100, 140])

    def test_numbered_wrapped_package(self):
        text = ("1. Молоко пастеризованное\n3,2%, 900 мл\n"
                "Цена * Кол 95.50 * 2 шт. = 191.00\nНДС 10% 17.36\n"
                "Способ расчета Полный расчет\nПредмет расчета Товар\n"
                "Тел. поставщика +00000000000\nИНН поставщика 0000000000\nИТОГО\n191.00")
        rebuilt = rebuild_tables(text)
        self.assertIn("1. Молоко пастеризованное 3,2%, 900 мл\n95.50 * 2 шт. = 191.00", rebuilt)
        self.assertEqual(rebuild_tables(rebuilt), rebuilt)
        self.assertEqual(_receipt_total(rebuilt.splitlines()), 191)
        self.assertNotIn("поставщика", rebuilt)
        item, = _items(rebuilt, False)
        self.assertEqual((item["quantity"], item["unit"], item["price"]), (1800, "мл", 191))

    def test_wrapped_calculation_with_explicit_weight(self):
        raw = "2) Груши\nзелёные\nЦена × Количество:\n160,00 × 0,375 кг\n= 60,00 ₽"
        value = rebuild_tables(raw)
        self.assertEqual(value, "2) Груши зелёные\n160,00 × 0,375 кг = 60,00 ₽")
        item, = _items(value, False)
        self.assertEqual((item["quantity"], item["unit"], item["price"]), (.375, "кг", 60))

    def test_columns_require_header_and_arithmetic(self):
        for header, cells in [("Товар Кол-во Цена Сумма", "2\n70.00\n140.00"),
                              ("Наименование Цена Количество Стоимость", "70.00\n2\n140.00")]:
            raw = header + "\n1. Чай\nлистовой\n" + cells + "\nИтого 140.00"
            value = rebuild_tables(raw)
            self.assertIn("1. Чай листовой\n2 70.00 140.00", value)
            item, = _items(value, False)
            self.assertEqual((item["name"], item["quantity"], item["unit"], item["price"]),
                             ("Чай листовой", None, None, 140))
            bad = raw.replace("140.00", "147.00")
            self.assertEqual(rebuild_tables(bad), bad)
        raw = "1. Чай\nлистовой\n70.00\n2\n140.00"
        self.assertEqual(rebuild_tables(raw), raw)

    def test_repeats_not_deduplicated_or_double_counted(self):
        text = "\n".join(f"{i}. Хлеб\nЦена * Кол 45.00 * 1 шт = 45.00" for i in (1, 2))
        entries = _items(rebuild_tables(text), False)
        self.assertEqual([item["price"] for item in entries], [45, 45])

    def test_only_goods(self):
        raw = ("1. Подписка\nЦена * Кол 40.00 * 1 = 40.00\nНДС 20% 6.67\n"
               "Способ расчёта Полный расчёт\nПредмет расчёта Услуга\n"
               "2. Рис\nЦена * Кол 90.00 * 1 шт = 90.00\nКод формы ФД 1\n"
               "Форма оплаты Аванс 130.00\nИТОГО 130.00")
        result = rebuild_tables(raw)
        self.assertEqual([item["name"] for item in _items(result, False)], ["Рис"])
        self.assertIn("ИТОГО 130.00", result)

    def test_discontinuous_malformed_or_already_priced(self):
        bill = "\nЦена * Кол 70.00 * 2 шт = 140.00"
        for previous in ["1. Рис 19.00", "1. ИТОГО", "1. НДС", "1. Чай\nИНН 0000000000",
                         "1. Рис\n\nВысший сорт", "1. Чай\n2. Хлеб 15.00", "Рис", ""]:
            self.assertEqual(rebuild_tables(previous + bill), previous + bill)
        for damaged in ["Цена х ??? 70.00 х 2 шт = 140.00",
                        "Цена х Кол 70.00 х 2 шт = 141.00",
                        "Цена х Кол 70.00 х 2 шт = 14О.00"]:
            raw = "1. Чай\n" + damaged
            self.assertEqual(rebuild_tables(raw), raw)
        self.assertNotIn("Чай\n70.00", rebuild_tables("1. Чай\nКод формы ФД 1" + bill))

    def test_preserves_photos_and_size_limits(self):
        for text in ["  Молоко 3,2% 1 л\n2 шт x 75,00 = 150,00\nИтого 150,00\n",
                     "Груши\n0,325 189.90 61.72", "Рис\nлистовой 2 50.00 100.00",
                     "1. Сыр\n" + "д" * 513 + "\nЦена * Кол 10.00 * 1 шт = 10.00"]:
            self.assertEqual(rebuild_tables(text), text)

    def test_postal_and_tender_lines_do_not_become_goods(self):
        raw = ("000000, г. Город, ул. Примерная, 1\nДом 12 стр. 8\n"
               "1. Сливы\nЦена * Кол 10.10 * 0.250 кг = 2.53\n"
               "Тип оплаты (аванс) 0.00\nИтого 2.53")
        result = rebuild_tables(raw)
        self.assertEqual([i["name"] for i in _items(result, False)], ["Сливы"])
        self.assertIn("10.10 * 0.250 кг = 2.53", result)
        self.assertIn("Итого 2.53", result)

    def test_address_boundary_keeps_branded_product(self):
        label = "Молоко Дом в деревне 1 л 80,00"
        self.assertEqual(rebuild_tables(label), label)
        self.assertIn(label, rebuild_tables("000000 г. Город, ул. Примерная\n" + label))

    def test_explicit_zero_price_not_an_unknown_price(self):
        raw = "1. Банан\nЦена * Кол 0.00 * 1 шт. = 0.00"
        item, = _items(rebuild_tables(raw), False)
        self.assertEqual((item["price"], item["unit"], item["quantity"]), (0, "шт", 1))
        invalid = "1. Сливы\nЦена * Кол 10.10 * 0.250 кг = 2.52"
        self.assertEqual(rebuild_tables(invalid), invalid)


if __name__ == "__main__":
    unittest.main()
