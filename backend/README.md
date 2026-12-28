# AI-Fridge — бэкенд (FastAPI)

API авторизации для дипломного проекта. Работает с локальным PostgreSQL,
схема `diplom_all` базы `diplom`. Структура схемы описана миграциями Alembic —
см. раздел «Миграции».

## Запуск

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Документация Swagger — http://127.0.0.1:8000/docs.

## Настройки

Параметры читаются из `.env` (шаблон — `.env.example`):

| Переменная | Значение по умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://postgres:postgres@127.0.0.1:5432/diplom` | Строка подключения |
| `DB_SCHEMA` | `diplom_all` | Схема с таблицами проекта |
| `JWT_SECRET` | `dev-secret-change-me` | Ключ подписи токенов входа |

## Миграции

Все изменения структуры базы фиксируются миграциями Alembic в
`alembic/versions`. Строка подключения берётся из того же `DATABASE_URL`, что и
у приложения, поэтому отдельно её в `alembic.ini` прописывать не нужно. Таблица
с текущей ревизией — `diplom_all.alembic_version`.

```bash
alembic upgrade head            # накатить всё до последней ревизии
alembic current                 # какая ревизия стоит на базе
alembic history                 # список ревизий
alembic downgrade -1            # откатить одну ревизию
alembic upgrade head --sql      # показать SQL, ничего не применяя
```

Новая миграция после правки `app/models.py`:

```bash
alembic revision --autogenerate -m "добавление индекса по login" --rev-id 0002
```

`--rev-id` задаёт номер ревизии вручную, чтобы файлы шли по порядку
(`0001_...`, `0002_...`); без него Alembic сгенерирует случайный хеш.
Автогенерацию нужно проверять глазами: часть колонок в базе названа
не так, как в моделях (` unit_of_measurement`, `Id_storage_place`), и
внешних ключей в схеме нет — лишние правки из файла стоит удалить.

Первая ревизия `0001_baseline_schema` описывает схему в том виде, в котором она
существовала до появления Alembic (раньше это был `docker/postgres/init.sql`),
вместе со справочниками `storage_place`, `product_category` и
` unit_of_measurement`. Если таблицы в базе уже есть, ревизия ничего не создаёт
и только отмечается в `alembic_version` — поэтому `alembic upgrade head`
безопасно запускать и на пустой, и на рабочей базе.

Ревизия `0002` добавляет в `product` автора записи (`id_user_created`), время
создания (`datetime_created`), дни двух напоминаний о сроке
(`first_reminder_days`, `second_reminder_days`) и срок хранения в днях
(`expires_in`). Эти колонки тоже могли появиться в базе руками, поэтому ревизия
добавляет только отсутствующие.

Ревизия `0003` добавляет в `user_group_product` время первого попадания
продукта в список колокольчика (`first_reminder_shown`) и время просмотра
этого списка (`first_reminder_seen`). Ревизия `0004` — то же для второго
напоминания (`second_reminder_shown`, `second_reminder_seen`). После
просмотра первого продукт пропадает из колокольчика и возвращается только
когда наступает `second_reminder_days`; после просмотра второго исчезает
окончательно.

Ревизия `0006` добавляет таблицы новостей: `news` (заголовок, текст, автор и
время публикации) и `user_news_seen` (когда конкретный пользователь прочитал
новость). Если таблицы уже заведены в базе руками, ревизия их не трогает.

В Docker миграции накатываются сами: контейнер `backend` запускает
`alembic upgrade head` перед `uvicorn` (см. `docker-entrypoint.sh`).

### Docker: backend unhealthy

Сначала смотрите логи:

```bash
docker compose logs backend --tail 200
docker compose ps
```

Частые причины:

| Симптом в логах | Что сделать |
| --- | --- |
| `alembic upgrade head failed` / `password authentication failed` | Пароль в `.env` (`POSTGRES_PASSWORD`) должен совпадать с тем, с которым **первый раз** создан том `postgres_data`. Смена пароля только в `.env` не меняет уже инициализированную БД. Либо верните старый пароль, либо пересоздайте том: `docker compose down -v` (удалит данные). |
| `Requested revision 0014 overlaps with other requested revisions 0008` | В `diplom_all.alembic_version` **несколько строк** (часто после restore или ручного `stamp`). Перед миграциями entrypoint вызывает `dedupe_alembic_version.py`; вручную: `SELECT * FROM diplom_all.alembic_version;` — должна остаться одна, самая новая ревизия (например `0014`), затем `docker compose up -d backend`. |
| `database files are incompatible with server` (postgres) | Том создан PostgreSQL 16, а в `docker-compose.yml` указан 17. Обновите данные (`pg_upgrade`) или временно верните образ `postgres:16-alpine`, либо удалите том и поднимите пустую БД. |
| Долго «Running upgrade … 0014» и healthcheck | На большой базе repair может идти минуту; в compose для backend увеличен `start_period`. Дождитесь или снова проверьте логи. |
| Traceback при `uvicorn` / импорте | Ошибка в коде или зависимостях; исправьте по traceback и пересоберите: `docker compose build backend --no-cache`. |

Проверка миграций вручную:

```bash
docker compose run --rm backend alembic upgrade head
docker compose up -d backend
```

### Restore бэкапа и расхождение схемы

Если в базу залили дамп **после** того, как `alembic_version` уже на head, реальная
схема может отставать от кода (нет `user.is_admin`, таблиц новостей/отзывов,
колонок напоминаний в `user_group_product` и т.д.), а повторный
`alembic upgrade head` ничего не сделает.

1. Обновить код и накатить новые ревизии: `alembic upgrade head` (repair **0014**
   вызывает общий модуль `app/schema_repair.py`).
2. **После каждого restore** — без смены версии Alembic:

```bash
docker compose exec backend python repair_schema.py
```

Скрипт идемпотентен: добавляет только отсутствующие колонки и таблицы, чинит
sequence для `id`. Новые поля из будущих миграций нужно дописывать в
`app/schema_repair.py` (или добавить новую repair-ревизию).

## Эндпоинты

| Метод | Путь | Описание |
| --- | --- | --- |
| `POST` | `/api/auth/register` | Регистрация: создаёт пользователя и его группу |
| `POST` | `/api/auth/login` | Вход по логину и паролю |
| `GET` | `/api/categories` | Категории продуктов из `product_category` |
| `GET` | `/api/units` | Единицы измерения из `unit_of_measurement` |
| `GET` | `/api/products/search?query=` | Первые 5 продуктов из `product` по началу названия |
| `GET` | `/api/groups/{group_id}/products` | Кладовая группы из `user_group_product` |
| `GET` | `/api/groups/{group_id}/reminders` | Текущие напоминания колокольчика; ставит `first_reminder_shown` или `second_reminder_shown` |
| `POST` | `/api/groups/{group_id}/reminders/seen` | После просмотра ставит `first_reminder_seen` или `second_reminder_seen` |
| `POST` | `/api/groups/{group_id}/products` | Добавить продукт в кладовую (нужен токен) |
| `POST` | `/api/groups/{group_id}/products/{item_id}/consumption` | Записать потребление продукта |
| `POST` | `/api/groups/{group_id}/products/{item_id}/waste` | Списать испорченный продукт или пометить запись ошибочной |
| `GET` | `/api/health` | Проверка связи с базой |

Тело запроса для обоих методов авторизации:

```json
{ "login": "ivan.petrov", "password": "secret123" }
```

Ответ:

```json
{
  "id": 1,
  "login": "ivan.petrov",
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "groups": [{ "id": 1, "name": "Новая группа пользователей" }]
}
```

Коды ошибок: `409` — логин занят, `401` — неверный логин или пароль,
`422` — логин или пароль не прошли валидацию, `503` — нет связи с базой.

## Токен доступа

Регистрация и вход возвращают JWT (`app/services/tokens.py`), подписанный
`JWT_SECRET` на `HS256`; в полезной нагрузке лежат `sub` — id пользователя,
`login` и срок жизни `exp` (по умолчанию неделя). Клиент хранит токен вместе с
сессией и отдаёт его обратно в заголовке:

```
Authorization: Bearer <токен>
```

Эндпоинты, которые заводят записи в `product`, требуют этот заголовок:
зависимость `current_user_id` (`app/dependencies.py`) достаёт из токена id
пользователя и отвечает `401`, если токен не передан, просрочен или подделан.

Тело запроса на добавление продукта (`product_id` передаётся, только если
пользователь выбрал продукт из подсказок):

```json
{
  "name": "Кефир 2.5%",
  "category": "Молочные",
  "unit_id": 5,
  "quantity": 0.5,
  "price": 89.9,
  "best_before": "2026-09-01",
  "product_id": 1
}
```

## Логика регистрации

Одной транзакцией (`app/services/users.py`):

1. в `diplom_all.user` добавляется пользователь;
2. в `diplom_all.user_group` создаётся группа «Новая группа пользователей»;
3. в `diplom_all.user_group_user` записывается связь пользователя с этой группой.

Если любой шаг падает, транзакция откатывается целиком.

Кладовая отдаётся уже с названием категории, единицей измерения и остатком
(`remaining` — за вычетом потребления и списаний):

```json
{
  "id": 3,
  "name": "Куриное филе",
  "quantity": 300.0,
  "remaining": 200.0,
  "price": 249.0,
  "unit": "г",
  "category_id": 3,
  "category": "Мясо и рыба",
  "best_before": "2026-08-14",
  "is_consumed": false
}
```

## Логика добавления продукта

Одной транзакцией (`app/services/pantry.py`):

1. категория ищется в `product_category` по названию без учёта регистра, при
   отсутствии — создаётся;
2. продукт берётся по `product_id` из подсказки, иначе ищется в `product` по
   названию, при отсутствии — создаётся с найденной категорией, автором
   (`id_user_created` из токена) и временем создания (`datetime_created`);
3. в `user_group_product` записывается строка с количеством, единицей
   измерения и сроком годности.

Цена (`price`) необязательна и хранит стоимость всей позиции, а не единицы
измерения. Она же заполняется при расчёте списка покупок
(`POST /api/groups/{group_id}/purchase/checkout`), поэтому у строк кладовой из
обоих источников цена попадает в одну и ту же колонку.

## Потребление и списание

Оба действия работают одинаково (`app/services/pantry.py`):

1. остаток строки считается как `quantity` минус суммы из
   `user_group_product_consumption` и `user_group_product_waste`;
2. количество больше остатка отклоняется с кодом `422`;
3. пишется строка в `user_group_product_consumption` (потребление) или в
   `user_group_product_waste` (причина «продукт испортился»);
4. пересчитываются флаги строки (`_update_flags`).

Причина «продукт добавлен ошибочно» записей о списании не создаёт — она только
проставляет `is_deleted`.

Флаги в `user_group_product` расставляются так:

| Флаг | Когда ставится |
| --- | --- |
| `is_over` | потребление плюс списания сравнялись с `quantity` |
| `is_consumed` | всё количество ушло в `user_group_product_consumption` |
| `is_wasted` | всё количество ушло в `user_group_product_waste` |
| `is_deleted` | запись помечена ошибочной |

В кладовую попадают строки, у которых не выставлены ни `is_over`, ни
`is_deleted`.

Тело запроса на списание:

```json
{ "reason": "spoiled", "quantity": 100 }
{ "reason": "mistake" }
```

## Реальные и демонстрационные группы (0019)

Обычный сервер использует `diplom_all`. Новая группа получает `real` и пустую
кладовую. Существующие группы при миграции получают `legacy`: приложение
сохраняет доступ владельцев, но происхождение данных не подтверждено.
В аналитике отбирать группы через `real_households` и дополнительно проверять
согласие и критерии исследования. Имя пользователя не определяет тип данных.

До обновления выполнить `check_households.sql` на копии БД. Инструкция:
[переход на 0019](../docs/12_DATABASE_ROLLOUT.md). После релиза нужен новый вход.

Демо работает отдельным процессом в схеме `diplom_demo`. Использовать
отдельный тестовый экземпляр БД или ограниченную роль и отдельный ключ подписи.
Предварительно настроить тестовое подключение. Из каталога backend:

```bash
(
  set -e
  export DB_SCHEMA=diplom_demo
  alembic upgrade head
  python seed_demo.py --login demo
  python seed_consumption.py --login demo
  uvicorn app.main:app --host 127.0.0.1 --port 8010
)
```

Пароль для новой демо-учётной записи запрашивается интерактивно. Генераторы
не удаляют строки: при повторном наполнении выберите новый демо-логин.
Основной Compose по-прежнему использует `diplom_all`.

## Структура

```
app/
  main.py             приложение FastAPI, CORS, /api/health
  config.py           настройки из .env
  database.py         engine, сессии SQLAlchemy
  models.py           модели таблиц схемы diplom_all
  schemas.py          схемы запросов и ответов
  routers/auth.py     эндпоинты регистрации и входа
  routers/pantry.py   категории и кладовая
  services/users.py   работа с пользователями и группами
  services/pantry.py  выборка продуктов группы
alembic/env.py        подключение Alembic к настройкам приложения
alembic/versions/     миграции схемы diplom_all
alembic.ini           конфигурация Alembic
seed_demo.py          демо-данные для кладовой
```

Обратите внимание: таблица единиц измерения в базе называется
`" unit_of_measurement"` — с пробелом в начале имени. В `models.py` это имя
указано как есть, поэтому SQLAlchemy экранирует его кавычками.

## Важно про пароли

По условию задачи пароли хранятся **в открытом виде** — так их кладёт
`services/users.py` и так же сравнивает при входе. Для реальной эксплуатации
это недопустимо: понадобится хеширование (например, bcrypt через `passlib`)
и выдача токена вместо возврата профиля.

Там же стоит вернуться к доступу: эндпоинты кладовой принимают `group_id`
из запроса и никак не проверяют, что клиент имеет к этой группе отношение.
Появится токен — проверку нужно добавить.

Ещё одно место на будущее: в таблице `user` нет уникального индекса по `login`.
Занятость логина проверяется запросом перед вставкой, поэтому при
одновременных регистрациях теоретически возможны дубликаты. Надёжнее добавить
уникальный индекс отдельной миграцией:

```python
op.execute(
    f'create unique index user_login_lower_key on "{SCHEMA}"."user" (lower(login))'
)
```
