# Контракты API

[К оглавлению](00_MASTER_PLAN.md) · 28.12.2026

## Каталог и единицы

GET /api/units возвращает также base_unit и factor (для неизвестных мер оба null). Количество в базовой мере равно количеству, умноженному на factor. GET /api/products/search ищет буквальный префикс, точные совпадения идут первыми. Конфликт product_id с названием или категорией, неоднозначность без выбора и неверная единица при записи дают 422. В /usage одна категория может иметь несколько строк по разным мерам, а продукт дополнительно передаёт product_id.

## PD-10.3: границы закупки

Докупка вызывает checkout по оставшимся ID и не создаёт новый цикл. POST /api/groups/{group_id}/purchase/{purchase_id}/next принимает {"pending_ids":[42]} для текущей partial. В одной транзакции старая закупка становится completed, новая получает другой id, status planned и plan_date null. Ответ 201. Неприобретённые строки сохраняются в исходной закупке без зачисления или переноса. Устаревший список, повтор или неподходящий статус: 409; чужая группа: 403. POST /purchases допускает purchase_id: добавление по старому номеру отклоняется с 422.

## PD-10.2: ручное завершение

POST /api/groups/{group_id}/purchase/{purchase_id}/finish принимает {"pending_ids":[42,43]} со всеми ID оставшихся строк. Если строки уже удалены, передать пустой массив. Только для partial. Ответ 200: статус completed, зафиксирована дата завершения. Новых партий нет. При несовпадении списка, повторе или устаревшем ID возвращается 409, нужно обновить список. Для чужой группы 403.

## PD-10.1: статусы (0025)

GET /api/groups/{group_id}/purchase/status возвращает активную закупку, иначе последнюю по ID или null. Поля: id, plan_date, status (planned, partial, completed, cancelled). GET /purchase по-прежнему обслуживает баннер активного плана с датой. Подтверждение части количества даёт partial, подтверждение всех оставшихся строк даёт completed.

POST /api/groups/{group_id}/purchase/{purchase_id}/cancel без тела отменяет только активную закупку этой группы. Ответ 200 с cancelled; устаревший ID или закрытая закупка дают 409, чужая группа 403. Повторное подтверждение отменённой строки не зачисляет товар. Отмена затрагивает весь список, а не партии кладовой.

## Ручной приход и факт покупки (0024)

При добавлении партии и в элементе `items` при checkout можно передать `{"brand":"Зерно","package":{"kind":"bag","size":0.25,"unit":"кг","count":2}}` в дополнение к обязательным полям. Оба поля необязательны. Типы: `pack`, `bottle`, `carton`, `bag`, `jar`, `box`, `tray`, `can`.

`count` целое положительное. Факт вычисляется из фасовки в единице партии. Несовместимые меры или расхождение с явным `quantity` дают 422. При плане 300 г в примере зачисляется 500 г, план не переписывается. Checkout возвращает 204, повтор той же строки даёт 422. В выдаче партий `brand` и `package` допускают null; упаковка содержит также `id`, размер возвращается в г, мл или шт.

## Семейные подтверждения (0023)

Префикс /api/groups/{group_id}/catalog. Все маршруты проверяют членство (401/403). POST receipt-preview принимает text, возвращает household_alias_id при точном семейном совпадении. Если правила нет, применяется словарь 0022. Глобальный предпросмотр не показывает частные правила.

GET aliases возвращает текущие соответствия группы. PUT aliases принимает text, base_product_id, необязательный variant_id, при замене expected_id из предпросмотра. Повтор того же выбора возвращает существующую запись. Конкурирующая замена без актуального ID даёт 409: повторить предпросмотр. Несовместимые база, разновидность и жирность дают 422. DELETE aliases/{alias_id} возвращает 204 или 404 для отсутствующей либо чужой записи. Участник не может передать чужой ID группы или автора в теле запроса.

## Синонимы и текст чека (0022)

POST /api/catalog/receipt-preview требует авторизации. Вход: {"text":"МОЛ ПРОСТОКВ ПАСТ 3.2% 930МЛ"}. Одна строка, до 512 символов. Ответ: original, normalized, amount (или null), candidates и status. Поля amount: count, size, unit, quantity и base_unit. Подтверждение проходит отдельно в форме кладовой.

Администратор получает список, создаёт и удаляет связи по ID. Для POST передать name, base_product_id и необязательный variant_id. Не указывать фасовку. Дубликаты и неверные связи отклоняются с 422.

## Каталог 0021

GET /api/catalog/bases возвращает список баз с категориями и массивом variants. Поиск, кладовая и покупки возвращают base_product_id и variant_id. Эти поля не задаются обычным пользователем. GET /api/groups/{group_id}/base-stock возвращает суммы положительных остатков по базе и мере с разбивкой по разновидностям. Не учитываются закрытые и удалённые партии, прошедший срок, неизвестные меры и товары без базы. Это не подтверждение пригодности для рецепта.

Администратор добавляет базу по name и category_id, затем разновидность по полному name и необязательному fat_percent. Ответ на создание: 201 и id. Для классификации товара передать оба поля base_product_id и variant_id, для снятия привязки передать два null. Успех: 204. Требуются права администратора, нарушение связей даёт 422.

## Действующие обработчики

С 0019 ответ входа и регистрации включает groups[].data_mode (real, legacy, demo). Клиент не выбирает тип. Все пути /api/groups/{group_id}/… проверяют принадлежность к группе: 401 требует входа, 403 означает отсутствие членства. Токен действует только для своей схемы. До обновления проверить повторный вход клиента.

Снимок декораторов backend/app/routers/*.py. Структуры тел и ответов см. backend/app/schemas.py. Перечень не заменяет проверку маршрутов в запущенной сборке.

| Метод | Путь | Файл и строка | Обработчик |
|---|---|---|---|
| POST | /api/auth/register | auth.py:30 | register |
| POST | /api/auth/login | auth.py:49 | login |
| POST | /api/groups/{group_id}/catalog/receipt-preview | pantry.py:254 | group_receipt_preview |
| GET | /api/groups/{group_id}/catalog/aliases | pantry.py:259 | group_aliases |
| PUT | /api/groups/{group_id}/catalog/aliases | pantry.py:266 | confirm_alias |
| DELETE | /api/groups/{group_id}/catalog/aliases/{alias_id} | pantry.py:277 | forget_alias |
| POST | /api/catalog/receipt-preview | pantry.py:287 | receipt_preview |
| GET | /api/admin/catalog/aliases | admin.py:230 | aliases |
| POST | /api/admin/catalog/aliases | admin.py:235 | add_alias |
| DELETE | /api/admin/catalog/aliases/{alias_id} | admin.py:244 | delete_alias |
| GET | /api/catalog/bases | pantry.py:88 | base_products |
| GET | /api/groups/{group_id}/base-stock | pantry.py:249 | base_stock |
| POST | /api/admin/catalog/bases | admin.py:34 | create_base |
| POST | /api/admin/catalog/bases/{base_id}/variants | admin.py:43 | create_variant |
| PUT | /api/admin/products/{product_id}/classification | admin.py:52 | set_classification |
| GET | /api/categories | pantry.py:69 | categories |
| GET | /api/units | pantry.py:74 | units |
| GET | /api/places | pantry.py:83 | places |
| GET | /api/products/search | pantry.py:93 | search_products |
| GET | /api/groups/{group_id}/products | pantry.py:122 | products |
| GET | /api/groups/{group_id}/reminders | pantry.py:127 | reminders |
| POST | /api/groups/{group_id}/reminders/seen | pantry.py:132 | reminders_seen |
| POST | /api/groups/{group_id}/products | pantry.py:137 | add_product |
| PATCH | /api/groups/{group_id}/products/{item_id} | pantry.py:156 | update_product |
| POST | /api/groups/{group_id}/products/move | pantry.py:175 | move_products |
| POST | /api/groups/{group_id}/products/{item_id}/consumption | pantry.py:194 | consume_product |
| GET | /api/groups/{group_id}/usage | pantry.py:216 | usage_stats |
| POST | /api/groups/{group_id}/products/{item_id}/waste | pantry.py:225 | waste_product |
| GET | /api/groups/{group_id}/purchases | shopping.py:26 | purchases |
| POST | /api/groups/{group_id}/purchases | shopping.py:31 | add_purchase |
| DELETE | /api/groups/{group_id}/purchases/{item_id} | shopping.py:50 | delete_purchase |
| GET | /api/groups/{group_id}/purchase | shopping.py:63 | purchase_header |
| PATCH | /api/groups/{group_id}/purchase/plan | shopping.py:72 | set_plan_date |
| POST | /api/groups/{group_id}/purchase/checkout | shopping.py:81 | checkout_purchase |
| GET | /api/groups/{group_id}/purchase/status | shopping.py:96 | purchase_status |
| POST | /api/groups/{group_id}/purchase/{purchase_id}/cancel | shopping.py:101 | cancel_purchase |
| POST | /api/groups/{group_id}/purchase/{purchase_id}/finish | shopping.py:109 | finish_purchase |
| POST | /api/groups/{group_id}/purchase/{purchase_id}/next | shopping.py:118 | next_purchase |
| POST | /api/feedback | feedback.py:12 | create_feedback |
| GET | /api/news | news.py:22 | list_news |
| POST | /api/news/{news_id}/seen | news.py:30 | mark_news_seen |
| POST | /api/news/personal/{personal_id}/seen | news.py:42 | mark_personal_news_seen |
| GET | /api/admin/users | admin.py:64 | list_users |
| PATCH | /api/admin/users/{user_id}/password | admin.py:72 | update_user_password |
| GET | /api/admin/feedback | admin.py:83 | list_feedback |
| GET | /api/admin/feedback/{feedback_id} | admin.py:91 | get_feedback |
| GET | /api/admin/feedback/{feedback_id}/items/{item_id} | admin.py:103 | get_feedback_item |
| POST | /api/admin/feedback/{feedback_id}/reply | admin.py:125 | reply_to_feedback |
| POST | /api/admin/news | admin.py:156 | create_news |
| GET | /api/admin/news | admin.py:166 | list_news |
| GET | /api/admin/news/{news_id}/seen | admin.py:177 | list_news_viewers |
| GET | /api/admin/news/{news_id} | admin.py:189 | get_news |
| PATCH | /api/admin/news/{news_id} | admin.py:201 | update_news |
| DELETE | /api/admin/news/{news_id} | admin.py:220 | delete_news |

## Контракт R0: подтверждение покупки

POST /api/groups/{group_id}/purchase/checkout. Отправлять только отмеченные строки с ID текущего списка. В quantity передаётся фактическое количество в единице этой строки. Цена необязательна.

```json
{"items":[{"id":1,"quantity":125.5,"price":null,"best_before":"2027-01-01","storage_place_id":1}]}
```

- 204 без тела: перечитать покупки и кладовую. При исходных 300 г в списке останется новая строка 174,5 г. Нельзя повторно использовать ID уже зачисленной строки.
- 422 при повторе того же ID или отсутствии открытого списка: перечитать состояние и показать результат, не считать ошибку доказательством отсутствия зачисления. Список без недостач получает actual_date.
- В GET /api/groups/{group_id}/purchase возвращается запланированный открытый заголовок. При отсутствии даты 404 не означает отсутствия позиций в GET /api/groups/{group_id}/purchases.

## Предложения, не реализованные маршруты

| Операция внутри группы | Вход | Результат и ограничение |
|---|---|---|
| POST recipes | название, базовые порции, ингредиенты и меры | Версия рецепта; неизвестная мера помечена |
| POST plans | блюда с версиями, порциями и временем | ID и версия исходного плана |
| POST plans/{id}/preview | версия, выбранные подтверждения | потребность, пригодный запас, дефицит, вопросы; без изменения запасов |
| POST cycles/{id}/confirm | версия, уникальный ключ и строки факта | Ссылки на факты; повтор ключа возвращает прежний результат |
| POST cycles/{id}/complete | подтверждение основной закупки | Не более одного completion, не по одному клику на каждую строку |
| POST meals/{id}/consume | подтверждённый расход, ключ операции | Остатки по партиям, атомарная запись или отказ |

Перед добавлением сверить подходящие существующие ручки. Предлагаемый ответ на конфликт версий 409 с требованием обновить состояние. Этот ответ не является сегодняшним поведением checkout.
## E04: повтор checkout после потери ответа (0026)

POST /api/groups/{group_id}/purchase/checkout принимает необязательный operation_id (1–80 латинских букв, цифр, дефисов или подчёркиваний). При повторе того же тела с тем же ключом в группе возвращается 204 даже после закрытия закупки. Изменение тела с использованным ключом даёт 409. Без ключа сохраняется прежняя проверка актуальности строк. Клиент формирует ключ из минимального ID: зачисленные строки повторно не используются, у недостачи новый ID. Журнал и партии сохраняются одной транзакцией. Откат 0026 при наличии событий заблокирован.
