"""Episodic memory: what happened, when, in which session.

Episodes are the ground truth for situational awareness.  They survive
process restarts and are the unit that gets synchronised between devices, so
an agent that started a task on a phone can resume it on a laptop.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from aether.memory.embeddings import embed, to_bytes
from aether.memory.store import MemoryStore


@dataclass(frozen=True, slots=True)
class Episode:
    id: str
    ts: float
    session: str
    actor: str
    kind: str
    content: str
    salience: float = 0.5
    meta: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ts": self.ts,
            "session": self.session,
            "actor": self.actor,
            "kind": self.kind,
            "content": self.content,
            "salience": self.salience,
            "meta": self.meta,
        }


class EpisodicMemory:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def record(
        self,
        session: str,
        actor: str,
        kind: str,
        content: str,
        salience: float = 0.5,
        meta: dict[str, Any] | None = None,
    ) -> Episode:
        episode = Episode(
            id=uuid.uuid4().hex[:16],
            ts=time.time(),
            session=session,
            actor=actor,
            kind=kind,
            content=content,
            salience=max(0.0, min(1.0, salience)),
            meta=meta or {},
        )
        self.store.insert_episode(
            episode.id,
            session,
            actor,
            kind,
            content,
            to_bytes(embed(content)),
            episode.salience,
            episode.meta,
            ts=episode.ts,
        )
        return episode

    def timeline(self, session: str | None = None, limit: int = 100) -> list[Episode]:
        return [_row_to_episode(row) for row in self.store.episodes(session, limit)]

    def reconstruct(self, session: str, limit: int = 200) -> list[Episode]:
        """Chronological reconstruction of a session, oldest first."""
        return list(reversed(self.timeline(session, limit)))

    def compress(self, session: str, max_items: int = 8) -> str:
        """Semantic compression: drop near-duplicates, keep salient recent items."""
        episodes = self.reconstruct(session, limit=500)
        if not episodes:
            return ""

        kept: list[Episode] = []
        seen_tokens: list[set[str]] = []
        for episode in episodes:
            tokens = set(episode.content.lower().split())
            if any(_jaccard(tokens, prev) > 0.8 for prev in seen_tokens):
                continue
            seen_tokens.append(tokens)
            kept.append(episode)

        now = time.time()
        def weight(e: Episode) -> float:
            age_h = max(0.0, (now - e.ts) / 3600.0)
            return e.salience + 0.5 / (1.0 + age_h)

        top = sorted(kept, key=weight, reverse=True)[:max_items]
        top.sort(key=lambda e: e.ts)
        lines = [f"[{time.strftime('%H:%M:%S', time.localtime(e.ts))}] {e.actor}/{e.kind}: {e.content}" for e in top]
        return "\n".join(lines)


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _row_to_episode(row: Any) -> Episode:
    return Episode(
        id=row["id"],
        ts=row["ts"],
        session=row["session"],
        actor=row["actor"],
        kind=row["kind"],
        content=row["content"],
        salience=row["salience"],
        meta=json.loads(row["meta"] or "{}"),
    )
