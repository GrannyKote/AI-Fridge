"""Synthetic P1 regression set. No DB, OCR, receipt corpus, weights or web access."""
from pathlib import Path
import re
from statistics import median
from time import perf_counter
import unittest
from unittest.mock import patch

from app.services import receipt_semantics as sem
from app.services.receipt_dictionary import base_names, suggest_name


# Expected options are ordered, exhaustive, and independent of the implementation.
POSITIVE = {
    "МОЛОКО коровье 2.5 % 900мл": ["Молоко"],
    "кефира 0,5 л": ["Кефир"],
    "Смет. 15% 180 г": ["Сметана"],
    "Творог зернёный 5 %": ["Творог"],
    "Крупа рисовая 1 кг": ["Рис"],
    "ЯЙЦО КУР. C1 10 шт.": ["Яйца"],
    "Рис басмати": ["Рис"],
    "Басмати 500г": ["Рис басмати", "Рис"],
    "РИС коричневый": ["Рис бурый"],
    "Рис круглозёрн.": ["Рис круглозерный"],
    "Крупа гречневая ядрица": ["Гречка"],
    "КРУПА ПЕРЛОВАЯ": ["Перловка"],
    "манка": ["Манная крупа"],
    "Хлопья Геркулес": ["Геркулес", "Овсяные хлопья"],
    "хлопья из овса": ["Овсяные хлопья"],
    "ПЕННЕ 350 г": ["Макароны перья"],
    "фарфалле": ["Макароны бантики"],
    "Спагетти": ["Макароны спагетти"],
    "Картошка": ["Картофель"],
    "Свежие   помидоры": ["Томаты"],
    "Огурец свежий": ["Огурцы"],
    "Кабачок": ["Кабачки"],
    "Банан": ["Бананы"],
    "Репчатый лук": ["Лук"],
    "молоко без лактозы 2,5%": ["Молоко безлактозное"],
    "Козье молоко 4%": ["Молоко козье"],
    "Напиток из миндаля": ["Молоко миндальное"],
    "овсяное молоко": ["Молоко овсяное"],
    "Сгущёнка с сахаром": ["Сгущенное молоко"],
    "Йогурт греч. 2%": ["Йогурт греческий"],
    "Пармезан": ["Сыр пармезан"],
    "сыр творожный": ["Творожный сыр"],
    "Филе куриной грудки": ["Куриная грудка", "Куриное филе"],
    "Филе грудки индейки": ["Грудка индейки", "Филе индейки"],
    "Фарш говяж.": ["Говяжий фарш"],
    "Фарш из свинины": ["Свиной фарш"],
    "Индюшачий фарш": ["Фарш индейки"],
    "Фарш свино-говяжий": ["Фарш смешанный"],
    "Филе цыплёнка": ["Куриное филе"],
    "Бёдра курицы": ["Куриные бедра"],
    "яйцо перепелиное": ["Перепелиные яйца"],
    "солёная селёдка": ["Сельдь соленая"],
    "Стейк треска": ["Треска стейк"],
    "Рисовая мука": ["Мука рисовая"],
    "Рисовая лапша": ["Лапша рисовая"],
}
NEGATIVE = {
    "conflict": (
        "Филе курицы и индейки", "Филе куриное свиное", "фарш свиной говяжий",
        "Фарш из курицы с говядиной", "молоко козье коровье", "Молоко овсяное паст.",
        "Творог обезжиренный 9%", "Яйца куриные перепелиные", "рис арборио басмати",
        "рис рис басмати", "Молоко 2% 3%", "кефир сметана", "Кефир 70%", "кефир 1% 2,5%",
    ),
    "substitutes": (
        "Молоко соевое", "Молоко растительное", "овсяное молоко с шоколадом",
        "Молоко рисовое", "Сметанный продукт", "Заменитель молочного жира",
        "Белок яичный", "Яйцо шоколадное", "Сырный продукт", "Фарш растительный",
    ),
    "compound": (
        "Каша рисовая", "Рис с курицей", "Сырок творожный", "Салат из помидоров",
        "Пельмени с индейкой", "Суп из трески", "Чипсы со вкусом сметаны",
        "Томаты в собственном соку", "Пюре картофельное", "Блинчики с творогом",
    ),
    "nonfood": (
        "Молочко для тела", "Мыло молоко", "Шампунь яйцо", "Пакет для риса",
        "Гель для душа кокосовое молоко", "Корм для кошек куриное филе",
        "Коробка для яиц", "Крем для рук овсяное молоко", "Жасмин", "Клей рисовый",
    ),
    "fiscal": (
        "НДС 10%", "Скидка кефир", "Молоко 100 руб", "ИТОГ 100", "ФН 1234",
        "Кассир", "Молоко 1 х 80", "ВОЗВРАТ Рис басмати", "Яйцо 99.00",
    ),
    "unclear": (
        "мол", "КУР", "филе", "фарш", "масло", "мясо", "крупа", "С1", "сыр",
        "молок", "помид", "макароны", "гр", "грудка", "перья", "гречишный",
    ),
}


class TestReceiptSemantics(unittest.TestCase):
    def test_exact_order_on_examples(self):
        for name, expected in POSITIVE.items():
            with self.subTest(name=name):
                self.assertEqual(sem.candidates(name), expected)

    def test_abstains_by_category(self):
        for group, names in NEGATIVE.items():
            for name in names:
                with self.subTest(group=group, name=name):
                    self.assertEqual(sem.candidates(name), [])

    def test_seed_migration_without_importing_settings(self):
        sql = (Path(__file__).resolve().parents[1] / "alembic" / "versions"
               / "0021_product_hierarchy.py").read_text(encoding="utf-8")
        bases = re.findall(r"\('[^']+','([^']+)'\)", sql)
        variants = re.findall(r"\('([^']+)','([^']+)',(?:[0-9.]+|NULL)\)", sql)
        self.assertCountEqual(bases, sem._BASES)
        self.assertCountEqual(variants, [(n, v) for n, vs in sem._VARIANTS.items() for v in vs])
        for parent, name in variants:
            self.assertEqual(sem.candidates(name), [parent])
        self.assertEqual(set(sem._BASES) - set(base_names()), {"Рис"})

    def test_targets_are_reviewed_and_reachable(self):
        allowed = set(sem._BASES).union(base_names())
        for name in allowed:
            self.assertNotIn(name, sem.candidates(name))
        for target, phrases in sem._GROUPS.items():
            for phrase in phrases:
                self.assertEqual(sem.candidates(phrase), [target], phrase)
        for phrase, options in sem._CHOICES.items():
            self.assertEqual(sem.candidates(phrase), [n for n in options if n.lower() != phrase])
        for options in sem._index()[1].values():
            self.assertTrue(set(options) <= allowed)
            self.assertLessEqual(len(options), 3)
            self.assertEqual(len(options), len(set(options)))

    def test_catalogue_negative_context(self):
        for name in set(sem._BASES).union(base_names()):
            for template in ("Корм для животных {}", "Скидка {}", "Крем с ароматом {}", "{} с добавками"):
                line = template.format(name)
                self.assertEqual(sem.candidates(line), [], line)

    def test_conflicting_proteins_never_suggest_a_single_species(self):
        animals = ("курицы", "индейки", "свинины", "говядины")
        for left in animals:
            for right in animals:
                if left == right:
                    continue
                for cut in ("филе", "фарш из"):
                    line = f"{cut} {left} и {right}"
                    self.assertEqual(sem.candidates(line), [], line)

    def test_bad_input_and_no_cache_of_results(self):
        for name in (None, 23, [], "", " ", "молоко\nкефир", "помидоры\n", "КЕФ\r",
                     "ПАРМЕЗАН\u2028", "помидоры" + " " * 505, "% " * 256):
            self.assertEqual(sem.candidates(name), [])
        first = sem.candidates("Филе грудки индейки")
        first.clear()
        self.assertEqual(sem.candidates("Филе грудки индейки"), ["Грудка индейки", "Филе индейки"])

    def test_absent_dictionary_only_leaves_seed(self):
        self.addCleanup(sem._index.cache_clear)
        sem._index.cache_clear()
        with patch.object(sem, "base_names", return_value=()), patch.object(sem, "suggest_name", return_value=None):
            self.assertEqual(sem.candidates("Картошка"), [])
            self.assertEqual(sem.candidates("Миндальное молоко"), [])
            self.assertEqual(sem.candidates("крупа рисовая"), ["Рис"])
            self.assertEqual(sem.candidates("Басмати"), ["Рис"])


def evaluate():
    """Non-gating local measurement. Call explicitly in a fresh interpreter."""
    negatives = [name for group in NEGATIVE.values() for name in group]
    pool = [*POSITIVE, *negatives]
    for batch, rows in (("mixed", (pool * 5)[:500]),
                        ("unknown", ["я" * 96] * 500),
                        ("long", ["я" * 512] * 500)):
        durations = []
        for _ in range(101):
            start = perf_counter()
            for row in rows:
                sem.candidates(row)
            durations.append((perf_counter() - start) * 1000)
        warm = durations[1:]
        print(batch, "first/median/p95 ms", *(round(v, 3) for v in
              (durations[0], median(warm), sorted(warm)[94])))
    for label, fn in (("P0", lambda name: [target] if (target := suggest_name(name)) else []),
                      ("P1", sem.candidates)):
        print(label, "top-1", sum(fn(n)[:1] == result[:1] for n, result in POSITIVE.items()),
              "/", len(POSITIVE), "false positives", sum(bool(fn(n)) for n in negatives), "/", len(negatives))
    print("negative groups", {g: len(v) for g, v in NEGATIVE.items()})
    print("targets with synonyms", len(sem._GROUPS))
    print("names, signatures", *(len(v) for v in sem._index()))
