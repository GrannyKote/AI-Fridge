# ПродуктыДома · каталог блюд 0040

В каталоге 500 шаблонов: 80 исходных и 420 новых. Это 104 завтрака, 146 обедов, 132 ужина и 118 перекусов. Составы на две порции включают 2712 строк и 128 уникальных продуктов. Для блюд приведены 1730 шагов приготовления, ориентировочное время в минутах, сложность, оценка КБЖУ на порцию и подсказки о возможных аллергенах.

## Как пользоваться

В поиске по каталогу введите «рис», выберите «Обед», откройте «Куриный плов» и поставьте 4 порции. Понадобится 360 г риса, а исходный состав остаётся на 2 порции (180 г). Сохраните блюдо, чтобы получить пересчитанную потребность.

Выбор блюда не списывает запас и не покупает продукты. Каталог отделён от семейных рецептов. Смена порций не умножает количество повторно. Не округляйте доли штуки в каждом блюде до суммирования потребности. Названия вариантов вроде «Рис басмати» и «Рис» не считаются автоматически взаимозаменяемыми.

В приложении откройте «Сегодня» → «Выбрать блюдо» либо «Меню» → «Выбрать из каталога». Совмещайте поиск, приём пищи, время, сложность, фотографии и избранное. Раздел «Пищевые ограничения» скрывает рецепты по меткам и словам в ингредиентах. Пустая отметка не доказывает отсутствие аллергена. Звёздочка сохраняет выбор в этом браузере, отдельно по профилю, семье и режиму.

В карточке показаны примерные цены на основе последних подходящих партий семьи. Если хотя бы одной цены нет, итог не выводится. После выбора можно подтвердить вариант из кладовой, изменить состав, вписать собственные шаги, выбрать фотографию и включить «Сохранить как новый рецепт». В «Мои рецепты» доступна редактируемая копия. После замены ингредиента исходные оценки каталога не являются расчётом новой рецептуры.

Для каталога подключены шесть иллюстраций. Файлы уменьшены или перекодированы в WebP, производные версии распространяются на тех же условиях. Иллюстрация показывает тип блюда, а не точное совпадение с ингредиентами.

| Карточка | Оригинал и автор | Условия |
|---|---|---|
| Сырники | [Juerg Vollmer, кадрирование Off-shell](https://commons.wikimedia.org/wiki/File:Syrniki.jpg) | [CC BY-SA 2.0](https://creativecommons.org/licenses/by-sa/2.0/) |
| Борщ | [Nillerdk](https://commons.wikimedia.org/wiki/File:Ukrainian_borscht.jpg) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| Плов | [Ekrem Canli](https://commons.wikimedia.org/wiki/File:Plov_Tashkent.jpg) | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |
| Драники | [Kagor](https://commons.wikimedia.org/wiki/File:Ukrainian_potato_pancakes.jpg) | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |
| Греческий салат | [pastitio](https://commons.wikimedia.org/wiki/File:Greek_salad.jpg) | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) |
| Капрезе | [Pantone801](https://commons.wikimedia.org/wiki/File:Insalata_caprese.jpg) | [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/) |

## Данные и границы

Составы и инструкции подготовлены для проекта. Количества ориентировочные, крупы и макароны указаны в сухом виде. Вода и приправы по вкусу могут быть опущены. КБЖУ рассчитаны по ингредиентам до приготовления, а не по выходу готового блюда. Список аллергенов неполный. Сверяйте состав с семейным рецептом и этикеткой каждого продукта.

Из YAZIO взяты только идеи [поиска и фильтров](https://help.yazio.com/hc/en-us/articles/12294574525201-How-can-I-apply-a-filter-or-search-through-the-Recipes-tab) и [отдельных порций рецепта](https://help.yazio.com/hc/en-us/articles/360016755618-What-s-the-difference-between-a-meal-and-a-recipe-in-Yazio). Данные и изображения YAZIO не выгружались. Для оценок использован [USDA FoodData Central, SR Legacy](https://fdc.nal.usda.gov/download-datasets/) на условиях [CC0 1.0](https://fdc.nal.usda.gov/api-guide/). Сопоставления, единицы измерения и ограничения описаны в [методике расчёта](15_NUTRITION.md).

## Работа без сервера

Файл SQLite (`PRAGMA user_version = 40`) открывается отдельно от PostgreSQL. В него не входят фотографии, аккаунты, запасы, семейные рецепты или планы. Таблица `dish_template` хранит карточки, `dish_step` хранит инструкции, а `dish_ingredient` хранит количества на `base_portions`. Представление `per_portion` пересчитывает ингредиенты на одну порцию. Пример для четырёх порций:

```sql
SELECT ingredient, amount * 4 AS required, unit
FROM per_portion WHERE dish = 'Куриный плов' ORDER BY position;

SELECT d.name, d.minutes, d.difficulty, s.position, s.instruction
FROM dish_template d JOIN dish_step s ON s.dish_id = d.id
WHERE d.name = 'Куриный плов' ORDER BY s.position;

SELECT d.name, n.kcal, n.protein, n.fat, n.carbs, n.allergens,
       n.assumptions, n.missing, n.attribution, n.warning
FROM dish_template d JOIN dish_nutrition n ON n.dish_id = d.id
WHERE d.name = 'Куриный плов';
```

В `dish_nutrition` КБЖУ указаны на одну порцию, а в `ingredient_nutrition` на 100 г съедобной части. В справочнике доступны идентификатор USDA `fdc_id`, название источника `description` и массы для пересчёта штук и чашек. Ссылки и правила находятся в `catalog_notes`. Поля `allergens`, `assumptions` и `missing` содержат JSON-массивы. При неполных данных КБЖУ блюда равны `NULL`, а не нулю.

Создание нового файла из корня репозитория: `python3.12 backend/export_dishes.py dishes.sqlite`. Экспорт читает только версионированные данные проекта, не требует учётных данных и не перезаписывает существующий файл. Изменения SQLite не синхронизируются автоматически.

## Установка и проверка

В приложении каталог хранится в PostgreSQL. Миграция 0038 читает `backend/alembic/data/dishes_0038.json`. Миграция 0040 добавляет блюда 81–500 из `dishes_0039.json` и инструкции для 1–500 из `preparation_0039.json`. При откате 0040 удалятся только дополнительные шаблоны и поля приготовления, а не семейные снимки. Не редактируйте файлы уже применённых миграций.

API: `GET /api/groups/{group_id}/meals/catalog` с проверкой участия в группе. Автономные проверки из `backend`:

```sh
python3.12 -m unittest discover -s tests -p 'test_dish_export.py'
python3.12 -m unittest discover -s tests -p 'test_export_0040.py'
python3.12 -m unittest discover -s tests -p 'test_nutrition.py'
```
