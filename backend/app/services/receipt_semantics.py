"""Local suggestions for human review. No product IDs, stock changes or user data cache."""
from collections import defaultdict
from functools import lru_cache
import re
from unicodedata import normalize

from .receipt_dictionary import base_names, suggest_name


# Clean-install base_product names from migration 0021. No deployment-specific IDs.
# The tests compare these and the nine initial variants with the migration itself.
_BASES = ("Молоко", "Кефир", "Сметана", "Творог", "Рис", "Яйца")
_VARIANTS = {
    "Молоко": ("Молоко 2,5%", "Молоко 3,2%"),
    "Кефир": ("Кефир 1%", "Кефир 2,5%"),
    "Сметана": ("Сметана 15%", "Сметана 20%"),
    "Творог": ("Творог 5%",),
    "Рис": ("Рис басмати",),
    "Яйца": ("Яйца С1",),
}

# Whole product phrases, not interchangeable ingredients. Never expand an isolated
# ambiguous token like "мол", "масло" or "филе" to all products in its family.
_GROUPS = {
    "Молоко": ("молоко коровье", "молоко питьевое", "молоко пастеризованное",
               "молоко паст", "мол паст", "мол простокв паст", "молоко цельное"),
    "Молоко ультрапастеризованное": ("мол ультрапаст", "молоко ультрапаст", "молоко ультрапастер"),
    "Молоко безлактозное": ("молоко без лактозы", "молоко безлакт"),
    "Молоко козье": ("молоко козы",),
    "Молоко овсяное": ("напиток овсяный", "напиток из овса"),
    "Молоко миндальное": ("напиток миндальный", "напиток из миндаля"),
    "Сгущенное молоко": ("сгущенка", "сгущенка с сахаром", "молоко сгущенное с сахаром"),
    "Кефир": ("кеф", "кефира", "кефир обезжиренный"),
    "Сметана": ("смет", "сметаны"),
    "Творог": ("твор", "творога", "творог зерненый", "творог рассыпчатый", "творог обезжиренный"),
    "Рис": ("крупа рисовая", "риса", "рисовая крупа шлифованная", "рис длиннозерный"),
    "Рис арборио": ("арборио", "рис арборио для ризотто"),
    "Рис жасмин": ("рис жасм", "крупа рис жасмин"),
    "Рис круглозерный": ("рис круглозерн", "рис круглый"),
    "Рис пропаренный": ("рис пропар",),
    "Рис бурый": ("рис коричневый",),
    "Яйца": ("яйцо", "яиц", "яйца кур", "яйца куриные", "яйцо куриное", "яйцо столовое"),
    "Перепелиные яйца": ("яйцо перепелиное", "яйца перепел"),
    "Томаты": ("томат", "помидор", "помидоры", "помидоров", "томаты свежие", "помидоры свежие"),
    "Картофель": ("картошка", "картофеля", "картоф", "картофель молодой"),
    "Огурцы": ("огур", "огурец", "огурцов", "огурцы свежие", "огурец свежий"),
    "Бананы": ("банан", "бананов"),
    "Кабачки": ("кабачок", "кабачков"),
    "Гречка": ("греч", "греча", "гречки", "гречневая крупа", "гречневая ядрица",
               "крупа гречневая ядрица", "гречка ядрица"),
    "Перловка": ("перловая крупа",),
    "Манная крупа": ("манка",),
    "Макароны спагетти": ("спагетти",),
    "Макароны перья": ("пенне", "макароны пенне"),
    "Макароны спирали": ("фузилли", "макароны фузилли"),
    "Макароны бантики": ("фарфалле", "макароны фарфалле"),
    "Мука пшеничная": ("мука пшен", "мука пшеничная высший сорт"),
    "Мука ржаная": ("мука рж",),
    "Куриная грудка": ("грудка кур", "грудка курицы", "грудка цыпленка"),
    "Куриное филе": ("филе кур", "филе курицы", "филе цыпленка"),
    "Куриный фарш": ("фарш кур", "фарш из курицы"),
    "Куриные бедра": ("бедро куриное", "бедра курицы"),
    "Куриные крылья": ("крыло куриное", "крылья курицы"),
    "Печень куриная": ("печень курицы",),
    "Печень говяжья": ("печень говяж",),
    "Филе индейки": ("филе инд", "индюшачье филе", "филе индюшки"),
    "Грудка индейки": ("грудка инд", "грудка индюшки"),
    "Фарш индейки": ("фарш из индейки", "индюшачий фарш"),
    "Говяжий фарш": ("фарш из говядины", "фарш говяж"),
    "Свиной фарш": ("фарш из свинины", "фарш свин"),
    "Говяжье филе": ("филе говядины",),
    "Свиное филе": ("филе свинины",),
    "Фарш смешанный": ("фарш свино-говяжий", "фарш говяжье-свиной"),
    "Филе трески": ("филе треск",),
    "Сельдь соленая": ("сельдь сол", "селедка соленая"),
    "Семга слабосоленая": ("семга слабосол",),
    "Сливочное масло": ("масло из сливок",),
    "Сыр моцарелла": ("моцарелла",),
    "Сыр пармезан": ("пармезан",),
    "Сыр сулугуни": ("сулугуни",),
    "Сыр гауда": ("гауда",),
    "Сыр чеддер": ("чеддер",),
    "Сыр камамбер": ("камамбер",),
    "Сыр адыгейский": ("сыр адыг",),
    "Йогурт греческий": ("йогурт греч",),
    "Овсяные хлопья": ("хлопья из овса",),
    "Лук": ("лук репчатый",),
    "Хлеб бородинский": ("хлеб бород",),
    "Соевый соус": ("соус из сои",),
    "Сахар": ("сахар песок", "сахар-песок"),
}

# Multiple choices are intentional only for reviewed, meaning-compatible names.
_CHOICES = {
    "басмати": ("Рис басмати", "Рис"),
    "рис басм": ("Рис басмати", "Рис"),
    "крупа рис басмати": ("Рис басмати", "Рис"),
    "рис басмати": ("Рис басмати", "Рис"),
    "хлопья геркулес": ("Геркулес", "Овсяные хлопья"),
    "филе куриной грудки": ("Куриная грудка", "Куриное филе"),
    "филе грудки индейки": ("Грудка индейки", "Филе индейки"),
    "филе рыбы трески": ("Филе трески", "Треска филе"),
    "филе рыбы минтая": ("Филе минтая", "Минтай филе"),
}

# One unambiguous trailing retail quantity only. No removal of arbitrary digits,
# prices, brand names, extra products or "taste of" modifiers.
_PACKAGE = re.compile(r" (?:[1-9][0-9]{0,3}(?:[.,][0-9]{1,3})?|0[.,][0-9]{1,3}) ?(?:г|гр|кг|л|мл|шт)$")
_FAT = re.compile(r"([а-я -]+) ([0-9]{1,2}(?:,[0-9]{1,2})?%)")


def _fold(text):
    folded = " ".join(normalize("NFC", text).casefold().replace("ё", "е").split())
    folded = re.sub(r"(?<=[а-я])\.(?= |$)", "", folded)
    folded = re.sub(r"(?<=[0-9]) %", "%", folded)
    folded = re.sub(r"(?<=[0-9])\.(?=[0-9]{1,2}%)", ",", folded)
    return re.sub(r"(?<!\S)c(?=[0123ов](?: |$))", "с", folded)


def _signature(value):
    # Keep every token including repetitions. Free word order only for short
    # phrases without connectors: "без", "из" and "с" change the meaning.
    words = value.split()
    if len(words) <= 3 and not {"из", "для", "без", "с", "и"}.intersection(words):
        words.sort()
    return tuple(words)


@lru_cache(maxsize=1)
def _index():
    names = {_fold(name): name for name in (*base_names(), *_BASES)}
    groups = defaultdict(set)
    for key, target in names.items():
        groups[_signature(key)].add(target)
    for source in (_GROUPS, _VARIANTS):
        for target, phrases in source.items():
            if _fold(target) not in names:
                continue
            for phrase in phrases:
                key = _fold(phrase)
                if key not in names:
                    groups[_signature(key)].add(target)
    for kind in ("с0", "со", "с1", "с2", "с3", "св"):
        for eggs in ("яйцо", "яйца", "яйцо куриное", "яйца куриные", "яйцо кур", "яйца кур"):
            groups[_signature(eggs + " " + kind)].add("Яйца")
    # An accidental collision is not a reason to present unrelated options.
    index = {key: tuple(values) for key, values in groups.items() if len(values) == 1}
    for phrase, options in _CHOICES.items():
        index[_signature(phrase)] = tuple(n for n in options if _fold(n) in names)
    return names, index


def candidates(name: str) -> list[str]:
    """Return up to three opt-in name alternatives. Never select or persist a target."""
    if not isinstance(name, str) or not 1 <= len(name) <= 128 or name.splitlines() != [name]:
        return []
    text = _fold(name)
    if not text or len(text) > 96:
        return []
    names, index = _index()
    phrase = _PACKAGE.sub("", text)
    options = index.get(_signature(phrase), ())
    if not options and (fat := _FAT.fullmatch(phrase)):
        # P0 validates the percent against the *resolved product's* own range.
        # Reject "обезжиренный 9%" and other conflicting labels even if the
        # unqualified phrase is a known equivalent of a dairy product.
        words, percent = fat.groups()
        if "обезжиренный" in words:
            return []
        options = tuple(n for n in index.get(_signature(words), ())
                        if suggest_name(f"{n} {percent}") == n)
    if not options and (direct := suggest_name(phrase)):
        options = (direct,)
    return [n for n in options if names.get(text) != n][:3]


# 9.11: brand tokens are context, never evidence for the product itself.
# Only remove one complete known phrase, and only within its product family.
_BRANDS = {
    "dairy": ("простоквашино", "домик в деревне", "вкуснотеево", "село зеленое",
              "эконива", "савушкин", "сарафаново", "коровка из кореновки"),
    "grain": ("мистраль", "увелка", "агро-альянс", "агроальянс", "националь", "макфа"),
    "pasta": ("макфа", "барилла", "barilla"),
    "chicken": ("петелинка", "троекурово", "приосколье"),
    "turkey": ("индилайт", "пава-пава"),
    "eggs": ("окское", "село зеленое"),
}

# Each entry describes an entire product, not a list of independent keywords.
# Never drop species, varieties, "без", "с", etc. in order to find a match.
_CONTEXT_PRODUCTS = {
    "dairy": {
        "Молоко": ("мол паст", "молоко паст", "молоко питьевое", "молоко пастеризованное",
                   "молоко питьевое пастеризованное", "молоко коровье пастеризованное",
                   "молоко цельное пастеризованное", "молоко питьевое паст"),
        "Молоко ультрапастеризованное": ("молоко ультрапаст", "мол ультрапаст",
                                        "молоко питьевое ультрапастеризованное",
                                        "молоко питьевое ультрапаст"),
        "Молоко безлактозное": ("молоко без лактозы", "молоко питьевое безлактозное"),
        "Молоко козье": ("молоко козье пастеризованное",),
        "Кефир": ("кефир классический",),
        "Сметана": ("сметана классическая",),
        "Творог": ("творог классический", "творог рассыпчатый", "творог зерненый"),
        "Сливочное масло": ("масло сливочное традиционное", "масло сливочное крестьянское"),
        "Йогурт греческий": ("йогурт греческий натуральный",),
    },
    "grain": {
        "Рис": ("рис длиннозерный", "рис шлифованный", "крупа рисовая"),
        "Рис басмати": ("рис басмати длиннозерный", "рис басмати длиннозерный шлифованный",
                        "рис басмати шлифованный", "рис басмати белый длиннозерный"),
        "Рис жасмин": ("рис жасмин длиннозерный", "рис жасмин шлифованный"),
        "Рис круглозерный": ("рис круглозерный шлифованный", "рис круглозерный белый"),
        "Рис белый длиннозерный": ("рис белый длиннозерный шлифованный",),
        "Рис пропаренный": ("рис длиннозерный пропаренный",),
        "Рис бурый": ("рис бурый нешлифованный", "рис длиннозерный бурый"),
        "Гречка": ("крупа гречневая", "гречка ядрица", "гречневая крупа ядрица",
                   "гречневая крупа ядрица первый сорт", "гречневая крупа ядрица высший сорт"),
        "Овсяные хлопья": ("хлопья овсяные геркулес",),
        "Мука пшеничная": ("мука пшеничная высший сорт", "мука пшеничная в/с",
                           "мука пшеничная хлебопекарная высший сорт"),
    },
    "pasta": {
        "Макароны спагетти": ("спагетти", "спагетти из твердых сортов пшеницы"),
        "Макароны перья": ("пенне", "макароны пенне"),
        "Макароны спирали": ("фузилли", "макароны фузилли"),
        "Макароны бантики": ("фарфалле",),
    },
    "chicken": {
        "Куриное филе": ("филе цыпленка", "филе цыпленка-бройлера"),
        "Куриная грудка": ("грудка цыпленка", "филе грудки цыпленка",
                          "филе грудки цыпленка-бройлера", "филе куриной грудки"),
        "Куриные бедра": ("бедро куриное", "бедро цыпленка-бройлера"),
        "Куриный фарш": ("фарш из курицы",),
    },
    "turkey": {
        "Филе индейки": ("филе индюшки",),
        "Грудка индейки": ("филе грудки индейки",),
        "Фарш индейки": ("фарш из индейки",),
    },
    "eggs": {
        "Яйца": ("яйца куриные", "яйцо куриное", "яйца куриные столовые",
                 "яйцо куриное столовое", "яйца столовые", "яйцо столовое"),
    },
}

_CONTEXT_PACK = re.compile(
    r"(?<!\S)([1-9][0-9]{0,3}(?:[.,][0-9]{1,3})?|0[.,][0-9]{1,3}) ?(кг|г|гр|мл|л|шт)(?!\S)"
)
_CONTEXT_PERCENT = re.compile(r"(?<!\S)[0-9]{1,2}(?:,[0-9]{1,2})?%(?!\S)")
_CHILLED = {"охл", "охлажденное", "охлажденная", "охлажденный", "охлажденные"}
_EGG_CLASS = {"с0", "со", "с1", "с2", "с3", "св"}


def _context_signature(words):
    # Varieties and grades can move around a catalogue phrase. Preserve all
    # multiplicities, and keep the exact phrase order around connectors.
    if {"из", "для", "без", "с", "и", "в", "на"}.intersection(words):
        return tuple(words)
    return tuple(sorted(words))


@lru_cache(maxsize=1)
def _context_index():
    reviewed = _index()[0]
    entries = defaultdict(set)
    for family, products in _CONTEXT_PRODUCTS.items():
        for target, forms in products.items():
            if _fold(target) in reviewed:
                for form in (target, *forms):
                    entries[_context_signature(_fold(form).split())].add((family, target))
    return {k: next(iter(v)) for k, v in entries.items() if len(v) == 1}


def context_candidates(name: str) -> list[str]:
    """Additional opt-in suggestions only. Unknown or conflicting context means abstain."""
    if not isinstance(name, str) or not 1 <= len(name) <= 160 or name.splitlines() != [name]:
        return []
    if candidates(name) or suggest_name(name):
        return []
    text = _fold(re.sub(r'[«»“”"]|,(?![0-9])', " ", name))
    if not text or text in _index()[0]:
        return []
    pack = _CONTEXT_PACK.search(text)
    if pack:
        qty, unit = pack.groups()
        if float(qty.replace(",", ".")) <= 0 or (unit == "шт" and not qty.isdigit()):
            return []
        text = _CONTEXT_PACK.sub(" ", text, count=1)
    percent = _CONTEXT_PERCENT.search(text)
    if percent:
        text = _CONTEXT_PERCENT.sub(" ", text, count=1)
    # Any second quantity/percentage, unknown brand or qualifier stays in
    # the signature and prevents a match. Quotes never hide unknown words.
    padded = " " + " ".join(text.split()) + " "
    brands = {b for group in _BRANDS.values() for b in group if f" {b} " in padded}
    if len(brands) > 1:
        return []
    brand = next(iter(brands), None)
    if brand:
        padded = padded.replace(f" {brand} ", " ", 1)
    words = padded.split()
    qualifiers = [w for w in words if w in _CHILLED or w in _EGG_CLASS]
    if len(qualifiers) > 1:
        return []
    if qualifiers:
        words.remove(qualifiers[0])
    match = _context_index().get(_context_signature(words))
    if not match:
        return []
    family, target = match
    if brand and brand not in _BRANDS[family]:
        return []
    if qualifiers:
        allowed = {"eggs"} if qualifiers[0] in _EGG_CLASS else {"chicken", "turkey"}
        if family not in allowed:
            return []
    if pack:
        if (unit == "шт") != (family == "eggs"):
            return []
        if unit in {"л", "мл"} and not (target.startswith("Молоко") or target == "Кефир"):
            return []
    if percent and suggest_name(f"{target} {percent[0]}") != target:
        return []
    return [target]
