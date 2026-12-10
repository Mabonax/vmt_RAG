"""Small provenance-aware entity/relation graph for local experiments."""
from dataclasses import dataclass, field


@dataclass
class KnowledgeGraph:
    entities: dict[str, dict] = field(default_factory=dict)
    relations: list[dict] = field(default_factory=list)

    def add_entity(self, entity_id: str, label: str, **attributes) -> None:
        if not entity_id.strip() or not label.strip():
            raise ValueError("Entity id and label are required.")
        self.entities[entity_id] = {"label": label, **attributes}

    def add_relation(self, source: str, relation: str, target: str, evidence: str | None = None) -> None:
        if source not in self.entities or target not in self.entities:
            raise KeyError("Both graph entities must exist before adding a relation.")
        self.relations.append({"source": source, "relation": relation, "target": target, "evidence": evidence})

    def neighbors(self, entity_id: str) -> list[dict]:
        if entity_id not in self.entities:
            return []
        return [r for r in self.relations if r["source"] == entity_id or r["target"] == entity_id]
