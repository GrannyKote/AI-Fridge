"""PD-27. Офлайн-проверка сохранённой модели на синтетической базе НИР."""
import argparse
from collections import defaultdict
import hashlib
import json
from math import isfinite
from pathlib import Path
from shutil import copyfile
from statistics import mean
from tempfile import TemporaryDirectory


def evaluate(rows):
    visits = defaultdict(dict)
    for household, visit, product, trips, label, *scores in rows:
        products = visits[household, visit, trips]
        if product in products or len(scores) != 3 or not all(map(isfinite, scores)):
            raise ValueError("Повтор кандидата или некорректные оценки")
        products[product] = (label, scores)
    groups = {"all": [], "1-5": [], "6-20": [], "21+": []}
    for (_, _, trips), products in visits.items():
        bought = {p for p, (label, _) in products.items() if label}
        if not bought:
            continue
        result = []
        for i in range(3):
            top = sorted(products, key=lambda p: (-products[p][1][i], p))[:10]
            result.append(len(bought.intersection(top)) / len(bought))
        groups["all"].append(result)
        groups["1-5" if trips <= 5 else "6-20" if trips <= 20 else "21+"].append(result)
    return {key: dict(n=len(values), **{
        name: mean(row[i] for row in values) if values else None
        for i, name in enumerate(("frequency", "model", "masked_stock"))
    }) for key, values in groups.items()}


def benchmark(database, weights, cold_start=False):
    import forecast  # модуль НИР из PYTHONPATH
    import forecast_v2
    import pandas as pd
    from catboost import CatBoostClassifier, Pool
    model = CatBoostClassifier()
    model.load_model(str(weights))
    if model.feature_names_ != forecast.FEATURES:
        raise ValueError("Версия признаков не совпадает с весами")
    with TemporaryDirectory() as folder:
        db = Path(folder) / "synthetic.sqlite"
        copyfile(database, db)
        data = forecast_v2.load(db) if cold_start else forecast.load(db)
    if cold_start:
        data = forecast_v2.truncate_history(data, data["trips"].hh.unique(), pd.Timestamp("2026-08-01"))
    frame, stats = forecast.build_rows(data, "2026-08-01", "2026-10-01", 14)
    held = frame.loc[frame.has_next_visit].copy()
    x = held[forecast.FEATURES].copy()
    def predict():
        return model.predict_proba(Pool(x, cat_features=forecast.CATEGORICAL_FEATURES),
                                   thread_count=2)[:, 1]
    scores = predict()
    masked = [c for c in x if c.startswith("app_") or c == "last_lot_days_to_expiry"]
    x[masked] = float("nan")
    rows = zip(held.hh, held.visit_id, held.base_product, held.hh_n_trips,
               held.in_next_basket, held.pair_visit_share, scores, predict(), strict=True)
    with weights.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(shadow_only=True, synthetic=True, cold_start=cold_start, trees=model.tree_count_,
                model_sha256=digest,
                coverage=stats["Покрытие следующей корзины"], recall_at_10=evaluate(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("weights", type=Path)
    parser.add_argument("--cold-start", action="store_true")
    args = parser.parse_args()
    print(json.dumps(benchmark(args.database, args.weights, args.cold_start), indent=2, allow_nan=False))
