"""PD-104/105: локальный журнал теневых прогнозов. Вход только JSONL, без доступа к приложению."""
import argparse
import json
import math
import os
import re
import sqlite3
import stat
import sys
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

KEYS = {"synthetic", "household_id", "visit_id", "cutoff"}
FORECAST = KEYS | {"schema_version", "model_version", "horizon_days", "history_trips",
                   "product_id", "frequency", "recency", "catboost"}
ACTUAL = KEYS | {"actual_date", "product_ids"}
SCORES = ("frequency", "recency", "catboost")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def day(value):
    check(type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value), "Нужна дата YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Несуществующая дата") from None


def integer(value):
    return type(value) is int and 0 <= value < 2**63


def unique_fields(pairs):
    row = dict(pairs)
    check(len(row) == len(pairs), "Повтор ключа JSON")
    return row


def rows(path, synthetic, fields):
    check(path.suffix == ".jsonl" and path.is_file() and not path.is_symlink(),
          "Нужен обычный локальный файл .jsonl")
    with path.open("rb") as stream:
        number = 0
        while line := stream.readline(1024 * 1024 + 1):
            number += 1
            try:
                check(len(line) <= 1024 * 1024, "Слишком длинная строка")
                row = json.loads(line.decode("utf-8"), object_pairs_hook=unique_fields)
                check(type(row) is dict and row.get("synthetic") is synthetic, "Несовпадение режима данных")
                if not synthetic:
                    check(row.pop("authorized", None) is True and row.pop("anonymized", None) is True,
                          "Нет подтверждения разрешения и обезличивания")
                allowed = fields | ({"predicted_date"} if fields == FORECAST else set())
                check(fields <= row.keys() <= allowed, "Неверный набор полей")
                check(integer(row["household_id"]) and integer(row["visit_id"]), "Неверные ключи похода")
                day(row["cutoff"])
            except (ValueError, RecursionError):
                raise ValueError(f"Строка {number}: неверная схема, режим, разрешение или JSON") from None
            yield (row["household_id"], row["visit_id"], row["cutoff"]), row
        check(number, "Пустая выгрузка")


def forecasts(path, synthetic, today):
    result = {}
    for visit, row in rows(path, synthetic, FORECAST):
        version, horizon = row["model_version"], row["horizon_days"]
        check(type(row["schema_version"]) is int and row["schema_version"] == 1, "Нужна схема 1")
        check(type(version) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", version),
              "Нужна версия модели")
        check(integer(horizon) and 1 <= horizon <= 365, "Неверный горизонт")
        check(integer(row["history_trips"]) and integer(row["product_id"]), "Неверная история или кандидат")
        cutoff = day(visit[2])
        check(synthetic or cutoff == today, "Вне синтетики допустим только сегодняшний срез UTC")
        end = cutoff + timedelta(days=horizon)
        predicted = row.get("predicted_date")
        if predicted is not None:
            check(cutoff < day(predicted) <= end, "Прогноз даты вне окна")
        scores = [row[key] for key in SCORES]
        check(all(type(v) in (int, float) and math.isfinite(v) for v in scores)
              and 0 <= scores[2] <= 1, "Некорректные оценки модели")
        key = (*visit, version, horizon)
        data = result.setdefault(key, dict(history=row["history_trips"], predicted=predicted,
                                           end=end.isoformat(), products={}))
        check(data["history"] == row["history_trips"] and data["predicted"] == predicted,
              "Разные даты или история внутри одного прогноза")
        check(row["product_id"] not in data["products"], "Повтор кандидата")
        data["products"][row["product_id"]] = scores
    return result


def actuals(path, synthetic, through):
    result = {}
    for visit, row in rows(path, synthetic, ACTUAL):
        check(visit not in result, "Повтор факта по одному походу")
        check(day(visit[2]) < through, "Факт до начала окна")
        items = row["product_ids"]
        check(type(items) is list and all(map(integer, items)) and len(set(items)) == len(items),
              "Некорректный список покупок")
        purchased = row["actual_date"]
        if purchased is None:
            check(not items, "Без похода корзина должна быть пуста")
        else:
            check(items and day(visit[2]) < day(purchased) <= through, "Факт вне периода наблюдения")
        result[visit] = (purchased, set(items))
    return result


def private(path):
    info = path.lstat()
    check(info.st_uid == os.getuid() and not info.st_mode & 0o077 and not path.is_symlink(),
          "Журнал должен принадлежать текущему пользователю и быть закрыт для остальных")


@contextmanager
def journal(folder, synthetic, action):
    """Только выделенный каталог. Чужая SQLite, файлы с открытыми правами и ссылки не подходят."""
    if action == "record":
        folder.mkdir(mode=0o700, exist_ok=True)
    private(folder)
    check(folder.is_dir(), "Нужен каталог журнала")
    path = folder / "shadow-v1.sqlite3"
    fresh = not any(folder.iterdir())
    if fresh:
        check(action == "record", "Сначала запишите прогнозы")
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    private(path)
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Недопустимый файл журнала")
    readonly = action == "report"
    uri = path.resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    with closing(sqlite3.connect(uri, uri=True)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
        if fresh:
            db.execute("CREATE TABLE shadow_meta (synthetic INTEGER NOT NULL, through TEXT)")
            db.execute("INSERT INTO shadow_meta VALUES (?, NULL)", (synthetic,))
            db.execute("""CREATE TABLE predictions (
                household INTEGER, visit INTEGER, cutoff TEXT, version TEXT, horizon INTEGER,
                end_date TEXT NOT NULL, saved_at TEXT NOT NULL, forecast TEXT NOT NULL,
                outcome TEXT, settled_at TEXT,
                PRIMARY KEY(household, visit, cutoff, version, horizon))""")
        mode, through = db.execute("SELECT synthetic, through FROM shadow_meta").fetchone()
        check(mode == synthetic, "Нельзя смешивать режимы в одном журнале")
        yield db, through


def record(db, data, through, now):
    added = 0
    for key, forecast in data.items():
        encoded = json.dumps(forecast, allow_nan=False, sort_keys=True, separators=(",", ":"))
        previous = db.execute("""SELECT forecast FROM predictions WHERE
            (household,visit,cutoff,version,horizon)=(?,?,?,?,?)""", key).fetchone()
        if previous:
            check(previous[0] == encoded, "Нельзя заменить сохранённый прогноз")
            continue
        check(not through or key[2] >= through, "Нельзя добавлять прогноз после получения факта")
        db.execute("""INSERT INTO predictions
            (household,visit,cutoff,version,horizon,end_date,saved_at,forecast)
            VALUES (?,?,?,?,?,?,?,?)""", (*key, forecast["end"], now.isoformat(), encoded))
        added += 1
    return dict(added=added, unchanged=len(data)-added)


def score(forecast, actual):
    purchased, basket = actual
    if not purchased or purchased > forecast["end"]:
        return {"visit": False}
    products = {int(p): scores for p, scores in forecast["products"].items()}
    covered = basket.intersection(products)
    result = dict(visit=True, bought=len(basket), covered=len(covered))
    for i, name in enumerate(SCORES):
        top = sorted(products, key=lambda p: (-products[p][i], p))[:10]
        result[name] = len(basket.intersection(top))
    if forecast["predicted"]:
        result["error_days"] = abs((day(purchased) - day(forecast["predicted"])).days)
    return result


def mature(db, data, previous, through, now):
    check(not previous or through >= previous, "Дата полноты наблюдений не может уменьшаться")
    settled = deferred = unchanged = 0
    for key, actual in data.items():
        matches = db.execute("""SELECT rowid,end_date,forecast,outcome FROM predictions
            WHERE (household,visit,cutoff)=(?,?,?)""", key).fetchall()
        check(matches, "Обнаружен факт без сохранённого прогноза")
        for rowid, end, forecast, outcome in matches:
            if end > through:
                deferred += 1
                continue
            value = json.dumps(score(json.loads(forecast), actual), sort_keys=True)
            if outcome is not None:
                check(value == outcome, "Нельзя заменить результат закрытого окна")
                unchanged += 1
                continue
            db.execute("UPDATE predictions SET outcome=?, settled_at=? WHERE rowid=? AND outcome IS NULL",
                       (value, now.isoformat(), rowid))
            settled += 1
    db.execute("UPDATE shadow_meta SET through=?", (through,))
    return dict(settled=settled, deferred=deferred, unchanged=unchanged, through=through)


def metrics(rows, through):
    complete = [value for _, end, value in rows if value is not None]
    visits = [v for v in complete if v["visit"]]
    eligible = [v for v in visits if v["covered"]]
    errors = [v["error_days"] for v in visits if "error_days" in v]
    missing = sum(value is None and bool(through) and end <= through for _, end, value in rows)
    return dict(
        recorded=len(rows), settled=len(complete), awaiting_actual=missing,
        pending=len(rows)-len(complete)-missing, no_visit=len(complete)-len(visits),
        baskets=len(visits), recall_n=len(eligible),
        recall_at_10={name: mean(v[name]/v["covered"] for v in eligible) if eligible else None
                      for name in SCORES},
        full_recall_at_10={name: mean(v[name]/v["bought"] for v in visits) if visits else None
                           for name in SCORES},
        coverage=mean(v["covered"]/v["bought"] for v in visits) if visits else None,
        item_coverage=sum(v["covered"] for v in visits)/sum(v["bought"] for v in visits) if visits else None,
        date_n=len(errors), date_mae_days=mean(errors) if errors else None,
    )


def warnings(current, prior, minimum, drop):
    alerts = []
    drop += 1e-12  # Не сигнализировать на границе из-за округления float.
    if current["awaiting_actual"]:
        alerts.append("missing_actuals")
    if current["recall_n"] < minimum:
        alerts.append("insufficient_recall_data")
    elif current["recall_at_10"]["frequency"] - current["recall_at_10"]["catboost"] > drop:
        alerts.append("below_frequency")
    if current["date_n"] < minimum:
        alerts.append("insufficient_date_data")
    if prior:
        if min(prior["recall_n"], current["recall_n"]) < minimum:
            alerts.append("insufficient_comparison_data")
        elif prior["recall_at_10"]["catboost"] - current["recall_at_10"]["catboost"] > drop:
            alerts.append("recall_degradation")
        if min(prior["baskets"], current["baskets"]) >= minimum:
            if prior["coverage"] - current["coverage"] > drop:
                alerts.append("coverage_degradation")
            if prior["full_recall_at_10"]["catboost"] - current["full_recall_at_10"]["catboost"] > drop:
                alerts.append("full_recall_degradation")
        if min(prior["date_n"], current["date_n"]) >= minimum:
            if current["date_mae_days"] - prior["date_mae_days"] > 1:
                alerts.append("date_mae_degradation")
    return alerts


def report(db, through, split, minimum, drop):
    groups = defaultdict(list)
    for version, horizon, cutoff, end, outcome in db.execute(
        "SELECT version,horizon,cutoff,end_date,outcome FROM predictions"
    ):
        groups[version, horizon].append((cutoff, end, json.loads(outcome) if outcome else None))
    result = []
    for (version, horizon), rows_ in sorted(groups.items()):
        current = metrics([r for r in rows_ if not split or r[0] >= split], through)
        prior = metrics([r for r in rows_ if r[0] < split], through) if split else None
        result.append(dict(model_version=version, horizon_days=horizon, current=current, prior=prior,
                           warnings=warnings(current, prior, minimum, drop)))
    return dict(through=through, split_at=split, min_visits=minimum, max_drop=drop, groups=result)


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("record", "mature", "report"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        mode = cmd.add_mutually_exclusive_group(required=True)
        mode.add_argument("--synthetic", action="store_true")
        mode.add_argument("--allow-authorized-anonymized", action="store_true")
        cmd.add_argument("--store", type=Path, required=True)
        if name == "record":
            cmd.add_argument("--predictions", type=Path, required=True)
        elif name == "mature":
            cmd.add_argument("--actuals", type=Path, required=True)
            cmd.add_argument("--through", required=True)
        else:
            cmd.add_argument("--min-visits", type=int, default=30)
            cmd.add_argument("--max-drop", type=float, default=.05)
            cmd.add_argument("--split-at")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    if args.action == "record":
        data = forecasts(args.predictions, args.synthetic, now.date())
    elif args.action == "mature":
        end = day(args.through)
        check(args.synthetic or end < now.date(), "Нельзя закрыть незавершённый день UTC")
        data = actuals(args.actuals, args.synthetic, end)
    else:
        check(args.min_visits >= 1 and 0 <= args.max_drop <= 1, "Некорректные пороги предупреждений")
        if args.split_at:
            day(args.split_at)
    with journal(args.store, args.synthetic, args.action) as (db, through):
        if args.action == "record":
            result = record(db, data, through, now)
        elif args.action == "mature":
            result = mature(db, data, through, args.through, now)
        else:
            result = report(db, through, args.split_at, args.min_visits, args.max_drop)
    return dict(shadow_only=True, synthetic=args.synthetic, **result)


if __name__ == "__main__":
    try:
        print(json.dumps(run(), ensure_ascii=False, indent=2, allow_nan=False))
    except ValueError as error:
        print(f"Проверка не пройдена: {error}", file=sys.stderr)
        sys.exit(2)
    except (OSError, OverflowError, sqlite3.Error):
        print("Ошибка локального файла, диапазона или журнала. Проверьте формат и права.", file=sys.stderr)
        sys.exit(2)
