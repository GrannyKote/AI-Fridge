"""Автономная тестовая страница распознавания, без зависимостей от AI-Fridge."""

import json
import os
import shutil
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from flask import Flask, abort, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

import store

ROOT = Path(__file__).resolve().parent


def suffix(data: bytes, source: str) -> str:
    """Определить путь декодирования по содержимому, а не имени загрузки.

    Examples:
        >>> suffix(b'%PDF-1.7', 'file')
        '.pdf'
    """
    if source not in ("photo", "file", "voice", "label", "barcode") or not data:
        abort(400, "Выберите файл и способ ввода")
    if source == "voice":
        return ".audio"  # PyAV определяет контейнер по содержимому.
    if data.startswith(b"%PDF-") and source == "file":
        return ".pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    abort(415, "Нужны JPEG, PNG, WebP или PDF (для загрузки чека)")


def create_app(db_path: Path | None = None):
    """Создать локальное приложение и подготовить журнал, не загружая модели.

    Args:
        db_path: SQLite-файл; по умолчанию `data/reviews.sqlite3` рядом с модулем.

    Returns:
        Flask-приложение с тестовой страницей и JSON-интерфейсом разметки.
    """
    app = Flask(__name__, static_folder=None)
    app.config.update(MAX_CONTENT_LENGTH=16 * 1024 * 1024,
                      TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"])
    app.json.ensure_ascii = False
    path = db_path or ROOT / "data/reviews.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    inbox = path.parent / "inbox"
    bounds = path.parent / "bounds"
    inbox.mkdir(exist_ok=True)
    bounds.mkdir(exist_ok=True)
    with store.connection(path, write=True) as db:
        db.executescript(store.SCHEMA)
    engine_lock = Lock()

    def original(draft_id: int) -> Path | None:
        """Найти сохранённый исходный файл чека этого разбора."""
        matches = [item for item in inbox.glob(f"{draft_id}.*") if item.is_file()]
        return matches[0] if matches else None

    def kept_dir(draft_id: int) -> Path:
        """Папка набора для обучения границ: исходник и выровненный кадр."""
        return bounds / str(draft_id)

    def with_keep(draft: dict) -> dict:
        """Дополнить черновик признаками исходника и копии для границ."""
        return dict(draft, has_original=original(draft["id"]) is not None,
                    kept_for_bounds=kept_dir(draft["id"]).joinpath("card.json").is_file())

    @app.before_request
    def same_origin():
        """Принимать изменения только со своей страницы или от локального клиента."""
        origin = request.headers.get("Origin")
        if request.method != "GET" and origin and origin != request.host_url.rstrip("/"):
            abort(403, "Источник запроса не совпадает с адресом тестовой страницы")

    @app.errorhandler(HTTPException)
    def as_json(error):
        """Вернуть причину ошибки клиенту, не подменяя её успешным ответом."""
        return jsonify(error=error.description), error.code

    @app.errorhandler(KeyError)
    def missing(error):
        """Сообщить, что сохранённый разбор отсутствует."""
        return jsonify(error=str(error.args[0])), 404

    @app.get("/")
    def index():
        """Открыть страницу тестирования ML."""
        response = send_from_directory(ROOT, "index.html")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/recipe-text")
    def recipe_text():
        from recognize import _ocr
        from prepare import _gray
        data = request.get_data()
        with NamedTemporaryFile(dir=path.parent, suffix=suffix(data, "photo")) as tmp:
            tmp.write(data)
            tmp.flush()
            try:
                with engine_lock:
                    rows = _ocr(_gray(Path(tmp.name)))
            except (ValueError, OSError):
                abort(422, "Не удалось прочитать фото рецепта")
            except Exception:
                abort(503, "OCR недоступен. Введите ингредиенты вручную")
        return {"text": "\n".join(text for text, _ in rows)}

    @app.get("/api/drafts")
    def drafts():
        """Перечислить доступные разборы от нового к старому."""
        with store.connection(path) as db:
            return [dict(r, confirmed=bool(r["confirmed"])) for r in db.execute(
                "SELECT id,source,confirmed FROM draft ORDER BY id DESC")]

    @app.post("/api/drafts")
    def upload():
        """Распознать загрузку и записать весь черновик одной транзакцией."""
        from recognize import MATCHER_VERSION, recognize

        source = request.args.get("source", "")
        data = request.get_data()
        ext = suffix(data, source)
        with NamedTemporaryFile(dir=path.parent, suffix=ext) as tmp:
            tmp.write(data)
            tmp.flush()
            try:
                # CPU-движки инициализируются единожды; очередь не блокирует правки.
                with engine_lock:
                    version, lines = recognize(Path(tmp.name), source)
            except ImportError:
                abort(503, "Не установлены ML-зависимости. См. инструкцию запуска.")
            except (ValueError, EOFError) as error:
                abort(422, f"Не удалось прочитать файл: {error}")
            except Exception as error:
                app.logger.exception("Ошибка движка %s", source)
                abort(503, "Не удалось выполнить распознавание. Проверьте файл, веса и журнал запуска.")
            with store.connection(path, write=True) as db:
                if source == "barcode":
                    for line in lines:
                        known = db.execute("""SELECT l.final_name FROM line l JOIN draft d ON d.id=l.draft_id
                            WHERE l.method='barcode' AND l.raw_text=? AND d.confirmed AND l.selected
                            AND NOT l.deleted ORDER BY l.id DESC LIMIT 1""", (line["raw_text"],)).fetchone()
                        if known:
                            line["proposed_name"] = known[0]
                draft_id = store.create_draft(db, source, version, MATCHER_VERSION, lines)
                if source in ("file", "photo"):
                    shutil.copyfile(tmp.name, inbox / f"{draft_id}{ext}")
                payload = with_keep(store.detail(db, draft_id))
                return payload, 201

    @app.get("/api/drafts/<int:draft_id>")
    def get_draft(draft_id):
        """Открыть сохранённый черновик по стабильному ID."""
        with store.connection(path) as db:
            return with_keep(store.detail(db, draft_id))

    def check_open(db, draft_id):
        """Отклонить правку отсутствующего либо уже подтверждённого разбора."""
        row = db.execute("SELECT confirmed FROM draft WHERE id=?", (draft_id,)).fetchone()
        if not row:
            abort(404, "Разбор не найден")
        if row["confirmed"]:
            abort(409, "Разбор уже подтверждён")

    def fields(*allowed):
        """Проверить поля JSON перед сохранением; оценку распознавания менять нельзя."""
        body = request.get_json()
        if not isinstance(body, dict) or not body or set(body).difference(allowed):
            abort(400, "Некорректные поля правки")
        if "final_name" in body and not isinstance(body["final_name"], str):
            abort(400, "Название должно быть текстом")
        if "final_name" in body:
            body["final_name"] = body["final_name"].strip()
        if "selected" in body and type(body["selected"]) is not bool:
            abort(400, "Ожидается признак выбора строки")
        if "deleted" in body and body["deleted"] is not True:
            abort(400, "Для удаления передайте deleted: true")
        return body

    @app.patch("/api/drafts/<int:draft_id>/lines/<int:line_id>")
    def edit(draft_id, line_id):
        """Сохранить правку на месте; удалённая строка не может воскреснуть."""
        patch = fields("final_name", "selected", "deleted", "amount")
        with store.connection(path, write=True) as db:
            check_open(db, draft_id)
            row = db.execute("SELECT deleted FROM line WHERE draft_id=? AND id=?",
                             (draft_id, line_id)).fetchone()
            if not row or (row["deleted"] and patch != {"deleted": True}):
                abort(404, "Активная строка не найдена")
            if "amount" in patch:
                amount = patch.pop("amount")
                if not isinstance(amount, dict) or set(amount) != {"quantity", "unit", "price"}:
                    abort(400, "Проверьте поля количества и цены")
                qty, unit, price = amount["quantity"], amount["unit"], amount["price"]
                if unit not in (None, "г", "кг", "л", "мл", "шт", "бут", "уп"):
                    abort(400, "Неизвестная единица")
                if qty is not None and (type(qty) not in (int, float) or not 0 < qty <= 1e9):
                    abort(400, "Проверьте количество")
                if price is not None and (type(price) not in (int, float) or not 0 <= price <= 1e9):
                    abort(400, "Проверьте цену")
                db.execute("INSERT OR REPLACE INTO corrected_amount VALUES (?,?,?,?)",
                           (line_id, qty, unit, price))
            for key, value in patch.items():  # ключи проверены в fields()
                db.execute(f"UPDATE line SET {key}=? WHERE draft_id=? AND id=?",
                           (value, draft_id, line_id))
        return {"ok": True}

    @app.post("/api/drafts/<int:draft_id>/lines")
    def add_line(draft_id):
        """Добавить ручную позицию, не приписывая ей оценки модели."""
        name = fields("final_name")["final_name"].strip()
        if not name:
            abort(400, "Введите название продукта")
        with store.connection(path, write=True) as db:
            check_open(db, draft_id)
            db.execute("""INSERT INTO line (draft_id,method,raw_text,final_name,selected)
                          VALUES (?,'manual','',?,1)""", (draft_id, name))
            return store.detail(db, draft_id), 201

    @app.post("/api/drafts/<int:draft_id>/confirm")
    def confirm(draft_id):
        """Зафиксировать выбор; повторный запрос возвращает тот же список."""
        with store.connection(path, write=True) as db:
            draft = store.detail(db, draft_id)
            chosen = [r for r in draft["lines"] if r["selected"]]
            if any(not r["final_name"].strip() for r in chosen):
                abort(422, "Впишите название или снимите галочку у пустой строки")
            db.execute("UPDATE draft SET confirmed=1 WHERE id=?", (draft_id,))
            if not chosen:
                return {"items": []}
            db.execute("INSERT OR IGNORE INTO receipt_export VALUES (?, ?)", (draft_id, uuid4().hex))
            key = db.execute("SELECT operation_id FROM receipt_export WHERE draft_id=?", (draft_id,)).fetchone()[0]
            return {"operation_id":"receipt_" + key, "source":draft["source"],
                    "items": [dict(line_id=r["id"], name=r["final_name"].strip(),
                                   quantity=r["quantity"], unit=r["unit"], price=r["price"])
                              for r in chosen]}

    @app.post("/api/drafts/<int:draft_id>/bounds")
    def keep_bounds(draft_id):
        """Скопировать исходный чек и выровненный кадр в набор для обучения границ."""
        with store.connection(path) as db:
            draft = store.detail(db, draft_id)
        source_file = original(draft_id)
        if source_file is None:
            abort(422, "Для голоса и уже удалённого файла сохранять нечего")
        folder = kept_dir(draft_id)
        folder.mkdir(exist_ok=True)
        shutil.copyfile(source_file, folder / f"original{source_file.suffix}")
        card = {
            "draft_id": draft_id,
            "source": draft["source"],
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "prepared": None,
        }
        if source_file.suffix.lower() != ".pdf":
            from prepare import frame

            import cv2

            prepared = folder / "prepared.png"
            cv2.imwrite(str(prepared), frame(source_file))
            card["prepared"] = prepared.name
        (folder / "card.json").write_text(json.dumps(card, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
        return card, 201

    @app.get("/api/bounds")
    def list_bounds():
        """Перечислить чеки, отложенные для обучения границ."""
        cards = []
        for folder in sorted(bounds.iterdir(), key=lambda item: item.name):
            card = folder / "card.json"
            if card.is_file():
                cards.append(json.loads(card.read_text(encoding="utf-8")))
        return cards

    @app.get("/api/feedback")
    def export():
        """Отдать размеченные примеры и удаления с первоначальными оценками."""
        with store.connection(path) as db:
            return store.feedback(db)

    return app


if __name__ == "__main__":
    os.environ.setdefault("OMP_NUM_THREADS", "4")
    create_app().run(host="127.0.0.1", port=8765)
