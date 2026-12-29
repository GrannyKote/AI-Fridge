# Локальная русская диктовка

Сервис выключен в основном Compose. Распознавание даёт только черновик: сверяйте названия и количества перед подтверждением. Не подменяйте отказ облачным распознаванием. Запись не сохраняется в приложении, не отправляется в облако и не попадает в БД. Отдельный процесс получает только аудиобайты и MIME, без имени файла, cookie и группы.

## Подготовка

На стенде уже есть кэш `ml/receipts/.cache/huggingface/hub/models--Systran--faster-whisper-small`. Монтируется только этот каталог целиком, поскольку файлы в snapshots ссылаются на blobs. Нужны права чтения для UID 65534. При переносе можно скопировать с разыменованием ссылок четыре файла ревизии в отдельный каталог вне Git или заранее получить их на машине подготовки:

```sh
export WHISPER_MODEL_DIR=/opt/pd-whisper-small
hf download Systran/faster-whisper-small config.json model.bin tokenizer.json vocabulary.txt \
  --revision 536b0662742c02347bc0e980a01041f333bce120 --local-dir "$WHISPER_MODEL_DIR"
```

Для стандартного кэша не задавайте `WHISPER_MODEL_DIR`. Веса монтируются только для чтения; при несовпадении SHA-256 запуск прерывается. В контейнере нет скачивания модели, опубликованных портов и внешней сети. Сборка образа требует доступа к репозиториям пакетов.

## Запуск из корня

```sh
docker compose -f docker-compose.yml -f docker-compose.whisper.yaml build whisper backend
docker compose -f docker-compose.yml -f docker-compose.whisper.yaml up -d whisper backend
docker compose -f docker-compose.yml -f docker-compose.whisper.yaml ps whisper
```

Только дополнение включает `PD_WHISPER_ENABLED=1` у backend. API стартует независимо от готовности модели. Для отключения остановите whisper с обоими файлами Compose и пересоздайте backend с одним основным файлом.

## Контракт и ограничения

- Оба маршрута доступны только участнику группы. `GET /api/groups/{group_id}/speech/status` возвращает `{"available":true}` либо `{"available":false}`. Проверка не требует аудио.
- `POST /api/groups/{group_id}/speech`: multipart с единственным файлом `file`, ответ `{"text":"..."}`. Файл до 960 КиБ, форма до 1 МиБ, 0,25–12 секунд, 8–48 кГц, 1–2 канала. WebM/Ogg Opus, Ogg Vorbis, MP4 AAC или WAV PCM. Рекомендуется WebM Opus до 10 секунд.
- На прокси настройте `client_max_body_size 1m`, `client_body_buffer_size 1m`, `proxy_request_buffering off` и таймаут чтения 30 секунд. Не журналируйте тело запроса или ответа.
- CPU int8, два потока, один запрос одновременно. Чтение формы до 8 секунд, ожидание распознавания в воркере 16 секунд, вызова из API до 20 секунд. После таймаута нативный расчёт может завершиться позже, слот остаётся занят до его окончания.
- 413: размер или длительность; 415: формат; 422: некорректная форма, тишина или нет фразы; 429: занято; 503: выключено или недоступно; 504: таймаут. Предлагать ручной ввод.

## Проверка без микрофона и БД

Запускайте из /tmp с абсолютным `ROOT` на репозиторий. Без `TEST_WHISPER_MODEL_DIR` достаточно окружения API с TestClient; с ним нужны также пакеты воркера и espeakng-loader для синтеза русской фразы в памяти. Это проверка работоспособности, не оценка точности.

```sh
cd /tmp
PYTHONPATH="$ROOT/backend:$ROOT/backend/.venv/lib/python3.12/site-packages:$ROOT/ml/receipts/.venv/lib/python3.12/site-packages" \
TEST_WHISPER_MODEL_DIR="$ROOT/ml/receipts/.cache/huggingface/hub/models--Systran--faster-whisper-small" \
HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 python3 -B "$ROOT/backend/tests/test_speech.py" -v
```
