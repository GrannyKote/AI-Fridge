# Структура данных и порядок миграций

[К оглавлению](00_MASTER_PLAN.md) · 28.12.2026

## Существующая ORM-схема

Снимок backend/app/models.py, не выгрузка рабочей БД. Имена полей здесь являются атрибутами ORM. Для точных физических имён и ограничений сверять модели и миграции. У таблицы единиц есть начальный пробел, поле места хранения партии привязано к Id_storage_place.

| Модель | Таблица | Атрибуты |
|---|---|---|
| User | 'user' | id, login, password, is_admin |
| CreatedUser | 'created_user' | id, login, date_time, user_agent, ip |
| LoginAttempt | 'login_attempt' | id, login, date_time, is_success, user_agent, ip |
| UserGroup | 'user_group' | id, name, data_mode |
| UserGroupUser | 'user_group_user' | id, id_user, id_user_group |
| ProductCategory | 'product_category' | id, name |
| BaseProduct | 'base_product' | id, name, id_product_category |
| HouseholdAlias | 'household_alias' | id, id_user_group, name_key, base_product_id, variant_id, confirmed_by, confirmed_at |
| ProductAlias | 'product_alias' | id, name_key, base_product_id, variant_id |
| ProductVariant | 'product_variant' | id, base_product_id, name, fat_percent |
| Product | 'product' | id, name, base_product_id, variant_id, id_product_category, id_user_created, datetime_created, first_reminder_days, second_reminder_days, expires_in, id_storage_place, id_unit_of_measurement, quantity |
| UnitOfMeasurement | ' unit_of_measurement' | id, name |
| StoragePlace | 'storage_place' | id, name |
| UserGroupProduct | 'user_group_product' | id, id_user_group, id_product, product_name, id_unit_of_measurement, quantity, price, best_before, id_product_category, id_storage_place, is_deleted, is_consumed, is_wasted, is_over, first_reminder_shown, first_reminder_seen, second_reminder_shown, second_reminder_seen |
| UserGroupPurchase | 'user_group_purchase' | id, id_user_group, status, plan_date, actual_date, create_date_time |
| UserGroupPurchaseProduct | 'user_group_purchase_product' | id, id_user_group, id_product, product_name, id_unit_of_measurement, quantity, id_product_category, id_user_group_purchase, create_date_time, is_deleted, is_purchased |
| UserGroupProductConsumption | 'user_group_product_consumption' | id, id_user_group_product, quantity, date_time |
| UserGroupProductWaste | 'user_group_product_waste' | id, id_user_group_product, quantity, date_time |
| Feedback | 'feedback' | id, id_user, datetime_created, feedback_text, is_seen, datetime_seen |
| FeedbackItem | 'feedback_item' | id, id_feedback, item |
| News | 'news' | id, id_user_created, datetime_created, header, body, is_deleted |
| NewsUpdate | 'news_update' | id, id_user_updated, datetime_updated |
| UserNewsSeen | 'user_news_seen' | id, id_news, id_user_seen, datetime_seen |
| PersonalNews | 'personal_news' | id, id_user, id_feedback, id_user_created, datetime_created, header, body, datetime_seen |

## Ограничения PostgreSQL

Ревизия 0019 задаёт вид группы, представление real_households, уникальность ID домохозяйства, один открытый список на группу и связи владельца. Это объекты Alembic, не все из них создаются через Base.metadata.create_all. Для интеграционных испытаний использовать миграции. См. [инструкцию](12_DATABASE_ROLLOUT.md).

## PD-10.1: закупки (0025)

В user_group_purchase поле status обязательно. У группы не больше одной активной закупки: planned (в том числе без даты) или partial (есть подтверждённые строки). Только completed имеет actual_date. Для cancelled факт завершения не создаётся, исходные строки и партии сохраняются. После закрытия следующая закупка получает новый ID.

## Фасовки (0024)

`brand` хранит марку с ключом без различий регистра и лишних пробелов. `product_package` описывает товар (`id_product`), тип (`kind`), размер одной упаковки (`size`) и меру (`unit`: г, мл или шт). В `user_group_product` добавлены необязательные `brand_id`, `package_id`, `package_count`. Число упаковок относится к приходу. Расход меняет остаток, но не исходную фасовку.

## Семейные соответствия (0023)

Одна активная связь на пару (домохозяйство, нормализованное название). Сохраняются ID базы и необязательной разновидности, участник и время последнего подтверждения. Полный текст чека отдельным полем не сохраняется. Из названия удаляется распознанная фасовка, жирность остаётся. Вводить одну товарную строку без цены и личных данных. Для правил нет автоматического переноса между семьями или записи в product_alias.

Удаление правила возвращает обычный поиск. Замена создаёт новый ID в одной транзакции. Старая версия не хранится как история для обучения. Удаление домохозяйства удаляет его правила по внешнему ключу.

## Синонимы (0022)

Словарь product_alias общий для одной схемы. Нормализованное имя ссылается на базу и при необходимости на её разновидность. Разные цели одного сокращения допустимы, повтор той же связи запрещён. Не записывать строки пользовательских чеков в общий словарь автоматически. Поиск проверяет точные синонимы наряду с префиксом имени товара. Разбор текста чека описан в [PD-01.3](07_OCR_AND_VOICE.md).

## Иерархия каталога (0021)

Категория → базовый продукт → необязательная разновидность → товар → партия. Пример: Молочные → Молоко → Молоко 3,2% → товар конкретного производителя → партия. Оба ID в product могут быть пустыми. Если известна только база, variant_id остаётся NULL. Внешние ключи проверяют категорию и принадлежность разновидности к базе, CHECK запрещает разновидность без базы. Жирность хранится в процентных пунктах: 3,2% = 3.20, а не 0.032.

Привязка нового товара требует единственного совпадения полного названия в категории. Для процентов допустимы запятая, точка и пробел перед знаком %. Старые товары не размечаются автоматически. Изменение привязки администратором применяется ко всем партиям этого товара, включая историю. Для воспроизводимости ML сохранять снимок соответствий на дату эксперимента.

## PD-01 и PD-02: каталог и меры

Ключ поиска продукта: категория и название без отличий в регистре и повторных пробелах. Бренд, проценты, фасовка и буква ё сохраняются. При нескольких совпадениях требуется явный ID. Исторические дубли не объединяются. Одновременное создание через сервис сериализуется в PostgreSQL по категории, прямые SQL-вставки этим не защищены.

Ревизия 0020 добавляет недостающие кг и л. Массу приводим к граммам, объём к миллилитрам, штуки учитываем отдельно. В исходных партиях единицы сохраняются. Для партии с расходом или списанием смена единицы запрещена. Неизвестные меры не пересчитываются. Коэффициент упаковки не выводится из названия. Связь товара с ингредиентом рецепта и неоднозначные синонимы требуют отдельного подтверждения.

## Инварианты и недостающее

Фактический остаток = количество партии минус подтверждённый расход и потери (services/pantry.py). Строка покупки не равна партии. Нельзя суммировать все исторические quantity плана для оценки факта: при недоборе строка исходного плана помечается купленной, а разница переносится под новым ID. Факт хранится в количестве партии. Прямой связи строка → партия пока нет.

## Очерёдность изменения схемы (предложение)

1. Отделить тестовые группы и хранить источник изменения, момент проверки и состояние CONFIRMED / UNKNOWN / STALE. Подтверждённый ноль хранить как CONFIRMED с количеством 0. Не присваивать старым записям несуществующую проверку.
2. Добавить версию рецепта и состав с базовыми порциями. Экземпляр блюда ссылается на версию, количество порций и момент приготовления; изменения не затирают исходную версию.
3. Связать цикл с группой и версией плана. Хранить происхождение строк списка и связь операции с фактически созданной партией. Один источник факта для ручного ввода и OCR.
4. Зафиксировать уникальность операции внутри группы и единственность completion внутри цикла. Обратное событие ссылается на исходное. На данных до миграции не реконструировать научные циклы.
5. Прогнать upgrade и откат на копии. Сравнить по группе, товару, единице и партии: число строк, сумму остатков, расходы, потери, открытые списки. При несовпадении остановить переключение. В R0 добавлены ревизии 0019 и 0020.
