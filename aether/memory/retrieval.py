"""Hybrid retrieval over all memory types (RAG source layer).

Scoring is a weighted blend of vector cosine, lexical overlap, salience and
recency.  The blend matters on-device: hashed embeddings are cheap but coarse,
so lexical overlap corrects them for exact identifiers such as file names,
which is what agents are usually asked about.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from aether.memory.embeddings import cosine, embed, from_bytes, tokenize
from aether.memory.store import MemoryStore

DEFAULT_KINDS = ("episodic", "semantic", "procedural")


@dataclass(frozen=True, slots=True)
class MemoryHit:
    kind: str
    id: str
    text: str
    score: float
    meta: dict = field(default_factory=dict)


class Retriever:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def search(
        self,
        query: str,
        k: int = 8,
        kinds: Sequence[str] = DEFAULT_KINDS,
        min_score: float = 0.0,
    ) -> list[MemoryHit]:
        query_vec = embed(query)
        query_tokens = set(tokenize(query))
        now = time.time()
        hits: list[MemoryHit] = []

        if "episodic" in kinds:
            for row in self.store.episodes(limit=2000):
                similarity = cosine(query_vec, from_bytes(row["embedding"]))
                lexical = _overlap(query_tokens, set(tokenize(row["content"])))
                age_h = max(0.0, (now - row["ts"]) / 3600.0)
                recency = 1.0 / (1.0 + age_h)
                score = 0.62 * similarity + 0.18 * lexical + 0.12 * row["salience"] + 0.08 * recency
                hits.append(
                    MemoryHit(
                        "episodic",
                        row["id"],
                        row["content"],
                        score,
                        {"ts": row["ts"], "session": row["session"], "actor": row["actor"], "kind": row["kind"]},
                    )
                )

        if "semantic" in kinds:
            for row in self.store.query_facts(limit=5000):
                text = f"{row['subject']} {row['predicate']} {row['object']}"
                similarity = cosine(query_vec, embed(text))
                lexical = _overlap(query_tokens, set(tokenize(text)))
                score = 0.55 * similarity + 0.35 * lexical + 0.10 * row["confidence"]
                hits.append(
                    MemoryHit(
                        "semantic",
                        f"{row['subject']}|{row['predicate']}|{row['object']}",
                        text,
                        score,
                        {"confidence": row["confidence"], "source": row["source"]},
                    )
                )

        if "procedural" in kinds:
            for row in self.store.skills(limit=2000):
                steps = json.loads(row["steps"])
                text = f"{row['name']}: {row['description']} — {' ; '.join(steps)}"
                similarity = cosine(query_vec, from_bytes(row["embedding"]))
                lexical = _overlap(query_tokens, set(tokenize(text)))
                trials = row["success"] + row["failure"]
                reliability = row["success"] / trials if trials else 0.5
                score = 0.55 * similarity + 0.30 * lexical + 0.15 * reliability
                hits.append(
                    MemoryHit(
                        "procedural",
                        row["name"],
                        text,
                        score,
                        {"steps": steps, "success_rate": round(reliability, 3)},
                    )
                )

        hits.sort(key=lambda h: h.score, reverse=True)
        return [h for h in hits[:k] if h.score >= min_score]

    def context(
        self, query: str, k: int = 6, budget_chars: int = 1400
    ) -> tuple[str, list[MemoryHit]]:
        """Render a bounded RAG context block plus the hits that produced it."""
        hits = self.search(query, k=k, min_score=0.05)
        blocks: list[str] = []
        used: list[MemoryHit] = []
        total = 0
        labels = {"episodic": "Events", "semantic": "Known facts", "procedural": "Skills"}
        for kind in DEFAULT_KINDS:
            group = [h for h in hits if h.kind == kind]
            if not group:
                continue
            header = f"## {labels[kind]}"
            lines = [header]
            for hit in group:
                line = f"- {hit.text}"
                if total + len(line) > budget_chars:
                    break
                lines.append(line)
                total += len(line)
                used.append(hit)
            if len(lines) > 1:
                blocks.append("\n".join(lines))
        return "\n\n".join(blocks), used


def _overlap(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
