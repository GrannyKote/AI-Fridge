"""Export only reviewed, pre-cutoff H1 names shared with the older catalog snapshot."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from app.services.receipt_dictionary import NAME, RESOURCE, approved


_INITIAL = ["", "", "2026-11-01T00:00:00+03:00", "до отсечек"]
_OMIT = {"чистящее средство", "чокопай", "яйцо киндер", "подушечки", "паста"}


def _read_catalog(path, suffix, counts, label):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Нужен обычный файл каталога.")
    names = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.reader(source, strict=True):
            counts[label] += 1
            if len(row) != 1 + len(suffix):
                raise ValueError("Изменилась структура каталога.")
            # Never process the text of late, attributed or annotated rows.
            if row[1:] != suffix:
                counts[label + "_excluded"] += 1
                continue
            name = row[0].strip().casefold().replace("ё", "е")
            if not name or name in names:
                raise ValueError("Пустое или повторное имя в общем каталоге.")
            names.add(name)
    return names


def select_names(h1):
    folder = h1 / "md"
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Нет каталога md.")
    counts = Counter()
    initial = _read_catalog(folder / "catalog.csv", _INITIAL, counts, "current")
    previous = _read_catalog(folder / "catalog-v2.csv", ["", ""], counts, "previous")
    common = initial & previous
    safe = {n for n in common if NAME.fullmatch(n)}
    names = sorted(safe - _OMIT)
    counts.update(initial=len(initial), common=len(common), invalid=len(common - safe),
                  skipped=len(safe & _OMIT), exported=len(names))
    return names, dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("h1", type=Path, help="Корень H1, только чтение")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Обновить только штатный JSON приложения")
    mode.add_argument("--check", action="store_true", help="Проверить побайтовое совпадение")
    args = parser.parse_args()
    try:
        names, counts = select_names(args.h1)
        if not approved(names):
            parser.error("Изменился набор общих имён. Требуется новый ручной аудит.")
        output = (json.dumps(names, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        if RESOURCE.is_symlink() or RESOURCE.resolve().is_relative_to(args.h1.resolve()):
            parser.error("Запись в каталог источника запрещена.")
        if args.check and RESOURCE.read_bytes() != output:
            parser.error("JSON не совпадает с проверенной выгрузкой.")
        if args.write:
            RESOURCE.write_bytes(output)
        print(json.dumps(counts, sort_keys=True))
    except (OSError, csv.Error, ValueError):
        parser.error("Не удалось проверить структуру или прочитать каталог.")


if __name__ == "__main__":
    main()
