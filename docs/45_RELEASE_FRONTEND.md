# ПродуктыДома: фронтенд релиза 9.6

> Исторический срез 9.6. [Текущая ветка: изменения после 9.6, схема 0055 и порядок проверки](83_TECHNICAL_GUIDE.md).

Ветка `add-ml-CV`, срез `afa96ab`. Глава описывает клиент из [frontend/app](../frontend/app/) и его взаимодействие с API, а не состояние рабочего сервера. Для проверки поведения в этом релизе приоритет имеют [таблица маршрутов](../frontend/app/src/App.jsx) и [правила доступа](../frontend/app/src/auth/RouteGuards.jsx): после входа семья попадает на «Сегодня», а не в кладовую, и запросы используют токен.

## Как открыть проект и запустить клиент

Нужны Node.js и npm. Диапазон Node.js у Vite в [файле зависимостей](../frontend/app/package-lock.json): `^20.19.0 || >=22.12.0`. Для локальной проверки используйте отдельный тестовый API с вымышленными данными. Vite не запускает бэкенд и не создаёт пользователей.

Из корня репозитория в чистом рабочем каталоге:

```bash
cd frontend/app
npm ci
npm run dev -- --host 127.0.0.1
```

Откройте адрес из вывода Vite, обычно `http://127.0.0.1:5173/`. По умолчанию [конфигурация Vite](../frontend/app/vite.config.js) включает `host: true`, поэтому в примере сервер ограничен локальным интерфейсом. Есть два разных способа настроить подключение:

| Настройка | Что меняет |
|---|---|
| `VITE_API_PROXY` | Адрес назначения прокси для путей `/api` в `dev` и `preview`. По умолчанию `http://127.0.0.1:8000`. Пример: `VITE_API_PROXY=http://127.0.0.1:8100 npm run dev -- --host 127.0.0.1`. |
| `VITE_API_URL` | Префикс запросов самого клиента. По умолчанию `/api`. Если задан полный адрес, включите в него путь API; правила доступа между источниками настраиваются отдельно. Это не настройка прокси, значения клиентской сборки не предназначены для секретов. |

Проверить, куда идёт запрос, проще всего по его пути и статусу в сети браузера. Не переносите в отчёт заголовок авторизации, содержимое хранилищ, приглашения или резервные коды. Сигналы мониторинга всегда отправляются на текущий источник, даже если для остальных вызовов задан другой адрес API.

## От загрузки страницы до первого экрана

1. [index.html](../frontend/app/index.html) задаёт контейнер `#root`, начальную светлую схему и метаданные. [main.jsx](../frontend/app/src/main.jsx) устанавливает монитор ошибок, вызывает `registerSW({ immediate: true })` и монтирует React в `StrictMode`.
2. [App.jsx](../frontend/app/src/App.jsx) вкладывает `ThemeProvider → AuthProvider → BrowserRouter → Suspense → Routes`. Используется путь браузера, а не маршрутизация по хешу. Для прямого входа по вложенному адресу нужно отдавать оболочку приложения, не подменяя ею ответы API.
3. [RouteGuards.jsx](../frontend/app/src/auth/RouteGuards.jsx) определяет, можно ли монтировать содержимое страницы. `RequireGuest` обслуживает гостевые формы, `RequireUser` отделяет семейные страницы от панели, `RequireAdmin` проверяет конкретный путь по роли. Неизвестный маршрут ведёт на `/`.
4. Меню, покупки, настройки, семейная аналитика и все страницы панели загружаются через `lazy`. Надпись «Открываем раздел…» означает ожидание модуля. Загрузка данных, отсутствие записей и ошибка запроса обрабатываются уже внутри страницы.

### Гость, вход и восстановление

| Адрес | Реализация | Поведение |
|---|---|---|
| `/` | [EntryPage](../frontend/app/src/pages/EntryPage.jsx), [MealExample](../frontend/app/src/components/MealExample.jsx) | Гость видит старт. Фрагмент `#example` открывает учебную готовку без записи продуктов в семью. Если уже получено приглашение, гостю предлагают войти. |
| `/start` | [EntryPage](../frontend/app/src/pages/EntryPage.jsx), [entryExperiment.js](../frontend/app/src/lib/entryExperiment.js) | `?variant=plan` и `?variant=stock` выбирают разные стартовые сценарии. Вариант передаётся ссылке регистрации. На обычном корневом экране параметр сам по себе не включает эксперимент. |
| `/login` | [LoginPage](../frontend/app/src/pages/LoginPage.jsx), [AuthLayout](../frontend/app/src/components/AuthLayout.jsx) | Проверка заполнения полей, вход, ссылка на восстановление, предложение установки при поддержке браузером. Выбор следующего экрана не дублируется в форме. |
| `/register` | [RegisterPage](../frontend/app/src/pages/RegisterPage.jsx), [validation.js](../frontend/app/src/lib/validation.js) | Создание обычной учётной записи. Повтор пароля проверяется до отправки. Регистрация не означает вступления в приглашённую семью или согласия на пилот. |
| `/recover` | [AccountRecovery](../frontend/app/src/components/AccountRecovery.jsx) | Логин, ранее созданный одноразовый код и новый пароль с повтором. После успеха требуется новый вход. Выпуск кода с подтверждением текущего пароля доступен в настройках или профиле сотрудника. Поддержка пароль не назначает. |

[guestDestination](../frontend/app/src/auth/registration.js) сначала проверяет административный профиль, затем приглашение (`/settings#family`). Для обычной регистрации `plan` ведёт на `/shopping`, `stock` на `/`. Без варианта новый пользователь увидит `/settings#example`, если ещё не открывал пример в этой вкладке. После обычного входа без приглашения открывается `/`.

### Семейное приложение

[PantryDock](../frontend/app/src/components/PantryDock.jsx) содержит пять основных ссылок. [AppHeader](../frontend/app/src/components/AppHeader.jsx) добавляет настройки, напоминания, новости и обратную связь. Настройки не являются шестой вкладкой. [usePageFocus](../frontend/app/src/lib/usePageFocus.js) управляет заголовком и фокусом, а ссылка `#app-navigation` позволяет перейти к навигации с клавиатуры.

| Адрес и экран | Компоненты и точка изменения |
|---|---|
| `/`, [Сегодня](../frontend/app/src/pages/TodayPage.jsx) | [today.js](../frontend/app/src/lib/today.js) задаёт сводки и приоритеты, [MealDay](../frontend/app/src/components/MealDay.jsx) и [FamilyProgress](../frontend/app/src/components/FamilyProgress.jsx) показывают день и сводку семьи. Ссылки ведут к конкретным действиям, включая `/menu?ready=1#prepared-<id>`. |
| `/pantry`, [Кладовая](../frontend/app/src/pages/PantryPage.jsx) | [Фильтры](../frontend/app/src/lib/pantryFilters.js), [карточка](../frontend/app/src/components/ProductCard.jsx), [добавление и правка](../frontend/app/src/components/AddProductDialog.jsx), [история](../frontend/app/src/components/StockHistory.jsx). `?add=1` открывает форму после загрузки. Использование и списание, в том числе групповые, различаются. |
| `/menu`, [Меню](../frontend/app/src/pages/MealMenuPage.jsx) | [MealCalendar](../frontend/app/src/components/MealCalendar.jsx) открывает план готовки. `?catalog=1` выбирает [каталог блюд](../frontend/app/src/components/DishCatalog.jsx), `?stock=1` и `?week=1` открывают режимы [планировщика](../frontend/app/src/components/WeeklyPlanner.jsx). [Replenishment](../frontend/app/src/components/Replenishment.jsx) связывает потребности с покупками. |
| `/menu?ready=1`, «Что съесть» | [Leftovers](../frontend/app/src/components/Leftovers.jsx) заменяет календарь плана. Параметр `&add=1` открывает ввод готового блюда. Раскладка остатка по дням, участникам, порциям и сроку находится в [servings.js](../frontend/app/src/lib/servings.js). |
| `/shopping`, [Покупки](../frontend/app/src/pages/ShoppingPage.jsx) | [Добавление позиции](../frontend/app/src/components/AddPurchaseDialog.jsx), [дата закупки](../frontend/app/src/components/PlanPurchaseDialog.jsx), [ответственный](../frontend/app/src/components/PurchaseAssignee.jsx), [сверка факта](../frontend/app/src/components/CheckoutDialog.jsx). Скачивание [списка для продавца](../frontend/app/src/lib/delivery.js) не отправляет заказ. |
| `/forecast`, [Аналитика семьи](../frontend/app/src/pages/ForecastPage.jsx) | `?tab=dates` или неизвестное значение: сроки; `usage`: [потребление](../frontend/app/src/components/ConsumptionView.jsx); `predictions`: [прогноз](../frontend/app/src/components/PredictionsView.jsx); `insights`: [расходы](../frontend/app/src/components/InsightsView.jsx) и [месячный бюджет](../frontend/app/src/components/MonthlyBudget.jsx); `meals`: [блюда](../frontend/app/src/components/MealProgress.jsx). Старый `/analytics` перенаправляет на `/forecast`. |
| `/settings`, [Настройки](../frontend/app/src/pages/SettingsPage.jsx) | `#family`: [семья и приглашения](../frontend/app/src/components/FamilySettings.jsx); `#example`: пример; `#pilot-terms`: [условия и помощь](../frontend/app/src/components/PilotHelp.jsx). Здесь же тема, резервный код, напоминания, версия и выход. |

### Панель сотрудников

У панели собственная навигация. [AdminShell](../frontend/app/src/components/AdminShell.jsx) берёт перечень путей из [adminAccess.js](../frontend/app/src/auth/adminAccess.js), а [AdminHeader](../frontend/app/src/components/AdminHeader.jsx) показывает профиль, выход и выпуск резервного кода. В таблице указаны **дополнительные** роли: владелец `owner` видит все десять разделов.

| Маршрут | Дополнительная роль | Что меняют и проверяют |
|---|---|---|
| [/admin/overview](../frontend/app/src/pages/AdminOverviewPage.jsx) | Нет | Старт владельца. Счётчики открытых обращений, переходы в очередь и воронку, ручная сверка, состояние сервиса. Счётчики пересекаются, их нельзя суммировать. |
| [/admin/feedback](../frontend/app/src/pages/AdminFeedbackPage.jsx) | `support`, старт | [Фильтры и API](../frontend/app/src/lib/supportQueue.js), [карточка](../frontend/app/src/components/AdminFeedbackDialog.jsx), [форма и история](../frontend/app/src/components/SupportTicket.jsx). `?filter=overdue` открывает просроченные, `unanswered` без ответа, `unassigned` без ответственного, `urgent` срочные. Просмотр, ответ и решение независимы. |
| [/admin/pilot](../frontend/app/src/pages/AdminPilotPage.jsx) | `analyst`, старт | `wave`, `build`, `version` и `review=1` фильтруют воронку. [pilotReview.js](../frontend/app/src/lib/pilotReview.js) проверяет полноту данных, открытые окна и основания ручной сверки перед расчётом долей. |
| [/admin/analytics](../frontend/app/src/pages/AdminAnalyticsPage.jsx) | `analyst` | Активность за 7 и 30 суток, повтор за 30 суток. Повтор в разные даты не равен второму самостоятельному циклу N2. Отсутствие проверенных показателей не подменяют нулём. |
| [/admin/products](../frontend/app/src/pages/AdminProductsPage.jsx) | `editor`, старт | Общий справочник и [проверка синонимов](../frontend/app/src/lib/adminProducts.js). Изменение и отмена проходят через предварительный просмотр, это не работа с личным чеком семьи. |
| [/admin/dishes](../frontend/app/src/pages/AdminDishesPage.jsx) | `editor` | [Версии общего каталога](../frontend/app/src/lib/adminDishes.js): черновик, проверка, публикация. Состав, выход, порции, КБЖУ, фото и аллергены. Не редактор сохранённых семейных блюд. |
| [/admin/news](../frontend/app/src/pages/AdminNewsPage.jsx) | Нет | [Редактирование](../frontend/app/src/components/AdminNewsDialog.jsx), подтверждение удаления и [просмотры](../frontend/app/src/components/AdminNewsSeenDialog.jsx). Публичная новость отличается от личного ответа поддержки. |
| [/admin/health](../frontend/app/src/pages/AdminHealthPage.jsx) | `operator`, старт | Статусы проверок, копирования, восстановления, push и категории ошибок. Принятие уведомления провайдером не доказывает доставку. |
| [/admin/users](../frontend/app/src/pages/AdminUsersPage.jsx) | Нет | Поиск по логину и номеру. [Назначение и отзыв роли](../frontend/app/src/components/AdminUserRoleDialog.jsx) требуют причины и подтверждения. Нельзя менять собственную роль. |
| [/admin/audit](../frontend/app/src/pages/AdminAuditPage.jsx) | Нет | Русские названия операций и результата, идентификаторы сотрудника и объекта, причина, смена роли. Переходы по курсору `before_id`, по 30 записей. |

Первый разрешённый путь служит стартом и адресом возврата с недоступного раздела. Старый профиль с `is_admin` без известной роли не получает права владельца: клиент предлагает заново войти. Актуальные полномочия определяет [серверная проверка](../backend/app/admin_access.py), а не список ссылок. После изменения роли меню обновляют повторным входом. Уже открытое содержимое не удаляется с экрана удалённо.

Для аналитика сервер скрывает группы, где стартовало меньше пяти семей. Клиент не вычисляет недостающие строки из общих итогов. Границы интерпретации описаны в [результатах спринта](39_SPRINT_9_6.md) и [определениях показателей](40_ADMIN_METRICS.md).

## Сквозные сценарии и границы записи

- **Вступление в семью.** [AuthProvider](../frontend/app/src/auth/AuthProvider.jsx) до создания роутера извлекает код из `/settings#invite=...` и заменяет фрагмент на `#family`. Код остаётся в памяти. [Семейный API](../frontend/app/src/api/family.js) разделяет проверку приглашения и подтверждение вступления. Если код потерян после перезагрузки, надо снова открыть приглашение.
- **Готовое блюдо.** [ReadyMeals](../frontend/app/src/components/ReadyMeals.jsx) получает `/groups/{groupId}/meals/leftovers?include_today=true` и предоставляет данные через [useReadyMeals](../frontend/app/src/lib/useReadyMeals.js). Дату семьи по Москве перепроверяют каждую минуту. Повторная загрузка происходит при смене дня, группы, получении фокуса и событии изменения закупки, а не каждую минуту безусловно. Учебный пример использует [отдельное локальное состояние](../frontend/app/src/lib/mealExample.js).
- **Распознавание.** [ScanPanel](../frontend/app/src/components/ScanPanel.jsx) загружает [экран проверки](../frontend/app/src/components/RecognitionReview.jsx) для кладовой и сверки покупки. [RecognitionInput](../frontend/app/src/components/RecognitionInput.jsx) различает фото чека, QR, штрихкод, этикетку, внешний вид, срок, текст и голос. Режим внешнего вида зависит от `/recognition/status`. Кандидат не равен подтверждённой строке. [Голосовой ввод](../frontend/app/src/lib/voiceInput.js) запускается по действию пользователя; браузер может отправить речь своему сервису. Есть ручной ввод.
- **Пилот.** [PilotPanel](../frontend/app/src/components/PilotPanel.jsx) и [pilot.js](../frontend/app/src/lib/pilot.js) отделяют согласие, старт, подтверждение закупки и отзыв. Для отправки проверяются реальная активная группа, текущий профиль и допустимость действия. Просмотр страницы, прохождение примера или загрузка списка не подтверждают участие. [Текст условий](../frontend/app/src/content/pilot-terms.md) не заменяет проверки версии и контрольного значения в ответе сервера.
- **Обратная связь.** [FeedbackDialog](../frontend/app/src/components/FeedbackDialog.jsx) отправляет обращение пользователя. В [очереди поддержки](../backend/app/routers/admin_support.py) начальный срок равен 24 часам от создания, его можно изменить. Правка карточки отправляет `expected_version`, ответ идёт отдельным запросом и появляется в [личных новостях](../frontend/app/src/components/NewsDialog.jsx). При конфликте надо перечитать карточку, а не повторять запись вслепую.

## Состояние и хранение на устройстве

Данные экрана и состояние диалогов в основном находятся в компонентах и хуках React. Сессия, оформление и общий снимок готовых блюд передаются через контексты. Семейные записи сохраняет сервер. Локальная копия, черновик и подтверждённая запись имеют разный смысл.

| Где и под каким ключом | Содержимое и срок жизни |
|---|---|
| `localStorage`, `ai-fridge:session` | [sessionStore.js](../frontend/app/src/auth/sessionStore.js) сохраняет ответ входа, включая токен и группы. Для восстановления нужны `login` и `token`. Событие `storage` обновляет профиль в других вкладках. Выход удаляет сессию, но не выполняет общую очистку черновиков устройства. |
| `localStorage`, `active-family:<userId>` | [family.js](../frontend/app/src/lib/family.js) запоминает идентификатор и режим. При входе выбор применяется только к совпадающей группе из свежего ответа. Активная группа всегда первая в `user.groups`. |
| `localStorage`, `pd41:v1:<режим>:<пользователь>:<группа>:<вид>` | [formDraft.js](../frontend/app/src/lib/formDraft.js) формирует область хранения. Виды включают `meal`, `purchase`, `extra`, `favourites`, `import-corrections`, `checkout:<purchaseId>` и `list-sync-v1`. [Правки импорта](../frontend/app/src/lib/importReview.js) ограничены последними 150 выбранными записями. |
| Черновик сверки закупки | [checkoutDraft.js](../frontend/app/src/lib/checkoutDraft.js) сохраняет редактируемые поля и краткие метаданные импорта, не исходный файл или текст чека. При восстановлении сверяет строки с текущей закупкой. Изменённые позиции требуют повторной проверки. |
| `localStorage`, `pd34:<режим>:<пользователь>:<группа>` | [repeatReminder.js](../frontend/app/src/lib/repeatReminder.js) хранит напоминание о повторе через 7 или 14 дней от завершённой закупки. Это подсказка внутри приложения, не push. |
| `sessionStorage`, `pd95:guest-example` и `pd31:v1:<вариант>:<событие>` | Признак знакомства с примером и первая отметка `view`, `start` или `registered` по варианту в этой вкладке. Это не серверная статистика пилота. |
| `localStorage`, `ai-fridge-theme` | Предпочтение оформления для браузера, не для отдельной семьи. Если значение недоступно или неизвестно, применяется светлая тема. |

При смене пользователя или семьи ключ `ReadyMeals` меняется, поэтому состояние поддерева создаётся заново. У административного поддерева ключ состоит из ID и роли. При запрете хранилища не следует полагаться на сохранение сессии: [HTTP-клиент](../frontend/app/src/api/client.js) перечитывает токен перед запросом. Не очищайте данные браузера при разборе сбоя до оценки неотправленных правок.

### Как синхронизируются покупки

1. [useListSync](../frontend/app/src/lib/useListSync.js) читает локальную копию только для совпадающих пользователя и группы. Затем запрашивает `/groups/{groupId}/purchase/sync`, версии списка и справочники. Повторно сверяет `actor_id`, `group_id` и текущий профиль до сохранения снимка.
2. Видимая вкладка ожидает изменения через повторяемый GET `purchase/watch`. Есть независимая сверка каждые 8 секунд, при возврате к вкладке, фокусе и восстановлении сети. [purchaseEvents.js](../frontend/app/src/lib/purchaseEvents.js) рассылает `ai-fridge:purchase-changed` внутри окна. Событие `storage` перечитывает очередь соседней вкладки, но не заменяет сверку с сервером.
3. Ручные операции `add`, `revise`, `remove` получают `operation_id` и отдельный ключ `<область>:op:<operation_id>`. Если запись на устройство не получилась, правка не считается принятой. При наличии сети и пустой предыдущей очереди новую операцию сразу отправляют в `POST purchase/manual`.
4. Если осталась очередь, пользователь сверяет её со снимком и нажимает «Синхронизировать» в [ListSyncPanel](../frontend/app/src/components/ListSyncPanel.jsx). Само возвращение сети обновляет снимок, но не подтверждает очередь. [deliver](../frontend/app/src/lib/listSync.js) отправляет операции последовательно и удаляет запись только после ответа с `purchase_id`. Первая подтверждённая операция открытия связывает следующие добавления с номером созданной закупки.
5. При `409` очередь останавливается. Надо проверить актуальную строку, убрать устаревшую локальную операцию и при необходимости внести правку заново. Удаление из очереди не отменяет уже выполненное на сервере. При `401` или `403` во время загрузки снимок сбрасывается. В отсутствие сети, во время отправки или при непустой очереди страница блокирует согласование и ряд действий с закупкой.

Очередь не является общим механизмом автономной работы. Подтверждение покупки, операции с ролями и другие записи нельзя считать выполненными только потому, что интерфейс открылся без сети.

## Запросы, ошибки и диагностика

[request в client.js](../frontend/app/src/api/client.js) добавляет `Authorization: Bearer` при наличии токена. Для `body` сериализует JSON, а при передаче `form` границу multipart определяет браузер. Ответ `204` преобразуется в `null`. При ошибке читается `detail` или первое сообщение валидации, объект ошибки содержит HTTP-статус.

| Симптом | Проверка и ожидаемая реакция |
|---|---|
| Страница открылась, данных нет | Различать загрузку, пустой ответ и отказ. [PageState](../frontend/app/src/components/PageState.jsx) поддерживает повтор запроса; страницы также используют собственные состояния и [уведомления](../frontend/app/src/lib/useToast.js). Проверить активную группу и путь API. |
| Сетевая ошибка или `502/503/504` | Для GET через `request` предусмотрено до трёх попыток с паузами 300 и 600 мс, если запрос не отменён. Записи автоматически не повторяются. При смене экрана учитывать `AbortSignal` и не применять запоздалый результат. |
| `401`, `403`, `409` | `401` с токеном вызывает обработчик истечения сессии. `403` не даёт разрешения и не превращается автоматически в выход. `409` требует проверки текущей версии объекта. Частные вызовы `fetch`, например push и скачивание вложения, проверять отдельно. |
| Необработанная ошибка | [errorMonitor.js](../frontend/app/src/lib/errorMonitor.js) различает `runtime`, `rejection` и `render`. Для каждого кода не чаще раза в минуту отправляет `POST /api/monitor/frontend` с `X-PD-Error`, без тела, учётных данных, реферера и стека. Повторной отправки и накопления нет. Это сигнал о категории, а не журнал действий сотрудников. |

## Тема, адаптивность и PWA

[ThemeProvider](../frontend/app/src/theme/ThemeProvider.jsx) и [themeStore.js](../frontend/app/src/theme/themeStore.js) поддерживают `light`, `dark` и `system`. При выборе системной схемы приложение слушает `prefers-color-scheme`. На документе меняются `data-theme`, `colorScheme` и метатеги. Базовые переменные цветов, размеров и фокуса находятся в [index.css](../frontend/app/src/index.css). Семейная навигация переходит в боковую панель от 1024 px в [pantry.css](../frontend/app/src/styles/pantry.css), административная от 840 px в [admin.css](../frontend/app/src/styles/admin.css). Общие стили окон находятся в [dialog.css](../frontend/app/src/styles/dialog.css).

[Плагин PWA](../frontend/app/vite.config.js) генерирует манифест и service worker в режиме `autoUpdate`. У манифеста `start_url` и `scope` равны `/`, режим `standalone`, имя для установки сохраняет обозначение `AI-Fridge`. [Кнопка установки](../frontend/app/src/components/InstallButton.jsx) появляется на входе только после `beforeinstallprompt`. Отсутствие кнопки само по себе не означает поломку приложения.

- **Кеш оболочки.** Workbox включает JS, CSS, HTML, SVG, PNG, ICO и webmanifest, удаляет устаревшие кеши. Навигационный возврат к `index.html` исключает `/api/`. В этом списке нет WebP, а общего кеширования ответов API конфигурация не задаёт.
- **Подписка.** [PreparedPush](../frontend/app/src/components/PreparedPush.jsx) доступен в настройках реальной группы. [preparedPush.js](../frontend/app/src/lib/preparedPush.js) проверяет защищённый контекст, возможности браузера, активный worker, профиль и состояние подписки. Привязка лежит в Cache Storage `pd-prepared-push-v1` по ключу `/.prepared-binding`. При смене профиля клиент пытается отключить прежнюю привязку, не блокируя выход при сетевом сбое.
- **Получение.** [prepared-push.js](../frontend/app/public/prepared-push.js) подключается через `importScripts`. Обработчик проверяет тег `prepared-expiry` и привязку, показывает общее напоминание без названия блюда. Нажатие с актуальной привязкой открывает только `/menu?ready=1`, не произвольный адрес из сообщения. Отдельный протокол: [проверка push](30_PUSH.md).

## Где менять и чем проверять

| Задача | Файлы и контроль |
|---|---|
| Новый семейный экран | Добавить маршрут и защиту в `App.jsx`, заголовок в `AppHeader`, видимую ссылку в `PantryDock` или на странице сценария. Проверить прямой вход, отсутствие семьи, смену профиля, клавиатуру и возврат фокуса. |
| Новый раздел панели | Согласовать `App.jsx`, `adminAccess.js`, карту `sections` в `AdminShell`, подписи в `AdminAuditPage` и серверные политики. Проверить вход каждой роли и прямой переход по закрытому пути в [adminAccess.test.mjs](../frontend/app/tests/adminAccess.test.mjs). |
| Изменение формата данных | Проверить запись, чтение и несовместимый старый формат, включая [черновики](../frontend/app/tests/formDraft.test.mjs), [сверку покупок](../frontend/app/tests/checkoutDraft.test.mjs), [очередь](../frontend/app/tests/listSync.test.mjs) и [ошибки HTTP](../frontend/app/tests/request.test.mjs). Не переиспользовать ключ другой семьи. |
| Изменение темы, установки или напоминаний | Проверить [тему](../frontend/app/tests/theme.test.mjs), [подписки](../frontend/app/tests/preparedPush.test.mjs), [мониторинг](../frontend/app/tests/errorMonitor.test.mjs) и реальные состояния браузерных разрешений. Номер интерфейса [appVersion.js](../frontend/app/src/lib/appVersion.js) берётся из `package.json`, он не равен номеру спринта или идентификатору сборки пилота. |

Команды из `frontend/app` в Bash, после установки зависимостей:

```bash
npm run lint
node --test --test-concurrency=1 tests/*.mjs
node --test --test-concurrency=1 tests/{guest,entry,registration,adminAccess,supportQueue}.test.mjs
npm run build
npm run preview -- --host 127.0.0.1
```

[package.json](../frontend/app/package.json) не определяет `npm test`. Полный шаблон `tests/*.mjs` охватывает также [today.mjs](../frontend/app/tests/today.mjs) и [mealProgress.mjs](../frontend/app/tests/mealProgress.mjs). Перед сборкой [clean-dist.mjs](../frontend/app/scripts/clean-dist.mjs) удаляет содержимое `dist/`, поэтому используйте отдельную копию, если там нужно сохранить артефакты. `preview` служит для локальной проверки собранной версии, не для публикации.

Для ручной проверки используйте две тестовые семьи и отдельные профили сотрудников. Пройдите гостевой пример, смену семьи, потерю связи при ручной правке, конфликт после возвращения сети, прямую ссылку на недоступный раздел и повторный вход. Проверьте узкий экран, светлую и тёмную темы, управление клавиатурой, обновление установленного приложения и отсутствие данных прежнего профиля. Тесты логики и серверный рендер компонентов не заменяют [приёмку на устройствах](35_DEVICE_ACCEPTANCE.md).
