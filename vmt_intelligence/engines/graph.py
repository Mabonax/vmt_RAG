"""Provenance-aware in-memory entity graph with traversal and JSON interchange."""
from collections import deque
from dataclasses import dataclass, field
import json


@dataclass
class KnowledgeGraph:
    entities: dict[str, dict] = field(default_factory=dict)
    relations: list[dict] = field(default_factory=list)

    def add_entity(self, entity_id: str, label: str, **attributes) -> None:
        if not entity_id.strip() or not label.strip():
            raise ValueError("Entity id and label are required.")
        self.entities[entity_id] = {"label": label, **attributes}

    def add_relation(self, source: str, relation: str, target: str, evidence: str | None = None,
                     *, source_id: str | None = None, confidence: float | None = None,
                     attributes: dict | None = None) -> None:
        if source not in self.entities or target not in self.entities:
            raise KeyError("Both graph entities must exist before adding a relation.")
        if not relation.strip():
            raise ValueError("Relation label is required.")
        if confidence is not None and not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1.")
        edge = {"source": source, "relation": relation, "target": target,
                "evidence": evidence, "source_id": source_id,
                "confidence": confidence, "attributes": attributes or {}}
        if edge not in self.relations:
            self.relations.append(edge)

    def neighbors(self, entity_id: str, relation: str | None = None, *, outgoing_only: bool = False) -> list[dict]:
        if entity_id not in self.entities:
            return []
        return [edge for edge in self.relations
                if (edge["source"] == entity_id or (not outgoing_only and edge["target"] == entity_id))
                and (relation is None or edge["relation"] == relation)]

    def shortest_path(self, source: str, target: str, max_depth: int = 8,
                      *, directed: bool = True) -> list[dict] | None:
        if source not in self.entities or target not in self.entities:
            return None
        if source == target:
            return []
        queue = deque([(source, [])])
        visited = {source}
        while queue:
            current, path = queue.popleft()
            if len(path) >= max_depth:
                continue
            for edge in self.neighbors(current, outgoing_only=directed):
                next_id = edge["target"] if edge["source"] == current else edge["source"]
                if next_id in visited:
                    continue
                next_path = [*path, edge]
                if next_id == target:
                    return next_path
                visited.add(next_id)
                queue.append((next_id, next_path))
        return None

    def search_entities(self, query: str, limit: int = 20) -> list[tuple[str, dict]]:
        if limit < 1:
            raise ValueError("limit must be positive.")
        terms = {term.casefold() for term in query.split() if term}
        if not terms:
            return []
        ranked = []
        for entity_id, entity in self.entities.items():
            searchable = f"{entity_id} {json.dumps(entity, ensure_ascii=False)}".casefold()
            score = sum(term in searchable for term in terms)
            if score:
                ranked.append((score, entity_id, entity))
        ranked.sort(key=lambda row: (-row[0], row[1]))
        return [(entity_id, data) for _, entity_id, data in ranked[:limit]]

    def to_dict(self) -> dict:
        return {"entities": self.entities, "relations": self.relations}

    @classmethod
    def from_dict(cls, data: dict) -> "KnowledgeGraph":
        graph = cls()
        for entity_id, entity in data.get("entities", {}).items():
            if not isinstance(entity, dict) or "label" not in entity:
                raise ValueError(f"Invalid graph entity: {entity_id}")
            graph.add_entity(entity_id, str(entity["label"]), **{k: v for k, v in entity.items() if k != "label"})
        for edge in data.get("relations", []):
            graph.add_relation(edge["source"], edge["relation"], edge["target"], edge.get("evidence"),
                               source_id=edge.get("source_id"), confidence=edge.get("confidence"),
                               attributes=edge.get("attributes"))
        return graph
