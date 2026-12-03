"""Semantic memory: a knowledge graph the agent can reason over.

Triples are stored in SQLite and traversed in memory.  On top of plain
lookup we support transitive closure over hierarchical predicates
(``is_a``, ``part_of``, ``depends_on``) and contradiction detection over
functional predicates, which is what lets an agent notice that two things it
believes cannot both be true.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Iterable

from aether.memory.store import MemoryStore

HIERARCHICAL_PREDICATES = frozenset({"is_a", "part_of", "depends_on", "subclass_of"})
FUNCTIONAL_PREDICATES = frozenset({"is", "has_value", "capital_of", "owner_is", "version", "located_at"})


@dataclass(frozen=True, slots=True)
class Triple:
    subject: str
    predicate: str
    object: str
    confidence: float = 1.0
    source: str = "agent"

    def text(self) -> str:
        return f"{self.subject} {self.predicate} {self.object}"


class SemanticMemory:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def add(
        self,
        subject: str,
        predicate: str,
        obj: str,
        confidence: float = 1.0,
        source: str = "agent",
    ) -> Triple:
        subject, predicate, obj = subject.strip(), predicate.strip(), obj.strip()
        if not (subject and predicate and obj):
            raise ValueError("triple components must be non-empty")
        self.store.upsert_fact(subject, predicate, obj, confidence, source)
        return Triple(subject, predicate, obj, confidence, source)

    def add_many(self, triples: Iterable[tuple[str, str, str]], source: str = "agent") -> int:
        count = 0
        for s, p, o in triples:
            self.add(s, p, o, source=source)
            count += 1
        return count

    def query(
        self, subject: str | None = None, predicate: str | None = None, obj: str | None = None
    ) -> list[Triple]:
        return [
            Triple(r["subject"], r["predicate"], r["object"], r["confidence"], r["source"])
            for r in self.store.query_facts(subject, predicate, obj)
        ]

    def about(self, entity: str) -> list[Triple]:
        outgoing = self.query(subject=entity)
        incoming = self.query(obj=entity)
        return outgoing + [t for t in incoming if t not in outgoing]

    def neighbors(self, node: str, depth: int = 1) -> dict[str, list[Triple]]:
        """Breadth-first expansion up to ``depth`` hops."""
        levels: dict[str, list[Triple]] = {}
        visited = {node}
        frontier = deque([(node, 0)])
        while frontier:
            current, level = frontier.popleft()
            if level >= depth:
                continue
            edges = self.about(current)
            key = f"depth{level + 1}"
            levels.setdefault(key, []).extend(edges)
            for edge in edges:
                for neighbour in (edge.subject, edge.object):
                    if neighbour not in visited:
                        visited.add(neighbour)
                        frontier.append((neighbour, level + 1))
        return levels

    def transitive(self, start: str, predicate: str = "is_a", max_depth: int = 8) -> list[str]:
        """Return the reachable chain for a hierarchical predicate."""
        if predicate not in HIERARCHICAL_PREDICATES:
            raise ValueError(f"{predicate!r} is not a hierarchical predicate")
        seen: list[str] = []
        frontier = deque([(start, 0)])
        visited = {start}
        while frontier:
            node, depth = frontier.popleft()
            if depth >= max_depth:
                continue
            for triple in self.query(subject=node, predicate=predicate):
                if triple.object not in visited:
                    visited.add(triple.object)
                    seen.append(triple.object)
                    frontier.append((triple.object, depth + 1))
        return seen

    def contradictions(self) -> list[tuple[str, str, list[Triple]]]:
        """Find functional predicates with more than one distinct object."""
        grouped: dict[tuple[str, str], list[Triple]] = defaultdict(list)
        for row in self.store.query_facts(limit=100000):
            triple = Triple(row["subject"], row["predicate"], row["object"], row["confidence"], row["source"])
            if triple.predicate in FUNCTIONAL_PREDICATES:
                grouped[(triple.subject, triple.predicate)].append(triple)
        found = []
        for (subject, predicate), triples in grouped.items():
            objects = {t.object for t in triples}
            if len(objects) > 1:
                found.append((subject, predicate, triples))
        return found

    def resolve_contradiction(self, subject: str, predicate: str, keep: str) -> int:
        removed = 0
        for triple in self.query(subject=subject, predicate=predicate):
            if triple.object != keep:
                self.store.delete_fact(triple.subject, triple.predicate, triple.object)
                removed += 1
        return removed

    def to_context(self, limit: int = 40) -> str:
        rows = self.store.query_facts(limit=limit)
        return "; ".join(f"{r['subject']} {r['predicate']} {r['object']}" for r in rows)
