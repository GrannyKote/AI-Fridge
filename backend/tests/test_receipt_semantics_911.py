"""Synthetic context-only cases. No app/API initialization or database."""
from statistics import median
from time import perf_counter
import unittest

from app.services import receipt_semantics as sem
from app.services.receipt_dictionary import suggest_name
if __package__:
    from .test_receipt_semantics import NEGATIVE, POSITIVE
else:  # unittest discover -s tests
    from test_receipt_semantics import NEGATIVE, POSITIVE


CONTEXT = {
    "Молоко": (
        "Молоко питьевое пастеризованное «Домик в деревне» 3,2% 930 мл",
        "МОЛОКО Простоквашино 2.5 % 0,9л",
        "ЭкоНива молоко цельное пастеризованное 3,2% 1 л",
    ),
    "Молоко ультрапастеризованное": ("Молоко питьевое ультрапаст. 2,5% 950 мл",),
    "Молоко безлактозное": ("Молоко без лактозы Вкуснотеево 2% 1л",),
    "Молоко козье": ("Козье молоко пастеризованное 3,5% 500 мл",),
    "Кефир": ("Кефир 1% Простоквашино 930 г",),
    "Сметана": ("Сметана классическая 20% Савушкин 250г",),
    "Творог": ("Творог рассыпчатый Село Зелёное 5% 200г",),
    "Сливочное масло": ("Масло сливочное традиционное 82,5% 180г",),
    "Йогурт греческий": ("Натуральный греческий йогурт 2% 250г",),
    "Рис басмати": ("Рис длиннозёрный Басмати Мистраль шлифованный 1 кг",),
    "Рис жасмин": ("Увелка рис Жасмин длиннозёрный 800г",),
    "Рис круглозерный": ("Рис круглозёрный шлифованный 900 г",),
    "Рис белый длиннозерный": ("Рис белый длиннозёрный шлифованный 1 кг",),
    "Рис бурый": ("Националь рис бурый нешлифованный 800 г",),
    "Гречка": ("Крупа гречневая ядрица Увелка первый сорт 800 г",),
    "Овсяные хлопья": ("Геркулес хлопья овсяные Мистраль 400г",),
    "Мука пшеничная": ("Макфа мука пшеничная хлебопекарная высший сорт 2 кг",),
    "Макароны спагетти": ("Barilla спагетти из твердых сортов пшеницы 450г",),
    "Макароны перья": ("Макароны Пенне Макфа 400 г",),
    "Куриная грудка": ("Петелинка Филе грудки цыплёнка-бройлера охл. 500г",),
    "Куриные бедра": ("Бедро куриное охлажденное Троекурово 1 кг",),
    "Куриный фарш": ("Фарш из курицы охлаждённый 400 г",),
    "Грудка индейки": ("Филе грудки индейки охлажденное Индилайт 500 г",),
    "Фарш индейки": ("Фарш из индейки Пава-Пава охл. 450 г",),
    "Яйца": ("Яйцо куриное столовое Окское C1 10 шт.", "Яйца куриные столовые С0 20шт"),
}

REJECT = {
    "brand": ("Петелинка филе индейки 500г", "Индилайт филе куриное 1кг",
              "Мистраль молоко 3,2% 1л", "Рис басмати Макфа Увелка 600г",
              "Рис басмати Мистраль Мистраль 500г", "Молоко «Неизвестный бренд» 1л"),
    "products": ("Молоко овсяное Простоквашино 3% 1л", "Кефир Простоквашино со вкусом клубники",
                 "Простоквашино молоко миндальное питьевое 1 л", "Молоко козье коровье Эконива",
                 "Макфа Рис басмати жасмин 500г", "Мистраль рис длиннозерный для плова с овощами",
                 "Петелинка фарш куриный со свининой 500г", "Филе куриной грудки и индейки охл.",
                 "Салат филе грудки индейки Индилайт", "Бедро куриное в маринаде Петелинка",
                 "Сметана «клубника» Савушкин 15%", "Яйцо перепелиное Окское С1 10 шт"),
    "not_food": ("Шампунь молоко Простоквашино 250 мл", "Мыло «рис басмати» Мистраль",
                 "Пакет для яиц Окское 10 шт", "Корм для собак Петелинка филе куриное 1 кг",
                 "Возврат молоко Простоквашино 950 мл", "Скидка Мистраль рис Басмати 800г"),
    "attributes": ("Увелка рис Басмати 1л", "Рис длиннозерный Мистраль 5%", "Окское яйца 1кг",
                   "Молоко Простоквашино 1л 500 мл", "Простоквашино кефир 1% 2%", "Молоко ЭкоНива 85%",
                   "Петелинка куриное филе 0г", "Филе индейки С1 500г", "Окское яйцо С1 С0 10шт",
                   "Петелинка филе куриное охл. замороженное", "Яйцо Окское 1,5шт",
                   "Рис Мистраль 100 руб", "Молоко Простоквашино 20шт"),
}


class TestContext(unittest.TestCase):
    def test_positive_only_new(self):
        for target, group in CONTEXT.items():
            for name in group:
                with self.subTest(name=name):
                    self.assertIsNone(suggest_name(name))
                    self.assertEqual(sem.candidates(name), [])
                    self.assertEqual(sem.context_candidates(name), [target])

    def test_abstains(self):
        for group in (*NEGATIVE.values(), *REJECT.values()):
            for name in group:
                self.assertEqual(sem.context_candidates(name), [], name)

    def test_no_repeat_or_identity(self):
        for name in (*POSITIVE, *sem.base_names(), *sem._BASES):
            self.assertEqual(sem.context_candidates(name), [], name)

    def test_old_generated_negatives(self):
        for name in set(sem._BASES).union(sem.base_names()):
            for template in ("Корм для животных {}", "Скидка {}", "Крем с ароматом {}", "{} с добавками"):
                self.assertEqual(sem.context_candidates(template.format(name)), [], name)
        animals = ("курицы", "индейки", "свинины", "говядины")
        for left in animals:
            for right in animals:
                if left != right:
                    for cut in ("филе", "фарш из"):
                        self.assertEqual(sem.context_candidates(f"{cut} {left} и {right}"), [])

    def test_no_guess_from_substrings(self):
        for group in CONTEXT.values():
            for name in group:
                for template in ("Лосьон {}", "Отмена {}", "{} с добавками", "Корм {}", "{} + сок"):
                    self.assertEqual(sem.context_candidates(template.format(name)), [], name)

    def test_input_and_repeated_calls(self):
        for bad in (None, [], 42, " ", "Молоко\nПростоквашино", "Рис Мистраль\r",
                    "Молоко Простоквашино" + " " * 160):
            self.assertEqual(sem.context_candidates(bad), [])
        name = CONTEXT["Кефир"][0]
        sem.context_candidates(name).clear()
        self.assertEqual(sem.context_candidates(name), ["Кефир"])


def evaluate():
    positives = [(s, target) for target, group in CONTEXT.items() for s in group]
    negatives = [s for group in REJECT.values() for s in group]
    pool = [s for s, _ in positives] + negatives
    rows = (pool * 10)[:500]
    times = []
    for _ in range(101):
        start = perf_counter()
        for s in rows:
            sem.context_candidates(s)
        times.append((perf_counter() - start) * 1000)
    print("500 rows first, median, p95 ms", *(round(v, 3) for v in
          (times[0], median(times[1:]), sorted(times[1:])[94])))
    print("exact", sum(sem.context_candidates(s) == [t] for s, t in positives), "/", len(positives))
    print("false positives", sum(bool(sem.context_candidates(s)) for s in negatives), "/", len(negatives))
    print("groups", {k: len(v) for k, v in REJECT.items()})
