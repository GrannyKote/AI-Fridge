# Контракты API

[К оглавлению](00_MASTER_PLAN.md) · 28.12.2026

## Каталог и единицы

GET /api/units возвращает также base_unit и factor (для неизвестных мер оба null). Количество в базовой мере равно количеству, умноженному на factor. GET /api/products/search ищет буквальный префикс, точные совпадения идут первыми. Конфликт product_id с названием или категорией, неоднозначность без выбора и неверная единица при записи дают 422. В /usage одна категория может иметь несколько строк по разным мерам, а продукт дополнительно передаёт product_id.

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
| GET | /api/catalog/bases | pantry.py:78 | base_products |
| GET | /api/groups/{group_id}/base-stock | pantry.py:239 | base_stock |
| POST | /api/admin/catalog/bases | admin.py:30 | create_base |
| POST | /api/admin/catalog/bases/{base_id}/variants | admin.py:39 | create_variant |
| PUT | /api/admin/products/{product_id}/classification | admin.py:48 | set_classification |
| GET | /api/categories | pantry.py:59 | categories |
| GET | /api/units | pantry.py:64 | units |
| GET | /api/places | pantry.py:73 | places |
| GET | /api/products/search | pantry.py:83 | search_products |
| GET | /api/groups/{group_id}/products | pantry.py:112 | products |
| GET | /api/groups/{group_id}/reminders | pantry.py:117 | reminders |
| POST | /api/groups/{group_id}/reminders/seen | pantry.py:122 | reminders_seen |
| POST | /api/groups/{group_id}/products | pantry.py:127 | add_product |
| PATCH | /api/groups/{group_id}/products/{item_id} | pantry.py:146 | update_product |
| POST | /api/groups/{group_id}/products/move | pantry.py:165 | move_products |
| POST | /api/groups/{group_id}/products/{item_id}/consumption | pantry.py:184 | consume_product |
| GET | /api/groups/{group_id}/usage | pantry.py:206 | usage_stats |
| POST | /api/groups/{group_id}/products/{item_id}/waste | pantry.py:215 | waste_product |
| GET | /api/groups/{group_id}/purchases | shopping.py:26 | purchases |
| POST | /api/groups/{group_id}/purchases | shopping.py:31 | add_purchase |
| DELETE | /api/groups/{group_id}/purchases/{item_id} | shopping.py:50 | delete_purchase |
| GET | /api/groups/{group_id}/purchase | shopping.py:63 | purchase_header |
| PATCH | /api/groups/{group_id}/purchase/plan | shopping.py:72 | set_plan_date |
| POST | /api/groups/{group_id}/purchase/checkout | shopping.py:81 | checkout_purchase |
| POST | /api/feedback | feedback.py:12 | create_feedback |
| GET | /api/news | news.py:22 | list_news |
| POST | /api/news/{news_id}/seen | news.py:30 | mark_news_seen |
| POST | /api/news/personal/{personal_id}/seen | news.py:42 | mark_personal_news_seen |
| GET | /api/admin/users | admin.py:60 | list_users |
| PATCH | /api/admin/users/{user_id}/password | admin.py:68 | update_user_password |
| GET | /api/admin/feedback | admin.py:79 | list_feedback |
| GET | /api/admin/feedback/{feedback_id} | admin.py:87 | get_feedback |
| GET | /api/admin/feedback/{feedback_id}/items/{item_id} | admin.py:99 | get_feedback_item |
| POST | /api/admin/feedback/{feedback_id}/reply | admin.py:121 | reply_to_feedback |
| POST | /api/admin/news | admin.py:152 | create_news |
| GET | /api/admin/news | admin.py:162 | list_news |
| GET | /api/admin/news/{news_id}/seen | admin.py:173 | list_news_viewers |
| GET | /api/admin/news/{news_id} | admin.py:185 | get_news |
| PATCH | /api/admin/news/{news_id} | admin.py:197 | update_news |
| DELETE | /api/admin/news/{news_id} | admin.py:216 | delete_news |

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
