"""PD-103. Offline rolling-origin evaluation on the pinned synthetic fridge_lab_v2 snapshot."""
import argparse
from array import array
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import mean, median

from shadow_forecast import evaluate


SNAPSHOT = "82bad40f4ad4c16b387d873a57c2eb1c22a0fbd5af93a032411621e9406e408b"
SPLIT = date(2026, 8, 1)
END = date(2026, 10, 1)  # exclusive
HORIZON = 14
VERSION = "pd103-catboost-v1"
SEED = 103
GROUPS = ("all", "1-5", "6-20", "21+")
METHODS = ("frequency", "catboost", "recency")


@dataclass(frozen=True)
class Visit:
    household: int
    visit: int
    day: date
    basket: frozenset


def load(path):
    """Read only the exact lab snapshot; never accept another database or a connection string."""
    path = path.resolve(strict=True)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SNAPSHOT:
            raise ValueError("Ожидается только зафиксированная синтетическая fridge_lab_v2.sqlite")
    visits = []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        for hh, visit, stamp, products in db.execute("""
            SELECT t.id_household, t.id, date(t.actual_at), group_concat(DISTINCT p.id_base_product)
            FROM shopping_trip t JOIN purchase_line l ON t.id=l.id_shopping_trip
            JOIN product p ON p.id=l.id_product
            WHERE t.actual_at IS NOT NULL GROUP BY t.id ORDER BY t.id_household, t.actual_at, t.id
        """):
            visits.append(Visit(hh, visit, date.fromisoformat(stamp), frozenset(map(int, products.split(",")))))
    return visits


def partition(day):
    """Purge origins whose complete observation window crosses a boundary."""
    last = day + timedelta(days=HORIZON)
    if last < SPLIT:
        return "train"
    if SPLIT <= day and last < END:
        return "test"
    return None


def snapshots(visits, phase, cold=False):
    """Features only. Each history is advanced by the current completed visit, never the next."""
    histories = {}
    for visit in visits:
        day = visit.day
        if cold and phase == "test" and day < SPLIT:
            continue
        if phase == "train" and day >= SPLIT:
            continue
        trips, products = histories.setdefault(visit.household, ([], defaultdict(list)))
        if trips and trips[-1] >= day:
            raise ValueError("Нужны строго возрастающие дни покупок семьи")
        trips.append(day)
        for pid in sorted(visit.basket):
            products[pid].append(day)
        if partition(day) != phase:
            continue
        n = len(trips)
        gaps = [(trips[i] - trips[i-1]).days for i in range(max(1, n - 5), n)]
        typical = median(gaps) if gaps else 7
        hh = (n, day.weekday(), len(visit.basket), gaps[-1] if gaps else -1,
              typical, (day - trips[0]).days / (n - 1) if n > 1 else -1)
        features = {}
        for pid, dates in products.items():
            since = (day - dates[-1]).days
            if since >= 60:
                continue
            count = len(dates)
            interval = (dates[-1] - dates[0]).days / (count - 1) if count > 1 else -1
            previous = (dates[-1] - dates[-2]).days if count > 1 else -1
            features[pid] = (count / n, since, count, interval, previous,
                             since / interval if interval > 0 else -1, *hh)
        yield visit, hh, features


def targets(visits, end):
    """Next nonempty basket within the horizon. No information on or after end is used."""
    future = {}
    result = {}
    for visit in reversed(visits):
        if visit.day >= end:
            continue
        target = future.get(visit.household)
        result[visit.visit] = target if target and (target.day - visit.day).days <= HORIZON else None
        future[visit.household] = visit
    return result


def train(visits):
    from catboost import CatBoostClassifier, CatBoostRegressor
    import numpy as np

    truth = targets(visits, SPLIT)
    rows, labels = array("f"), bytearray()
    date_features, delays = [], []
    for visit, hh, features in snapshots(visits, "train"):
        target = truth[visit.visit]
        if target is None:
            continue
        date_features.append(hh)
        delays.append((target.day - visit.day).days)
        for pid, values in features.items():
            rows.extend(values)
            labels.append(pid in target.basket)
    if not labels:
        raise ValueError("Нет обучающих примеров")
    options = dict(iterations=80, depth=6, learning_rate=0.12, random_seed=SEED,
                   thread_count=2, task_type="CPU", allow_writing_files=False, verbose=False)
    ranker = CatBoostClassifier(loss_function="Logloss", **options)
    ranker.fit(np.frombuffer(rows, dtype=np.float32).reshape(len(labels), -1),
               np.frombuffer(labels, dtype=np.uint8))
    calendar = CatBoostRegressor(loss_function="MAE", **options)
    calendar.fit(date_features, delays)
    return ranker, calendar, {"trips": len(delays), "candidate_rows": len(labels)}


def predict(visits, ranker, calendar, cold):
    """Batch inference without any target fields or a filter for a known future visit."""
    from itertools import batched
    import numpy as np

    for batch in batched(snapshots(visits, "test", cold), 256):
        matrix = np.asarray([row for _, _, x in batch for row in x.values()], dtype=np.float32)
        probabilities = iter(ranker.predict_proba(matrix, thread_count=2)[:, 1])
        days = calendar.predict([hh for _, hh, _ in batch], thread_count=2)
        for (visit, hh, features), delay in zip(batch, days, strict=True):
            predicted = visit.day + timedelta(days=min(HORIZON, max(1, round(float(delay)))))
            scores = {pid: (v[0], float(next(probabilities)), 1 / (1 + v[1]))
                      for pid, v in features.items()}
            yield visit, hh, predicted, scores


def predictions(visit, hh, predicted, scores):
    for pid, values in scores.items():
        yield dict(schema_version=1, synthetic=True, model_version=VERSION, horizon_days=HORIZON,
                   household_id=visit.household, visit_id=visit.visit, product_id=pid,
                   history_trips=hh[0], cutoff=visit.day.isoformat(), predicted_date=predicted.isoformat(),
                   **dict(zip(METHODS, values, strict=True)))


def actual(visit, target):
    return dict(synthetic=True, household_id=visit.household, visit_id=visit.visit,
                cutoff=visit.day.isoformat(), actual_date=target.day.isoformat() if target else None,
                product_ids=sorted(target.basket) if target else [])


def measure(outputs, truth, prediction_file=None, actual_file=None):
    rows = []
    baskets = defaultdict(list)
    origins = 0
    for visit, hh, predicted, scores in outputs:
        origins += 1
        if prediction_file:
            for entry in predictions(visit, hh, predicted, scores):
                print(json.dumps(entry, allow_nan=False), file=prediction_file)
        target = truth[visit.visit]
        if actual_file:
            print(json.dumps(actual(visit, target)), file=actual_file)
        if not target:
            continue
        n = hh[0]
        bought = target.basket
        rows.extend((visit.household, visit.visit, pid, n, pid in bought, *values)
                    for pid, values in scores.items())
        hits = []
        for i in range(3):
            top = sorted(scores, key=lambda p: (-scores[p][i], p))[:10]
            hits.append(len(bought.intersection(top)) / len(bought))
        delay = (target.day - visit.day).days
        covered = len(bought & scores.keys())
        summary = (covered / len(bought), *hits, abs(delay - 7),
                   abs(delay - min(HORIZON, round(hh[4]))), abs((predicted - target.day).days),
                   covered, len(bought))
        for group in ("all", "1-5" if n <= 5 else "6-20" if n <= 20 else "21+"):
            baskets[group].append(summary)
    # Reuse the exact tie-breaking and conditional denominator of PD-27. Its last two
    # score slots are named model and masked_stock; here they hold CatBoost and recency.
    conditional = evaluate(rows)
    report = {}
    for group in GROUPS:
        subset = baskets[group]
        c = conditional[group]
        averages = [mean(col) for col in zip(*subset)] if subset else [None] * 9
        covered = sum(row[7] for row in subset)
        bought = sum(row[8] for row in subset)
        report[group] = dict(
            next_baskets=len(subset), evaluated=c["n"], covered=covered, bought=bought,
            item_coverage=covered / bought if bought else None, coverage=averages[0],
            recall_at_10=dict(frequency=c["frequency"], catboost=c["model"], recency=c["masked_stock"]),
            full_recall_at_10=dict(zip(METHODS, averages[1:4], strict=True)),
            date_mae_days=dict(zip(("weekly", "median", "catboost"), averages[4:7], strict=True)),
        )
    return dict(origins=origins, groups=report)


def main():
    from contextlib import ExitStack
    import catboost
    import numpy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--cold-start", action="store_true")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--actuals", type=Path)
    args = parser.parse_args()
    visits = load(args.database)
    ranker, calendar, stats = train(visits)
    with ExitStack() as stack:
        streams = [stack.enter_context(path.open("x", encoding="utf8")) if path else None
                   for path in (args.predictions, args.actuals)]
        result = measure(predict(visits, ranker, calendar, args.cold_start), targets(visits, END), *streams)
    print(json.dumps(dict(synthetic=True, shadow_only=True, model_version=VERSION, snapshot_sha256=SNAPSHOT,
                          seed=SEED, catboost=catboost.__version__, numpy=numpy.__version__,
                          train=stats, cold_start=args.cold_start, split=SPLIT.isoformat(),
                          end_exclusive=END.isoformat(), horizon_days=HORIZON, **result),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
