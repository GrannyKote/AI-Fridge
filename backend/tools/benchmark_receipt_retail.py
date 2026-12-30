"""Offline name matching only. Read H1 group JSONs, report aggregates, write nothing."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import log, sqrt
from pathlib import Path
import re
from unicodedata import normalize

from app.services.receipt_dictionary import base_names, suggest_name
from app.services.receipt_semantics import _BASES, candidates, context_candidates, retail_candidates


FOLDS = 5
METHODS = ("prior", "retail", "catalog_nn", "train_nn")


def key(text):
    return " ".join(normalize("NFC", text).casefold().replace("ё", "е").split())


def title(line):
    """Same minimal, label-independent price cleanup for every competing matcher."""
    text = re.sub(r"^\d{1,3}[.)]\s+", "", key(line))
    text = re.sub(r"^\[[мm][+-]?\]\s*", "", text)
    text = re.sub(r"\s+(?:\d{1,5}(?:[.,]\d{1,3})?\s*[*xх×]\s*)?"
                  r"\d{1,7}[.,]\d{2}(?:\s*=\s*\d{1,7}[.,]\d{2})?\s*(?:₽|руб\.?)?$", "", text)
    return text.strip()


def read_documents(root):
    raw = root / "receipts" / "raw"
    folder = raw / "products"
    if any(p.is_symlink() for p in (root / "receipts", raw, folder)):
        raise ValueError("unexpected link")
    docs = []
    for path in sorted(folder.glob("*.json")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("unexpected input")
        kind, = [ext for ext in ("jpg", "pdf") if (raw / f"{path.stem}.{ext}").is_file()]
        groups = json.loads(path.read_bytes())["groups"]
        rows, targets = [], []
        for group in groups:
            target = key(group["product"])
            if not target:
                continue
            lines = group["lines"]
            if (not isinstance(lines, list) or not lines or len(lines) != len(group["indexes"])
                    or any(not isinstance(line, str) for line in lines)):
                raise ValueError("missing evidence")
            rows.append(tuple(lines))
            targets.append(target)
        docs.append((kind, tuple(rows), tuple(targets)))
    if not docs:
        raise ValueError("no documents")
    return docs


def assign(docs):
    # Group duplicate saved evidence without relying on file names or target labels.
    return [int.from_bytes(sha256("\n".join(key(s) for group in rows for s in group)
                                 .encode("utf-8")).digest()[:8], "big") % FOLDS
            for _, rows, _ in docs]


def grams(text):
    words = re.findall(r"[а-яa-z0-9]+", key(text))
    return Counter(g for word in words for g in
                   [(" " + word + " ")[i:i+3] for i in range(len(word))])


class Neighbours:
    """Cosine TF-IDF search. Fit vocabulary and IDF only on the given support."""
    def __init__(self, support):
        docs = [(grams(text), label) for text, label in support if text]
        counts = Counter(g for vector, _ in docs for g in vector)
        self.weights = {g: 1 + log((1 + len(docs)) / (1 + n)) for g, n in counts.items()}
        self.labels = []
        self.postings = defaultdict(list)
        for i, (vector, label) in enumerate(docs):
            self.labels.append(label)
            for g, weight in self.vector(vector):
                self.postings[g].append((i, weight))

    def vector(self, counts):
        weights = {g: n * self.weights[g] for g, n in counts.items() if g in self.weights}
        norm = sqrt(sum(w*w for w in weights.values()))
        return [(g, w / norm) for g, w in weights.items()] if norm else []

    def predict(self, text):
        scores = Counter()
        for g, weight in self.vector(grams(text)):
            for i, item_weight in self.postings[g]:
                scores[i] += weight * item_weight
        best = defaultdict(float)
        for i, score in scores.items():
            label = self.labels[i]
            best[label] = max(best[label], score)
        return sorted(best, key=lambda n: (-best[n], n))[:3]


def rules(text, catalog):
    # Count a canonical title as already resolved, not an additional UI suggestion.
    if text in catalog:
        return [text], [text]
    prior = [key(n) for n in (suggest_name(text), *candidates(text)) if n]
    if not prior:
        prior = [key(n) for n in context_candidates(text)]
    prior = list(dict.fromkeys(prior))[:3]
    return prior, prior or [key(n) for n in retail_candidates(text)]


def measure(docs, split, lines):
    catalog = {key(n) for n in (*base_names(), *_BASES)}
    lexical = Neighbours((n, n) for n in sorted(catalog))
    queries = []
    for (kind, groups, labels), fold in zip(docs, split, strict=True):
        for group, label in zip(groups, labels, strict=True):
            inputs = group if lines else (" ".join(group),)
            queries.extend((kind, fold, title(s), key(label)) for s in inputs)
    stats = {k: {"queries": 0, "in_catalog": 0, "seen_in_train": 0,
                 **{m: {"answered": 0, "top1": 0, "top3": 0} for m in METHODS}}
             for k in ("all", "jpg", "pdf")}
    for fold in sorted(set(split)):
        training = [(text, label) for _, part, text, label in queries
                    if part != fold and label in catalog and text]
        nearest = Neighbours(training)
        seen = {text for text, _ in training}
        for kind, part, text, label in queries:
            if part != fold:
                continue
            prior, extended = rules(text, catalog)
            answers = {"prior": prior, "retail": extended,
                       "catalog_nn": lexical.predict(text), "train_nn": nearest.predict(text)}
            for group in ("all", kind):
                totals = stats[group]
                totals["queries"] += 1
                totals["in_catalog"] += label in catalog
                totals["seen_in_train"] += text in seen
                for method, predicted in answers.items():
                    totals[method]["answered"] += bool(predicted)
                    totals[method]["top1"] += predicted[:1] == [label]
                    totals[method]["top3"] += label in predicted
    return stats


def report(root):
    docs = read_documents(root)
    split = assign(docs)
    if len(set(split)) != FOLDS:
        raise ValueError("insufficient folds")
    return {"documents": len(docs), "fold_documents": [split.count(i) for i in range(FOLDS)],
            "empty_documents": sum(not groups for _, groups, _ in docs),
            "groups": measure(docs, split, False), "lines": measure(docs, split, True)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    try:
        aggregates = report(parser.parse_args().root)
    except Exception:
        # Tracebacks, file names and decoding messages may disclose private data.
        raise SystemExit("Benchmark failed; no private input or partial results printed.") from None
    print(json.dumps(aggregates, indent=2))
