"""Расчёт по проверенному обезличенному протоколу, не по статусу списка."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from math import sqrt
from statistics import NormalDist


def moment(text):
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("Укажите часовой пояс для каждой даты")
    return dt.astimezone(timezone.utc)


def interval(k, n):
    if not n:
        return None
    z = NormalDist().inv_cdf(0.975)
    p = k/n
    denominator = 1 + z*z/n
    center = (p + z*z/(2*n)) / denominator
    radius = z * sqrt(p*(1-p)/n + z*z/(4*n*n)) / denominator
    return dict(percent=100*p, low=max(0,100*(center-radius)), high=min(100,100*(center+radius)))


def report(rows, cutoff):
    end = moment(cutoff)
    seen = set()
    n0 = n1 = n2 = pending_first = pending_second = excluded = 0
    for row in rows:
        key = row["household_id"]
        if not key or key in seen:
            raise ValueError("Пустой или повторный идентификатор семьи")
        seen.add(key)
        if (row["mode"] != "real" or row["consent"] is not True or
                row["qualified"] is not True or row["pilot"] is not True):
            excluded += 1
            continue
        start = moment(row["started_at"])
        deadline = start + timedelta(hours=168)
        if start > end:
            raise ValueError("Старт позже даты отчёта")
        if deadline > end:
            pending_first += 1
            continue
        n0 += 1
        cycles = {}
        for event in row["events"]:
            if event["kind"] != "cycle_completed":
                continue
            at = moment(event["at"])
            if not start <= at <= end:
                continue
            cycle = event["cycle_id"]
            if not cycle or type(event["assisted"]) is not bool:
                raise ValueError("Для завершения нужны ID цикла и признак помощи")
            if cycle in cycles and cycles[cycle] != (at, event["assisted"]):
                raise ValueError("Противоречивые завершения одного цикла")
            cycles[cycle] = (at, event["assisted"])
        ordered = sorted(cycles.values())
        if not ordered or ordered[0][0] > deadline:
            continue
        n1 += 1
        first = ordered[0][0]
        until = first + timedelta(days=14)
        if until > end:
            pending_second += 1
        elif any(first < t <= until and not assisted for t, assisted in ordered[1:]):
            n2 += 1
    cr1 = interval(n1, n0)
    cr2 = interval(n2, n1-pending_second)
    decision = "недостаточно данных"
    if not pending_first and not pending_second and n1 >= 100:
        if cr1["low"] >= 75 and cr2["low"] >= 80:
            decision = "пороги достигнуты"
        elif cr1["high"] < 75 or cr2["high"] < 80:
            decision = "пороги не достигнуты"
        else:
            decision = "неопределённо"
    return dict(N0=n0, N1=n1, N2=n2, CR1=cr1, CR2_mature=cr2,
                pending_first=pending_first, pending_second=pending_second,
                excluded=excluded, decision=decision)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=argparse.FileType("r", encoding="utf-8"))
    parser.add_argument("--cutoff", required=True)
    args = parser.parse_args()
    print(json.dumps(report(json.load(args.protocol), args.cutoff), ensure_ascii=False, indent=2))
