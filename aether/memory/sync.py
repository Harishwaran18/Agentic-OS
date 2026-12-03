"""Cross-device state synchronisation.

A bundle is a portable, mergeable snapshot of all three memory types.  Merge
is last-writer-wins per record, which is enough for the common case of one
user moving between phone, laptop and cloud while remaining fully offline
capable.  Conflict-free ordering is deterministic, so two devices that merge
the same bundles in any order converge to the same state.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any

from aether.memory.store import MemoryStore

BUNDLE_VERSION = 1


@dataclass
class SyncBundle:
    device: str
    created: float = field(default_factory=time.time)
    version: int = BUNDLE_VERSION
    episodes: list[dict[str, Any]] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    skills: list[dict[str, Any]] = field(default_factory=list)

    def to_json(self, indent: int | None = None) -> str:
        return json.dumps(asdict(self), indent=indent, sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> "SyncBundle":
        data = json.loads(raw)
        if data.get("version") != BUNDLE_VERSION:
            raise ValueError(f"unsupported bundle version {data.get('version')!r}")
        return cls(**data)


def export_bundle(store: MemoryStore, device: str) -> SyncBundle:
    episodes = []
    for row in store.episodes(limit=100000):
        episodes.append(
            {
                "id": row["id"],
                "ts": row["ts"],
                "session": row["session"],
                "actor": row["actor"],
                "kind": row["kind"],
                "content": row["content"],
                "salience": row["salience"],
                "meta": json.loads(row["meta"] or "{}"),
                "embedding": base64.b64encode(row["embedding"]).decode("ascii"),
            }
        )
    facts = [
        {
            "subject": r["subject"],
            "predicate": r["predicate"],
            "object": r["object"],
            "confidence": r["confidence"],
            "source": r["source"],
            "ts": r["ts"],
        }
        for r in store.query_facts(limit=100000)
    ]
    skills = [
        {
            "name": r["name"],
            "description": r["description"],
            "steps": json.loads(r["steps"]),
            "success": r["success"],
            "failure": r["failure"],
            "version": r["version"],
            "updated": r["updated"],
        }
        for r in store.skills(limit=100000)
    ]
    return SyncBundle(device=device, episodes=episodes, facts=facts, skills=skills)


def import_bundle(store: MemoryStore, bundle: SyncBundle) -> dict[str, int]:
    imported = {"episodes": 0, "facts": 0, "skills": 0}
    for episode in bundle.episodes:
        existing_ts = store.episode_ts(episode["id"])
        if existing_ts is None or episode["ts"] > existing_ts:
            store.insert_episode(
                episode["id"],
                episode["session"],
                episode["actor"],
                episode["kind"],
                episode["content"],
                base64.b64decode(episode["embedding"]),
                episode["salience"],
                episode["meta"],
                ts=episode["ts"],
            )
            imported["episodes"] += 1

    for fact in bundle.facts:
        store.upsert_fact(
            fact["subject"], fact["predicate"], fact["object"], fact["confidence"], fact["source"]
        )
        imported["facts"] += 1

    for skill in bundle.skills:
        current = store.skill_updated(skill["name"])
        if current is None or skill["updated"] > current:
            from aether.memory.embeddings import embed, to_bytes

            store.upsert_skill(
                skill["name"],
                skill["description"],
                skill["steps"],
                to_bytes(embed(f"{skill['name']} {skill['description']} {' '.join(skill['steps'])}")),
                skill["success"],
                skill["failure"],
                skill["version"],
            )
            imported["skills"] += 1

    return imported
