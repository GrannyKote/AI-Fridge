# ПродуктыДома · Сервер и реестр API

> Исторический срез 9.6. [Текущая ветка: изменения после 9.6, схема 0055 и порядок проверки](83_TECHNICAL_GUIDE.md).

[Карта релиза](42_RELEASE_GUIDE.md) · [Схема данных](44_RELEASE_DATA.md) · [Эксплуатация](43_RELEASE_OPERATIONS.md). Срез `afa96ab`: **136 операций на 122 путях** в OpenAPI. Считались пары HTTP-метод + шаблон пути, а не экраны. Служебный приёмник ошибок скрыт из схемы и описан отдельно. Схема извлечена из изолированной копии без запуска lifespan и запросов к рабочей БД.

## Как проходит запрос

1. [main.py](../backend/app/main.py) создаёт FastAPI, подключает CORS, монитор ошибок и роутеры. При обычном запуске lifespan проверяет соединение через `select 1`. Импорт приложения для построения OpenAPI не равен успешному запуску.
2. Для защищённых запросов клиент передаёт `Authorization: Bearer <токен>`. [dependencies.py](../backend/app/dependencies.py) проверяет идентификатор и версию сессии по БД после разбора токена через [tokens.py](../backend/app/services/tokens.py). Проверка членства связывает пользователя и `group_id`. Знание идентификатора ресурса само по себе права не даёт.
3. [schemas.py](../backend/app/schemas.py) и локальные классы Pydantic внутри роутеров проверяют структуру данных. Ищите имя из таблицы в каталоге `backend/app`, в том числе в самом файле обработчика. Для сгенерированных имён вида `app__routers__pilot__Confirmation` ищите последний компонент. Параметры пути и строки запроса, обязательность полей и ограничения доступны в соответствующей операции OpenAPI.
4. [database.py](../backend/app/database.py) задаёт SQLAlchemy, пул с проверкой соединений, `SessionLocal` и зависимость `get_session`. Закрытие сессии не заменяет подтверждение операции. Ищите commit, блокировки, сохранение ключа повтора и проверки версии в обработчике и вызываемом сервисе.
5. Административные роутеры объединяют политики в [main.py](../backend/app/main.py); повтор имени останавливает сборку приложения. [admin_session](../backend/app/admin_access.py) проверяет текущую роль и действие, блокирует строки в порядке ID, размещает работу во вложенной транзакции. Успешное изменение и аудит фиксируются вместе. При исключении изменения откатываются, результат отказа или ошибки фиксируется отдельно. Это аудит панели после установления личности, не журнал всех действий семьи.

## Контрольная последовательность без записи

В изолированном окружении из [руководства запуска](43_RELEASE_OPERATIONS.md) сначала проверьте процесс, затем доступность соединения. Не переносите реальные токены и тела обращений в протоколы. Доступность Swagger и самой схемы через внешний прокси зависит от его конфигурации.

```bash
base=http://127.0.0.1:18439
curl --disable --noproxy '*' -fsS "$base/api/health/live"
curl --disable --noproxy '*' -fsS "$base/api/health"
```

- **Процесс:** `/api/health/live` возвращает `{"status":"ok"}` без обращения к БД в обработчике.
- **Соединение:** `/api/health` выполняет SQL и возвращает статус и имя схемы. Это не проверка всех таблиц или номера миграции.
- **Стенд:** `/api/health/ready` добавляется [сервером репетиции](../backend/tools/pilot_server.py). Не требуйте его от базового FastAPI.
- **Сигнал интерфейса:** `POST /api/monitor/frontend` регистрируется в [error_monitor.py](../backend/app/error_monitor.py) с `include_in_schema=False`. Это дополнительный маршрут вне подсчёта, не интерфейс отправки произвольных логов. См. [правила мониторинга](24_ERROR_MONITOR.md).

## Что делать при ошибке

| Код | Что сверить | Действие клиента |
|---|---|---|
| 401 | Вход, версия сессии, срок действия | Предложить повторный вход, не отправлять чужой черновик после смены профиля. |
| 403 | Членство, доступ к функции или политика роли | Перечитать контекст доступа. Не ставить отказ в очередь как сбой сети. |
| 404 | Объект и группа; для текущей закупки это может быть отсутствие плана | Обновить список, отличить пустое состояние от ошибки адреса. |
| 409 | Конфликт версии, статуса или повторяющееся имя | Получить свежие данные и показать расхождение до новой записи. |
| 422 | Схема параметров или предметные ограничения | Показать ошибку поля либо пояснение сервера. Поле detail может быть списком или текстом. |
| 503 | Обработчик OperationalError в main.py, соединение с PostgreSQL | Проверить готовность и состояние БД. Не воспроизводить вслепую операцию с неизвестным результатом. |

Набор кодов зависит от маршрута. Успешный HTTP-ответ не подтверждает физическую покупку, доставку уведомления или достоверность распознавания. При обрыве после отправки сначала перечитайте состояние. Ключ повтора используйте только там, где он предусмотрен контрактом, для той же операции. Примеры: [закупки](../backend/app/routers/shopping.py), [синхронизация](../backend/app/services/list_sync.py), [два цикла](../backend/tests/check_two_cycles_postgres.py).

## Как обновлять реестр

В чистой копии backend с тестовыми зависимостями, без локального файла настроек и переменных рабочей среды, можно получить перечень операций без старта сервера. Запускайте из каталога backend. Не используйте адрес постоянной базы.

```bash
POSTGRES_HOST='' DATABASE_URL='postgresql+psycopg://127.0.0.1:1/unused' \
PILOT_LIVE_APPROVED=false PUSH_ENABLED=false PUSH_SEND_ENABLED=false \
python -B -c '
from app.main import app
paths = app.openapi()["paths"]
ops = sorted((method.upper(), path, spec["operationId"])
             for path, methods in paths.items() for method, spec in methods.items())
print(len(paths), len(ops))
for row in ops:
    print(*row)
'
```

При изменении контракта сравните метод, путь, обработчик, модель, код успеха, права и потребителей в [клиенте](../frontend/app/src/api). Вложенные роутеры подключаются с префиксом, поэтому простой поиск декораторов не даёт окончательного URL. Отдельно проверьте скрытые служебные операции и маршруты тестового стенда.

## Указатель операций по модулям

«Семья» означает проверку членства, «профиль» проверку текущего пользователя. Для панели перечислены роли из POLICY, а не гарантия выполнения: ограничения состояния и устаревшие маршруты сохраняются. «См. код» означает, что прямая типовая зависимость в обработчике не найдена, а не обещание публичного доступа. Например, [watch](../backend/app/routers/list_watch.py) проверяет членство через authorize. В колонке входа только тело, без path/query/header. Обозначение `–` означает отсутствие тела в описании, `*` означает отсутствие конкретной схемы.

### [app/main.py](../backend/app/main.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/health` | `health` | см. код | `–` | `200 object` |
| `GET /api/health/live` | `health_live` | см. код | `–` | `200 object` |

### [app/routers/admin.py](../backend/app/routers/admin.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `DELETE /api/admin/catalog/aliases/{alias_id}` | `delete_alias` | owner | `–` | `200 *` |
| `DELETE /api/admin/news/{news_id}` | `delete_news` | owner | `–` | `204 –` |
| `GET /api/admin/audit` | `list_audit` | owner | `–` | `200 AuditPage` |
| `GET /api/admin/catalog/aliases` | `aliases` | owner | `–` | `200 AliasOut[]` |
| `GET /api/admin/feedback` | `list_feedback` | owner / support | `–` | `200 AdminFeedbackListItemOut[]` |
| `GET /api/admin/feedback/{feedback_id}` | `get_feedback` | owner / support | `–` | `200 AdminFeedbackDetailOut` |
| `GET /api/admin/feedback/{feedback_id}/items/{item_id}` | `get_feedback_item` | owner / support | `–` | `200 *` |
| `GET /api/admin/news` | `list_news` | owner | `–` | `200 AdminNewsListItemOut[]` |
| `GET /api/admin/news/{news_id}` | `get_news` | owner | `–` | `200 AdminNewsOut` |
| `GET /api/admin/news/{news_id}/seen` | `list_news_viewers` | owner | `–` | `200 AdminNewsViewerOut[]` |
| `GET /api/admin/pilot` | `aggregates` | owner / analyst | `–` | `200 *` |
| `GET /api/admin/users` | `list_users` | owner | `–` | `200 AdminUserListItemOut[]` |
| `PATCH /api/admin/news/{news_id}` | `update_news` | owner | `AdminNewsUpdate` | `200 AdminNewsOut` |
| `PATCH /api/admin/users/{user_id}/role` | `change_role` | owner | `AdminRoleUpdate` | `200 AdminUserListItemOut` |
| `POST /api/admin/catalog/aliases` | `add_alias` | owner | `AliasCreate` | `200 *` |
| `POST /api/admin/catalog/bases` | `create_base` | owner | `BaseProductCreate` | `201 *` |
| `POST /api/admin/catalog/bases/{base_id}/variants` | `create_variant` | owner | `ProductVariantCreate` | `201 *` |
| `POST /api/admin/feedback/{feedback_id}/reply` | `reply_to_feedback` | owner / support | `AdminFeedbackReplyCreate` | `201 AdminFeedbackReplyOut` |
| `POST /api/admin/news` | `create_news` | owner | `AdminNewsUpdate` | `201 AdminNewsOut` |
| `PUT /api/admin/products/{product_id}/classification` | `set_classification` | owner | `ProductClassification` | `204 –` |

### [app/routers/admin_analytics.py](../backend/app/routers/admin_analytics.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/analytics` | `product_analytics` | owner / analyst | `–` | `200 *` |

### [app/routers/admin_dishes.py](../backend/app/routers/admin_dishes.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/dishes` | `list_dishes` | owner / editor | `–` | `200 *` |
| `GET /api/admin/dishes/{dish_id}` | `get_dish` | owner / editor | `–` | `200 *` |
| `GET /api/admin/dishes/{dish_id}/history` | `dish_history` | owner / editor | `–` | `200 *` |
| `GET /api/admin/dishes/{dish_id}/history/{version}` | `dish_version` | owner / editor | `–` | `200 *` |
| `POST /api/admin/dishes` | `create_dish` | owner / editor | `Recipe` | `201 *` |
| `POST /api/admin/dishes/{dish_id}/publish` | `publish_dish` | owner / editor | `Revision` | `200 *` |
| `POST /api/admin/dishes/{dish_id}/return` | `return_dish` | owner / editor | `Revision` | `200 *` |
| `POST /api/admin/dishes/{dish_id}/review` | `review_dish` | owner / editor | `Revision` | `200 *` |
| `PUT /api/admin/dishes/{dish_id}` | `save_dish` | owner / editor | `app__routers__admin_dishes__Edit` | `200 *` |

### [app/routers/admin_health.py](../backend/app/routers/admin_health.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/health` | `service_health` | owner / operator | `–` | `200 *` |

### [app/routers/admin_overview.py](../backend/app/routers/admin_overview.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/overview` | `admin_overview` | owner | `–` | `200 *` |

### [app/routers/admin_products.py](../backend/app/routers/admin_products.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/products` | `search_admin_products` | owner / editor | `–` | `200 *` |
| `POST /api/admin/products/apply` | `apply_alias_change` | owner / editor | `Apply` | `200 *` |
| `POST /api/admin/products/changes/{change_id}/preview` | `preview_alias_undo` | owner / editor | `–` | `200 *` |
| `POST /api/admin/products/changes/{change_id}/undo` | `undo_alias_change` | owner / editor | `app__routers__admin_products__Confirmation` | `200 *` |
| `POST /api/admin/products/inspect` | `inspect_product_line` | owner / editor | `Example` | `200 *` |
| `POST /api/admin/products/preview` | `preview_alias_change` | owner / editor | `app__routers__admin_products__Edit` | `200 *` |

### [app/routers/admin_support.py](../backend/app/routers/admin_support.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/admin/support` | `list_support_queue` | owner / support | `–` | `200 *` |
| `GET /api/admin/support/{feedback_id}` | `get_support_ticket` | owner / support | `–` | `200 *` |
| `PATCH /api/admin/support/{feedback_id}` | `update_support_ticket` | owner / support | `TicketUpdate` | `200 *` |

### [app/routers/auth.py](../backend/app/routers/auth.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `POST /api/auth/login` | `login` | см. код | `LoginRequest` | `200 UserOut` |
| `POST /api/auth/recover` | `recover` | см. код | `RedeemRecovery` | `204 –` |
| `POST /api/auth/recovery-code` | `recovery_code` | профиль | `IssueRecovery` | `200 *` |
| `POST /api/auth/register` | `register` | см. код | `RegisterRequest` | `201 UserOut` |

### [app/routers/family.py](../backend/app/routers/family.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `DELETE /api/groups/{group_id}/family/invitations/{invitation_id}` | `revoke` | семья | `–` | `204 –` |
| `GET /api/families` | `groups` | профиль | `–` | `200 GroupOut[]` |
| `GET /api/groups/{group_id}/family` | `details` | семья | `–` | `200 *` |
| `POST /api/families/join` | `join` | профиль | `Join` | `200 GroupOut[]` |
| `POST /api/families/preview` | `preview` | профиль | `InvitationCode` | `200 *` |
| `POST /api/groups/{group_id}/family/invitations` | `invite` | семья | `–` | `201 *` |
| `PUT /api/groups/{group_id}/family/assignee` | `assign` | семья | `Assignment` | `200 *` |
| `PUT /api/groups/{group_id}/family/preferences` | `preferences` | семья | `Preferences` | `200 *` |

### [app/routers/feedback.py](../backend/app/routers/feedback.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `POST /api/feedback` | `create_feedback` | профиль | `Body_create_feedback_api_feedback_post` | `201 FeedbackOut` |

### [app/routers/insights.py](../backend/app/routers/insights.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/insights` | `insights` | семья | `–` | `200 object` |
| `GET /api/groups/{group_id}/insights/meals` | `meal_progress` | семья | `–` | `200 object` |

### [app/routers/list_watch.py](../backend/app/routers/list_watch.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/purchase/watch` | `watch` | см. код | `–` | `200 *` |

### [app/routers/meals.py](../backend/app/routers/meals.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/meals` | `period` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/catalog` | `catalog` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/catalog/{dish_id}/{version}/photo` | `catalog_photo` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/history` | `cooking_history` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/leftovers` | `leftovers` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/recent` | `recent` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/recipes` | `recipes` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/meals/reviews` | `reviews` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/meals` | `create` | семья | `Plan` | `201 *` |
| `POST /api/groups/{group_id}/meals/prepared` | `prepared` | семья | `Prepared` | `201 *` |
| `POST /api/groups/{group_id}/meals/recipes/{recipe_id}/schedule` | `schedule` | семья | `Schedule` | `201 *` |
| `POST /api/groups/{group_id}/meals/reviews` | `review` | семья | `Review` | `201 *` |
| `POST /api/groups/{group_id}/meals/week` | `week` | семья | `Week` | `200 *` |
| `POST /api/groups/{group_id}/meals/{meal_id}/cancel` | `cancel` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/meals/{meal_id}/consume` | `consume` | семья | `Usage` | `200 *` |
| `POST /api/groups/{group_id}/meals/{meal_id}/portions` | `portions` | семья | `PortionChange` | `200 *` |
| `PUT /api/groups/{group_id}/meals/{meal_id}` | `change` | семья | `Plan` | `200 *` |

### [app/routers/news.py](../backend/app/routers/news.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/news` | `list_news` | профиль | `–` | `200 NewsListItemOut[]` |
| `POST /api/news/personal/{personal_id}/seen` | `mark_personal_news_seen` | профиль | `–` | `200 NewsOut` |
| `POST /api/news/{news_id}/seen` | `mark_news_seen` | профиль | `–` | `200 NewsOut` |

### [app/routers/pantry.py](../backend/app/routers/pantry.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `DELETE /api/groups/{group_id}/catalog/aliases/{alias_id}` | `forget_alias` | семья | `–` | `204 –` |
| `GET /api/catalog/bases` | `base_products` | см. код | `–` | `200 BaseProductOut[]` |
| `GET /api/categories` | `categories` | см. код | `–` | `200 CategoryOut[]` |
| `GET /api/groups/{group_id}/base-stock` | `base_stock` | семья | `–` | `200 BaseStockOut[]` |
| `GET /api/groups/{group_id}/catalog/aliases` | `group_aliases` | семья | `–` | `200 HouseholdAliasOut[]` |
| `GET /api/groups/{group_id}/products` | `products` | семья | `–` | `200 PantryItemOut[]` |
| `GET /api/groups/{group_id}/reminders` | `reminders` | семья | `–` | `200 PantryItemOut[]` |
| `GET /api/groups/{group_id}/stock-actions` | `stock_actions` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/usage` | `usage_stats` | семья | `–` | `200 UsageStatsOut` |
| `GET /api/places` | `places` | см. код | `–` | `200 PlaceOut[]` |
| `GET /api/products/search` | `search_products` | см. код | `–` | `200 ProductSuggestionOut[]` |
| `GET /api/units` | `units` | см. код | `–` | `200 UnitOut[]` |
| `PATCH /api/groups/{group_id}/products/{item_id}` | `update_product` | семья | `PantryItemUpdate` | `200 PantryItemOut` |
| `POST /api/catalog/receipt-preview` | `receipt_preview` | профиль | `ReceiptLine` | `200 ReceiptPreview` |
| `POST /api/groups/{group_id}/catalog/receipt-preview` | `group_receipt_preview` | семья | `ReceiptLine` | `200 ReceiptPreview` |
| `POST /api/groups/{group_id}/products` | `add_product` | семья | `PantryItemCreate` | `201 PantryItemOut` |
| `POST /api/groups/{group_id}/products/import` | `import_products` | семья | `PantryImportRequest` | `200 PantryImportResult` |
| `POST /api/groups/{group_id}/products/move` | `move_products` | семья | `PantryMoveCreate` | `200 PantryItemOut[]` |
| `POST /api/groups/{group_id}/products/{item_id}/consumption` | `consume_product` | семья | `ConsumptionCreate` | `201 PantryItemOut` |
| `POST /api/groups/{group_id}/products/{item_id}/review` | `review_lot` | семья | `LotReview` | `200 *` |
| `POST /api/groups/{group_id}/products/{item_id}/waste` | `waste_product` | семья | `WasteCreate` | `201 PantryItemOut` |
| `POST /api/groups/{group_id}/reminders/seen` | `reminders_seen` | семья | `–` | `204 –` |
| `POST /api/groups/{group_id}/stock-actions/{action_id}/undo` | `undo_action` | семья | `–` | `200 *` |
| `PUT /api/groups/{group_id}/catalog/aliases` | `confirm_alias` | семья | `HouseholdAliasConfirm` | `200 HouseholdAliasOut` |

### [app/routers/pilot.py](../backend/app/routers/pilot.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/pilot` | `status` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/pilot/confirm` | `confirm` | семья | `app__routers__pilot__Confirmation` | `200 *` |
| `POST /api/groups/{group_id}/pilot/consent` | `consent` | семья | `Consent` | `200 *` |
| `POST /api/groups/{group_id}/pilot/start` | `start` | семья | `Empty` | `200 *` |
| `POST /api/groups/{group_id}/pilot/withdraw` | `withdraw` | семья | `Empty` | `200 *` |

### [app/routers/planning.py](../backend/app/routers/planning.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/budget/{month}` | `read_budget` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/prediction-feedback` | `ratings` | семья | `–` | `200 *` |
| `PUT /api/groups/{group_id}/budget/{month}` | `change_budget` | семья | `BudgetChange` | `200 *` |
| `PUT /api/groups/{group_id}/prediction-feedback/{product_id}` | `rate` | семья | `Opinion` | `200 *` |

### [app/routers/predictions.py](../backend/app/routers/predictions.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/predictions` | `family_predictions` | семья | `–` | `200 *` |

### [app/routers/push.py](../backend/app/routers/push.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/push` | `config` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/push/status` | `status` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/push/subscribe` | `subscribe` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/push/unsubscribe` | `unsubscribe` | семья | `–` | `200 *` |

### [app/routers/recognition.py](../backend/app/routers/recognition.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `GET /api/groups/{group_id}/recognition/status` | `status` | семья | `–` | `200 *` |
| `POST /api/groups/{group_id}/recognition/{mode}` | `recognize` | семья | `object` | `200 *` |

### [app/routers/shopping.py](../backend/app/routers/shopping.py)

| Метод и путь | Обработчик | Доступ | Тело | Успех по схеме |
|---|---|---|---|---|
| `DELETE /api/groups/{group_id}/purchases/{item_id}` | `delete_purchase` | семья | `–` | `204 –` |
| `GET /api/groups/{group_id}/purchase` | `purchase_header` | семья | `–` | `200 PurchaseHeaderOut` |
| `GET /api/groups/{group_id}/purchase/plan-needs` | `plan_needs` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/purchase/status` | `purchase_status` | семья | `–` | `200 PurchaseHeaderOut / null` |
| `GET /api/groups/{group_id}/purchase/sync` | `sync_list` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/purchase/versions` | `list_versions` | семья | `–` | `200 *` |
| `GET /api/groups/{group_id}/purchases` | `purchases` | семья | `–` | `200 PurchaseOut[]` |
| `PATCH /api/groups/{group_id}/purchase/plan` | `set_plan_date` | семья | `PlanDateUpdate` | `200 PurchaseHeaderOut` |
| `PATCH /api/groups/{group_id}/purchases/{item_id}` | `edit_quantity` | семья | `QuantityEdit` | `200 PurchaseOut` |
| `POST /api/groups/{group_id}/purchase/checkout` | `checkout_purchase` | семья | `PurchaseCheckout` | `204 –` |
| `POST /api/groups/{group_id}/purchase/manual` | `manual_change` | семья | `ManualChange` | `200 *` |
| `POST /api/groups/{group_id}/purchase/{purchase_id}/approve` | `approve` | семья | `PurchaseFinish` | `200 *` |
| `POST /api/groups/{group_id}/purchase/{purchase_id}/cancel` | `cancel_purchase` | семья | `–` | `200 PurchaseHeaderOut` |
| `POST /api/groups/{group_id}/purchase/{purchase_id}/finish` | `finish_purchase` | семья | `PurchaseFinish` | `200 PurchaseHeaderOut` |
| `POST /api/groups/{group_id}/purchase/{purchase_id}/next` | `next_purchase` | семья | `PurchaseFinish` | `201 PurchaseHeaderOut` |
| `POST /api/groups/{group_id}/purchase/{purchase_id}/repeat/{version_id}` | `repeat` | семья | `–` | `200 PurchaseHeaderOut` |
| `POST /api/groups/{group_id}/purchases` | `add_purchase` | семья | `PurchaseCreate` | `201 PurchaseOut` |
