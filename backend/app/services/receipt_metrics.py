"""Fixed, per-worker aggregates. No input data, identifiers, amounts or histories."""
from datetime import datetime, timezone
from decimal import Decimal
from threading import Lock


class ReceiptMetrics:
    def __init__(self):
        self._since = datetime.now(timezone.utc)
        self._lock = Lock()
        self._counts = {source: dict(attempts=0, drafts=0, failed=0, rows=0,
                                     complete=0, comparable=0, balanced=0)
                        for source in ("photo", "pdf")}

    def record(self, source, draft):
        if source not in self._counts:
            return
        items = draft.get("items", []) if draft else []
        total = draft.get("receipt_total") if draft else None
        comparable = bool(items) and total is not None and all(i.get("price") is not None for i in items)
        balanced = comparable and sum(Decimal(str(i["price"])) for i in items) == Decimal(str(total))
        complete = sum(i.get("quantity") is not None and bool(i.get("unit")) and i.get("price") is not None
                       for i in items)
        with self._lock:
            bucket = self._counts[source]
            bucket["attempts"] += 1
            bucket["drafts" if items else "failed"] += 1
            bucket["rows"] += len(items)
            bucket["complete"] += complete
            bucket["comparable"] += int(comparable)
            bucket["balanced"] += int(balanced)

    def snapshot(self):
        with self._lock:
            return {"since": self._since, **{k: v.copy() for k, v in self._counts.items()}}


metrics = ReceiptMetrics()
