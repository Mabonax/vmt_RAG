"""Deterministic local metrics for retrieval and pipeline observability."""
from collections import Counter
from dataclasses import dataclass, field
from time import time


@dataclass
class Analytics:
    events: list[dict] = field(default_factory=list)

    def record(self, name: str, **fields) -> None:
        self.events.append({"name": name, "at": time(), **fields})

    def summary(self) -> dict:
        return {"total": len(self.events), "by_name": dict(Counter(e["name"] for e in self.events))}
