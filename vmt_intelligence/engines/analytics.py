"""Bounded, privacy-conscious in-process operational metrics."""
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from math import isfinite
from statistics import median
from threading import RLock
from time import monotonic, time
import re


@dataclass
class Analytics:
    max_events: int = 5000
    events: deque = field(default_factory=deque, init=False)
    _lock: RLock = field(default_factory=RLock, init=False, repr=False)

    def __post_init__(self):
        if self.max_events < 1:
            raise ValueError("max_events must be positive.")
        self.events = deque(maxlen=self.max_events)

    def record(self, name: str, **fields) -> None:
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,79}", name):
            raise ValueError("Metric names must be short, low-cardinality identifiers.")
        safe = {}
        for key, value in fields.items():
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,39}", key):
                raise ValueError("Metric field names must be identifiers.")
            if not isinstance(value, (int, float, bool)) or not (isinstance(value, bool) or isfinite(float(value))):
                raise ValueError("Metric values must be finite numbers or booleans; do not record text or document data.")
            safe[key] = value
        with self._lock:
            self.events.append({"name": name, "at": time(), **safe})

    @contextmanager
    def track(self, name: str):
        started = monotonic()
        try:
            yield
        except Exception:
            self.record(name, duration_ms=(monotonic() - started) * 1000, success=False)
            raise
        else:
            self.record(name, duration_ms=(monotonic() - started) * 1000, success=True)

    def summary(self) -> dict:
        with self._lock:
            rows = list(self.events)
        counts = Counter(row["name"] for row in rows)
        durations = defaultdict(list)
        successes = defaultdict(list)
        for row in rows:
            if isinstance(row.get("duration_ms"), (int, float)):
                durations[row["name"]].append(float(row["duration_ms"]))
            if isinstance(row.get("success"), bool):
                successes[row["name"]].append(row["success"])
        latency = {}
        for name, values in durations.items():
            ordered = sorted(values)
            latency[name] = {"count": len(values), "mean_ms": sum(values) / len(values),
                             "median_ms": median(values), "p95_ms": ordered[min(len(ordered) - 1, int(.95 * (len(ordered) - 1)))]}
        rates = {name: sum(values) / len(values) for name, values in successes.items()}
        return {"total": len(rows), "by_name": dict(counts), "latency": latency, "success_rate": rates}

    def clear(self) -> None:
        with self._lock:
            self.events.clear()
