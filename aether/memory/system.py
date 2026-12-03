"""Facade tying the three memory types together with cross-type inference."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aether.memory.episodic import Episode, EpisodicMemory
from aether.memory.procedural import ProceduralMemory, Skill
from aether.memory.retrieval import MemoryHit, Retriever
from aether.memory.semantic import HIERARCHICAL_PREDICATES, SemanticMemory, Triple
from aether.memory.store import MemoryStore


@dataclass(frozen=True, slots=True)
class Inference:
    statement: str
    confidence: float
    kind: str
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "statement": self.statement,
            "confidence": round(self.confidence, 3),
            "kind": self.kind,
            "evidence": self.evidence,
        }


class MemorySystem:
    def __init__(self, db_path: Path | str) -> None:
        self.store = MemoryStore(db_path)
        self.episodic = EpisodicMemory(self.store)
        self.semantic = SemanticMemory(self.store)
        self.procedural = ProceduralMemory(self.store)
        self.retriever = Retriever(self.store)

    # -- writes -----------------------------------------------------------
    def record(
        self, session: str, actor: str, kind: str, content: str, salience: float = 0.5, meta: dict | None = None
    ) -> Episode:
        return self.episodic.record(session, actor, kind, content, salience, meta)

    def remember(self, subject: str, predicate: str, obj: str, confidence: float = 1.0, source: str = "agent") -> Triple:
        return self.semantic.add(subject, predicate, obj, confidence, source)

    def learn_skill(self, name: str, description: str, steps: list[str]) -> Skill:
        return self.procedural.learn(name, description, steps)

    # -- reads ------------------------------------------------------------
    def search(self, query: str, k: int = 8) -> list[MemoryHit]:
        return self.retriever.search(query, k=k)

    def context(self, query: str, k: int = 6, budget_chars: int = 1400) -> tuple[str, list[MemoryHit]]:
        return self.retriever.context(query, k=k, budget_chars=budget_chars)

    def infer(self, query: str, k: int = 6) -> list[Inference]:
        """Cross-memory inference: corroboration raises confidence."""
        hits = self.retriever.search(query, k=k, min_score=0.05)
        inferences: list[Inference] = []

        for hit in hits:
            if hit.kind == "semantic":
                support = [h.id for h in hits if h.kind == "episodic" and _shares_tokens(h.text, hit.text)]
                confidence = min(0.99, hit.score * 0.8 + 0.06 * len(support))
                inferences.append(Inference(hit.text, confidence, "corroborated_fact", support + [hit.id]))
                predicate = hit.id.split("|")[1] if "|" in hit.id else ""
                if predicate in HIERARCHICAL_PREDICATES:
                    subject = hit.id.split("|")[0]
                    chain = self.semantic.transitive(subject, predicate)
                    if chain:
                        inferences.append(
                            Inference(
                                f"{subject} {predicate} {' -> '.join(chain)}",
                                min(0.95, 0.6 + 0.05 * len(chain)),
                                "transitive_closure",
                                [hit.id],
                            )
                        )
            elif hit.kind == "procedural":
                inferences.append(
                    Inference(
                        f"skill '{hit.id}' is applicable (success rate {hit.meta.get('success_rate')})",
                        min(0.99, hit.score),
                        "skill_match",
                        [hit.id],
                    )
                )
            else:
                inferences.append(Inference(f"prior event: {hit.text}", hit.score * 0.7, "recollection", [hit.id]))

        for subject, predicate, triples in self.semantic.contradictions():
            inferences.append(
                Inference(
                    f"conflict on {subject}.{predicate}: "
                    + " vs ".join(sorted({t.object for t in triples})),
                    0.9,
                    "contradiction",
                    [f"{t.subject}|{t.predicate}|{t.object}" for t in triples],
                )
            )

        inferences.sort(key=lambda i: i.confidence, reverse=True)
        return inferences

    # -- ops --------------------------------------------------------------
    def stats(self) -> dict[str, int]:
        return self.store.stats()

    def close(self) -> None:
        self.store.close()


def _shares_tokens(a: str, b: str) -> bool:
    return bool(set(a.lower().split()) & set(b.lower().split()))
