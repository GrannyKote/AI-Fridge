"""Контрольный расчёт S05 по агрегатам одной проверенной основной когорты."""
import argparse
import json

from pilot_report import interval

YES = "подтверждена"
NO = "опровергнута"
UNKNOWN = "неопределённа"


def verdict(bounds, threshold):
    if bounds is None:
        return UNKNOWN
    if bounds["low"] >= threshold:
        return YES
    if bounds["high"] < threshold:
        return NO
    return UNKNOWN


def evaluate(n0, n1, n2, *, target, pending_first=0, pending_second=0,
             unknown_first=0, unknown_second=0):
    """N0, N1, N2 полные по срокам, только подтверждённые исходы.

    unknown_first: неизвестны оба исхода, допустимы (0,0), (1,0), (1,1).
    unknown_second: первый засчитан, второй неизвестен. Группы не пересекаются.
    """
    counts = (target, n0, n1, n2, pending_first, pending_second,
              unknown_first, unknown_second)
    if any(type(v) is not int or v < 0 for v in counts) or not target:
        raise ValueError("Нужны целые неотрицательные счётчики и положительный план")
    if n1 + unknown_first > n0 or n2 + unknown_second + pending_second > n1:
        raise ValueError("Нарушены размеры вложенных групп")
    if n0 + pending_first > target:
        raise ValueError("Превышен согласованный объём когорты")
    if pending_first or pending_second or n0 != target:
        return dict(ready=False, H1=UNKNOWN, H2=UNKNOWN, overall=UNKNOWN,
                    reason="Не достигнут план или открыты окна наблюдения")

    h1, h2 = set(), set()
    for extra in range(unknown_first + 1):
        first = n1 + extra
        h1.add(verdict(interval(first, n0), 75))
        if first < 100:
            h2.add(UNKNOWN)
            continue
        # При фиксированном знаменателе границы Уилсона монотонны по числителю.
        for repeat in (n2, n2 + unknown_second + extra):
            h2.add(verdict(interval(repeat, first), 80))

    a = next(iter(h1)) if len(h1) == 1 else UNKNOWN
    b = next(iter(h2)) if len(h2) == 1 else UNKNOWN
    overall = NO if NO in (a, b) else YES if a == b == YES else UNKNOWN
    return dict(ready=True, H1=a, H2=b, overall=overall,
                sensitive_H1=len(h1) > 1, sensitive_H2=len(h2) > 1,
                confirmed_counts=dict(N0=n0, N1=n1, N2=n2),
                confirmed_only_CR1=interval(n1, n0),
                confirmed_only_CR2=interval(n2, n1) if n1 >= 100 else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("target", "n0", "n1", "n2"):
        parser.add_argument("--" + name, type=int, required=True)
    for name in ("pending-first", "pending-second", "unknown-first", "unknown-second"):
        parser.add_argument("--" + name, type=int, default=0)
    args = parser.parse_args()
    try:
        print(json.dumps(evaluate(**vars(args)), ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.error(str(error))
