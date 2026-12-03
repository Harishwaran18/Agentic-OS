"""Append-only, hash-chained audit log.

Each entry commits to its predecessor, so deleting or editing any historical
record breaks verification for every later entry.  The log is the evidence
trail behind every autonomous decision the explainability layer reports.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class AuditEntry:
    seq: int
    ts: float
    principal: str
    action: str
    resource: str
    decision: str
    detail: dict[str, Any] = field(default_factory=dict)
    prev_hash: str = ""
    entry_hash: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


GENESIS = "0" * 64


class AuditLog:
    def __init__(self, path: Path | str | None = None, max_memory: int = 20000) -> None:
        self.path = Path(path) if path else None
        self._entries: list[AuditEntry] = []
        self._lock = threading.RLock()
        self._max_memory = max_memory
        if self.path and self.path.exists():
            self._load()

    def _load(self) -> None:
        assert self.path is not None
        for line in self.path.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            self._entries.append(AuditEntry(**data))

    def append(
        self,
        principal: str,
        action: str,
        resource: str,
        decision: str,
        detail: dict[str, Any] | None = None,
    ) -> AuditEntry:
        with self._lock:
            prev_hash = self._entries[-1].entry_hash if self._entries else GENESIS
            seq = len(self._entries) + 1
            entry = AuditEntry(
                seq=seq,
                ts=time.time(),
                principal=principal,
                action=action,
                resource=resource,
                decision=decision,
                detail=detail or {},
                prev_hash=prev_hash,
            )
            entry_hash = _hash_entry(entry)
            entry = AuditEntry(**{**entry.as_dict(), "entry_hash": entry_hash})
            self._entries.append(entry)
            if len(self._entries) > self._max_memory:
                del self._entries[: len(self._entries) - self._max_memory]
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry.as_dict(), separators=(",", ":")) + "\n")
            return entry

    def entries(self, limit: int = 100) -> list[AuditEntry]:
        with self._lock:
            return self._entries[-limit:]

    def verify(self) -> tuple[bool, int]:
        """Return (intact, first_bad_seq).  Seq 0 means the whole chain is valid."""
        with self._lock:
            entries = list(self._entries)
        prev = GENESIS
        for entry in entries:
            if entry.prev_hash != prev or entry.entry_hash != _hash_entry(entry):
                return False, entry.seq
            prev = entry.entry_hash
        return True, 0

    def count(self) -> int:
        with self._lock:
            return len(self._entries)


def _hash_entry(entry: AuditEntry) -> str:
    material = json.dumps(
        {
            "seq": entry.seq,
            "ts": round(entry.ts, 6),
            "principal": entry.principal,
            "action": entry.action,
            "resource": entry.resource,
            "decision": entry.decision,
            "detail": entry.detail,
            "prev_hash": entry.prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
