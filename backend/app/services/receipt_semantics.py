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
