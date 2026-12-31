# RC-06. Проверка шести служб Docker и повторного зачисления чека

31.12.2026, ветка `add-ml-CV`. **Пройдено: 6 из 6 служб**, PostgreSQL на ревизии `0053`, код возврата теста 0. Проверяли приложение из коммита `028f1c891881271765fd0f4cc03b304c9f37f99f`, а не всю последующую ветку RC. Отдельный [тест](../backend/tools/check_rc1_docker.py) из `39ef786a7b6b4122c9249c2c80318586bc96ebf8` запускался снаружи контейнеров. Содержимое проверенного файла сверено перед коммитом.

## Что проверили

| Проверка | Наблюдение |
|---|---|
| Запуск | WSL, Windows Docker Desktop через `docker.exe`, Linux Engine 29.10.2, Compose v5.8.1. PostgreSQL, backend, frontend, Caddy, ML, OCR в состоянии running. Наружу опубликован только Caddy: в итоговом прогоне `127.0.0.1:51991`. |
| Доступность | Получены HTML с корневым элементом приложения и успешный ответ `/api/health`. В новой БД до регистрации: `0053`, 0 пользователей, 0 импортов. Регистрация синтетической семьи вернула 201. |
| Модели | Backend получил от ML пустую классификацию для синтетических полос, а от второго OCR по Unix-сокету непустой текст. Это отдельные проверки доступности. Они не означают, что именно второй движок сформировал окончательный ответ. |
| Фото без QR | [Наклонённый на 4° малоконтрастный JPEG](../backend/tests/test_receipt_photo_98.py) через multipart: молоко 1800 мл за 179,80 ₽, рис 0,3 кг за 42 ₽, итог 221,80 ₽. До подтверждения товары и история пусты. |
| Зачисление | `POST /products/import` с `receipt: true`: две позиции, одна операция истории с двумя строками. Повтор с тем же ключом вернул `replayed: true`, остатки прежние. Пути операций здесь относительны к `/api/groups/{group_id}`. |
| Отмена | После `POST /stock-actions/{id}/undo` повтор отмены получил 409. Тот же JPEG дал тот же ключ. Обычный импорт вернул 409 с кодом `receipt_undone` и идентификатором отменённой операции. Ошибочный `restore_action_id` также получил 409. Остатки пусты. |
| Два одновременных подтверждения | Для верного `restore_action_id` один ответ с `replayed: false`, второй с `replayed: true`. Ровно две позиции, в истории одна отменённая и одна активная операция. |
| Следующая отмена | Устаревший идентификатор получил 409 без изменения запасов. Последний подтвердил зачисление. SQL-проверка: одна строка `pantry_import`; её [receipt_action_id](../backend/alembic/versions/0053_receipt_action.py) указывает на последнее активное движение той же семьи. |

## Изоляция и воспроизведение

Выполнять **только на новом одноразовом проекте**. Тест создаёт учётную запись, товары и историю, не принимает адрес сервера или данные входа. Он не очищает базу для повторного запуска. Нужны Python 3.12 с зависимостями backend, Pillow, шрифт DejaVu Sans Mono, Docker и локальные проверенные веса [MobileNet](51_ML_SERVICE.md) и [RapidOCR](62_HYBRID_OCR.md).

1. Из корня репозитория подготовить снимок приложения и отдельно взять тест. Пути настроек и временного входа исключены до упаковки. Генерировать одноразовые параметры только в тестовой оболочке, без трассировки команд.

```bash
set -euo pipefail
work=$(mktemp -d /tmp/pdrc1-XXXXXXXX)
project=pdrc1-$(openssl rand -hex 8)
git archive 028f1c891881271765fd0f4cc03b304c9f37f99f \
  backend frontend/app frontend/Dockerfile frontend/.dockerignore frontend/nginx.conf \
  caddy/Caddyfile docker-compose.yml docker-compose.ml.yaml docker-compose.ocr.yaml \
  ':(exclude).env*' ':(exclude)**/.env*' ':(exclude)**/.tmp-login.json' | tar xf - -C "$work"
git archive 39ef786a7b6b4122c9249c2c80318586bc96ebf8 backend/tools/check_rc1_docker.py \
  | tar xf - -C "$work"
cd "$work"
```

2. Использовать по порядку [основной Compose](../docker-compose.yml), [ML](../docker-compose.ml.yaml), [OCR](../docker-compose.ocr.yaml), [изоляцию smoke](../backend/tools/compose-smoke.yaml). Это не профиль `all` из `compose-smoke.sh`: здесь нет Whisper, планировщика или H1. Задать случайные одноразовые `POSTGRES_PASSWORD` и `JWT_SECRET`, `POSTGRES_BIND_ADDR=127.0.0.1`, `DOMAIN=:80`, пути `PD_ML_MODEL_PATH` и `PD_OCR_MODELS`. Не читать локальные env-файлы. Не разрешать внешние сети или тома проекта. Только Caddy подключён дополнительно к сети для публикации на loopback; PostgreSQL без публикации, OCR с `network_mode: none`. Все политики перезапуска выключены.
3. Добавить метку `org.produktydoma.rc1` со значением переменной `project` ко всем шести сервисам и тому `postgres_data`. Имя проекта передавать через `-p "$project"`. У БД допускается только новый том `<project>_postgres_data`, не привязка каталога. Флаги `PILOT_ENABLED`, `PILOT_LIVE_APPROVED`, `PUSH_ENABLED` и `PUSH_SEND_ENABLED` должны равняться строке `false`, `PD_HYBRID_OCR` равен `1`.
4. В проверенном варианте WSL контексты сборки передавались через `tar -C <контекст> -cf - . | docker.exe --context desktop-linux build -f <Dockerfile> -t <отдельный-тег> -`. Backend и frontend собраны из снимка, ML из `backend/ML.Dockerfile`. В одноразовые производные образы скопированы Caddyfile, проверенный MobileNet, два файла RapidOCR и актуальный `ocr_service.py`. Для OCR использовался локальный образ `pd910-ocr:local` как основа, **не** чистая установка его зависимостей. Исходный тег не перезаписывался.
5. Базовую конфигурацию свели через `docker compose --env-file /dev/null ... config --format json`. В памяти заменили секции сборки и bind-монтирования образами из п. 4, сохранили именованные тома, в том числе общий сокет. Не печатать конфигурацию: в ней есть параметры временного окружения. Подать её через stdin в `docker.exe --context desktop-linux compose --env-file NUL -p "$project" -f - up -d --no-build --pull never --wait --wait-timeout 215`.
6. Запустить один раз не позднее 30 минут после создания тома:

```bash
python3 -B backend/tools/check_rc1_docker.py --desktop --project "$project"
```

Тест сам определяет порт Caddy, не использует HTTP-прокси или перенаправления. Вариант без `--desktop` рассчитан на локальный контекст Docker `default`; в этом прогоне использован только `desktop-linux`. При первой отладке тест ошибочно ожидал 200 при регистрации вместо 201. Стенд с созданной учётной записью удалили, а не переиспользовали. Итоговая версия повторно отклонила уже использованный проект до новой регистрации. На синтетических метаданных отдельно проверен отказ при неверном адресе, монтировании, метке или возрасте тома, флагах и ревизии.

## Отдельная чистая сборка OCR release

31.12.2026 после проверки шести служб отдельно собран [OCR.Dockerfile](../backend/OCR.Dockerfile), цель `release`, с `--no-cache`. Исходный срез `d9c82f5597489b161333b259ec9c912b785e03e7`; три входных файла не изменились относительно `028f1c8`. Через stdin переданы только Dockerfile, [код сервиса](../backend/ocr_service.py) и [список зависимостей](../backend/requirements-ocr.txt). Сборка установила пакеты через pip из сети, без ранее собранного образа OCR, локального каталога пакетов или пользовательских весов. Цель `offline` не понадобилась.

Сборка завершилась с кодом 0. Встроенный и повторный `python -m pip check` вывели `No broken requirements found.`. В готовом образе без сети и с корневой файловой системой только для чтения проверены Python 3.12.16, UID 65532, совпадение всех 9 прямых зависимостей с закреплёнными версиями и импорт `cv2`, `onnxruntime`, `rapidocr`, `PIL`. Каталог `/models` пуст, в установленном пакете RapidOCR нет файлов `.onnx`. Одноразовые контейнеры, собственный тег и временный каталог удалены. Это проверка упаковки, а не повторный запуск распознавания или всего стенда на новом образе.

Воспроизведение сборки и проверки зависимостей из корня репозитория в WSL:

```bash
set -euo pipefail
tag="pdrc1-ocr-$(openssl rand -hex 8):release"
docker_cli=(docker.exe --context desktop-linux)
git archive d9c82f5597489b161333b259ec9c912b785e03e7:backend \
  OCR.Dockerfile ocr_service.py requirements-ocr.txt | \
  "${docker_cli[@]}" build --no-cache --target release -f OCR.Dockerfile -t "$tag" -
trap '"${docker_cli[@]}" image rm "$tag"' EXIT
run=("${docker_cli[@]}" run --rm --pull never --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=64m,mode=1777 "$tag")
"${run[@]}" python -m pip check
"${run[@]}" python -B -c 'from importlib.metadata import version
from pathlib import Path
import os, cv2, onnxruntime, rapidocr, PIL
pins = [s.split("==") for s in Path("requirements-ocr.txt").read_text().splitlines() if s and not s.startswith("#")]
assert len(pins) == 9 and all(version(name) == want for name, want in pins)
assert os.getuid() == 65532 and not any(Path("/models").iterdir())
assert not any(Path(rapidocr.__file__).parent.rglob("*.onnx"))'
```

## Очистка и ограничения

После каждого запуска с той же конфигурацией и именем проекта выполнялся `down --timeout 25 -v`. Проверка по метке каждого из трёх временных проектов показала 0 контейнеров, 0 сетей и 0 томов. Удалены шесть собственных тегов образов и временный каталог с копиями моделей. Общий кеш Docker и чужие образы не чистили.

Это локальная проверка HTTP, контейнеров и транзакций на чистой схеме. Она не проверяет обновление существующей рабочей БД, качество OCR на реальных чеках, интерфейс в браузере, TLS или готовность к публикации. Пилот, push, рабочие данные и H1 не использовались.
