"""Локальный журнал ML. Предсказание неизменно, решение проверяющего — отдельно."""

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS draft (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, recognizer TEXT NOT NULL,
    matcher TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS line (
    id INTEGER PRIMARY KEY, draft_id INTEGER NOT NULL REFERENCES draft(id),
    method TEXT NOT NULL, raw_text TEXT NOT NULL, proposed_name TEXT,
    read_score REAL, match_score REAL, quantity REAL, unit TEXT, price REAL,
    final_name TEXT NOT NULL, selected INTEGER NOT NULL, deleted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS line_draft ON line(draft_id);
CREATE TABLE IF NOT EXISTS corrected_amount (
    line_id INTEGER PRIMARY KEY REFERENCES line(id), quantity REAL, unit TEXT, price REAL
);
CREATE TABLE IF NOT EXISTS receipt_export (
    draft_id INTEGER PRIMARY KEY REFERENCES draft(id), operation_id TEXT NOT NULL UNIQUE
);
"""


@contextmanager
def connection(path: Path, *, write=False):
    """Открыть короткую транзакцию; при ошибке откатить все её изменения.

    Args:
        path: Путь к собственной SQLite-базе модуля.
        write: Захватить блокировку записи до проверки состояния черновика.

    Yields:
        Соединение со строками, доступными по именам полей.
    """
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def create_draft(db, source, recognizer, matcher, lines):
    """Сохранить версии и исходные строки; вернуть ID незавершённого разбора."""
    draft_id = db.execute(
        "INSERT INTO draft(source, recognizer, matcher) VALUES (?,?,?)",
        (source, recognizer, matcher),
    ).lastrowid
    db.executemany(
        """INSERT INTO line (draft_id, method, raw_text, proposed_name, read_score,
           match_score, quantity, unit, price, final_name, selected)
           VALUES (:draft_id,:method,:raw_text,:proposed_name,:read_score,:match_score,
           :quantity,:unit,:price,:final_name,:selected)""",
        (dict(row, draft_id=draft_id, final_name=row["proposed_name"] or "",
              selected=bool(row["proposed_name"])) for row in lines),
    )
    return draft_id


def detail(db, draft_id):
    """Прочитать черновик с активными строками; удалённые остаются в журнале."""
    draft = db.execute("SELECT * FROM draft WHERE id=?", (draft_id,)).fetchone()
    if draft is None:
        raise KeyError("Разбор не найден")
    rows = db.execute(
        """SELECT l.*, c.line_id AS corrected, c.quantity AS fixed_quantity,
                  c.unit AS fixed_unit, c.price AS fixed_price
           FROM line l LEFT JOIN corrected_amount c ON c.line_id=l.id
           WHERE l.draft_id=? AND NOT l.deleted ORDER BY l.id""", (draft_id,)
    )
    return dict(draft, confirmed=bool(draft["confirmed"]),
                lines=[dict(r, selected=bool(r["selected"]), **{
                    k: r["fixed_" + k] if r["corrected"] else r[k]
                    for k in ("quantity", "unit", "price")
                }) for r in rows])


def feedback(db):
    """Выгрузить разметку и явные отказы; не выдавать удаление за верное имя.

    Снятая галочка, незавершённая правка и ручной ввод не создают
    положительных обучающих пар. Выгрузка — представление, не копия строк.
    """
    rows = db.execute("""
        SELECT l.id AS line_id, l.draft_id, d.source, d.recognizer, d.matcher,
               l.method, l.raw_text, l.proposed_name, l.read_score, l.match_score,
               CASE WHEN NOT l.deleted THEN l.final_name END AS target_name,
               CASE WHEN l.deleted THEN 'deleted'
                    WHEN l.final_name = l.proposed_name THEN 'accepted'
                    ELSE 'corrected' END AS label
        FROM line l JOIN draft d ON d.id=l.draft_id
        WHERE l.method <> 'manual' AND (l.deleted OR (d.confirmed AND l.selected))
        ORDER BY l.id
    """)
    return [dict(row) for row in rows]
