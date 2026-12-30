"""Synthetic examples only. All real labelled documents stay outside the repository."""
import unittest

from app.services import receipt_semantics as sem
from tools import benchmark_receipt_retail as bench

if __package__:
    from .test_receipt_semantics import POSITIVE, NEGATIVE
    from .test_receipt_semantics_911 import CONTEXT, REJECT
else:
    from test_receipt_semantics import POSITIVE, NEGATIVE
    from test_receipt_semantics_911 import CONTEXT, REJECT


EXTRA = {
    "МОЛ.ПРОСТОКВ.ПАСТ. 3.2% БЗМЖ 930мл": ["Молоко"],
    "Мол. питьев. ультрап. 2,5 % т/п 1л": ["Молоко ультрапастеризованное"],
    "Мол безлакт. ЭкоНива 1,5% 1 л": ["Молоко безлактозное"],
    "КЕФ. Простокв. 1% ПЭТ 930г": ["Кефир"],
    "Смет. Вкуснотеев. 15% БЗМЖ 180 г": ["Сметана"],
    "Твор. класс. 5% БЗМЖ 200 г": ["Творог"],
    "Масл. сливоч. традиц. 82,5% БЗМЖ 180г": ["Сливочное масло"],
    "Сыр Росс. полутвердый БЗМЖ 50% 200г": ["Сыр российский"],
    "Сыр Голл. Брест-Литовск 45% 180 г": ["Сыр голландский"],
    "Сыр творож. 60% 140г": ["Творожный сыр"],
    "Хлоп. овсян. Ясно Солнышко 500 г": ["Овсяные хлопья"],
    "Круп. гречн. ядр. Увелка 800г": ["Гречка"],
    "Мука пшен. хлебопек. в/с Макфа 2 кг": ["Мука пшеничная"],
    "Рис длиннозерн. басм. Мистраль 900 г": ["Рис басмати", "Рис"],
    "Рис круглозерн. шлиф. фас. 800г": ["Рис круглозерный", "Рис"],
    "Рис пропар. длиннозерн. 1 кг": ["Рис пропаренный", "Рис"],
    "Макар. спаг. Makfa 400г": ["Макароны спагетти"],
    "Яйцо кур. стол. Окское C1 10шт": ["Яйца"],
    "Яйцо перепел. 20 шт": ["Перепелиные яйца"],
    "Петелинка филе грудки кур. охл. 500г": ["Куриная грудка", "Куриное филе"],
    "Филе грудки инд. охл. Индилайт 600г": ["Грудка индейки", "Филе индейки"],
    "Фарш говяж. Мираторг охл. 400г": ["Говяжий фарш"],
    "Фарш свин. Черкизово 450г": ["Свиной фарш"],
    "Огур. короткоплодные вес.": ["Огурцы"],
    "Томаты розовые весовые": ["Томаты"],
    "Лук репч. желтый вес": ["Лук"],
    "Картоф. мытый фас. 2 кг": ["Картофель"],
    "Банан вес.": ["Бананы"],
    "Хлеб бород. нарезка 400г": ["Хлеб бородинский"],
}
UNSAFE = (
    "Мол. простокв. паст. соевое", "Мол. простокв. паст. кокосовое 3%",
    "Мол. простокв. паст. без молока", "Мол. Простокв. паст. СЗМЖ",
    "Масл. сливоч. спред 72%", "Сыр. продукт Росс. 45%", "Сыр голл. росс.",
    "Мол. Простокв. паст. 3% 1%", "Мол простокв паст 1л 2л", "Сыр Голл. 90%",
    "Сыр росс. 2л", "Сыр голл. ПЭТ 45%", "КЕФ. Мираторг 2%", "Сыр голл. Макфа",
    "Фарш говяж. Индилайт охл.", "Фарш кур. говяж. охл.", "Филе грудки инд. кур.",
    "Мясо инд. фарш растительный", "Яйца перепел. С0 10шт", "Яйцо кур. стол. С1 С2 10шт",
    "Рис Мистраль басм. жасмин 900г", "Рис басм. пропар. 950г", "Рис басм. с кур.",
    "Круп. гречн. ядр. БЗМЖ", "Макар. спаг. охл.", "Огур. вес. фас.", "Хлеб бород. 5%",
    "Мол.", "Сливоч.", "Масл.", "Индилайт охл.", "ВЕС.", "С1 10шт", "Скидка сыр росс. 50%",
    "Шампунь МОЛ.ПРОСТОКВ.ПАСТ.", "Корм филе грудки кур. охл.", "Лосьон мол. паст. 250 мл",
)


class RetailTests(unittest.TestCase):
    def test_new_ordered_names(self):
        names = set(sem.base_names()) | set(sem._BASES)
        for item, expected in EXTRA.items():
            with self.subTest(item=item):
                self.assertFalse(sem.suggest_name(item) or sem.candidates(item) or sem.context_candidates(item))
                result = sem.retail_candidates(item)
                self.assertEqual(result, expected)
                self.assertTrue(set(result) <= names)
                self.assertLessEqual(len(result), 3)

    def test_no_previous_suggestion_repeated(self):
        self.assertEqual(sem.candidates("Яйца перепел. 20 шт"), ["Перепелиные яйца"])
        self.assertEqual(sem.retail_candidates("Яйца перепел. 20 шт"), [])
        for item in (*POSITIVE, *sem.base_names(), *sem._BASES, *(s for g in CONTEXT.values() for s in g)):
            self.assertEqual(sem.retail_candidates(item), [], item)

    def test_safety_and_input_limits(self):
        for group in (*NEGATIVE.values(), *REJECT.values(), UNSAFE,
                      (None, [], 1, "", "Кеф.\nПростокв.", "Кеф.\r", " " * 160 + "Банан вес.")):
            for item in group:
                self.assertEqual(sem.retail_candidates(item), [], item)

    def test_do_not_ignore_unknown_context(self):
        for item in (*EXTRA, *sem.base_names(), *sem._BASES, *(s for g in CONTEXT.values() for s in g)):
            for fmt in ("Корм для животных {}", "Скидка {}", "Крем с ароматом {}", "{} с добавками",
                        "Лосьон {}", "Отмена {}", "{} + сок"):
                self.assertEqual(sem.retail_candidates(fmt.format(item)), [], item)

    def test_benchmark_document_isolation_and_metrics(self):
        docs = [("jpg", (("Томаты", "Сыр"), ("Рис",)), ("Томаты", "Рис")),
                ("pdf", (("Томаты", "Сыр"), ("Рис",)), ("Другая метка", "Рис"))]
        split = bench.assign(docs)
        self.assertEqual(split[0], split[1])
        grouped = bench.measure(docs, split, False)
        separate = bench.measure(docs, split, True)
        self.assertEqual(grouped["all"]["queries"], 4)
        self.assertEqual(separate["all"]["queries"], 6)
        self.assertEqual(grouped["all"]["train_nn"]["answered"], 0)
        self.assertEqual(grouped["all"]["retail"]["top1"], 2)
        self.assertNotIn("Томаты", str(grouped))

    def test_benchmark_search_uses_only_training_neighbours(self):
        query = "Яблоко красное"
        docs = [("jpg", ((query,),), ("Бананы",)), ("pdf", ((query + " фас.",),), ("Томаты",))]
        scores = bench.measure(docs, [0, 1], False)["all"]
        self.assertEqual(scores["train_nn"]["answered"], 2)
        self.assertEqual(scores["train_nn"]["top1"], 0)
        self.assertEqual(scores["train_nn"]["top3"], 0)
