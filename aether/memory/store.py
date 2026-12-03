"""SQLite persistence for all three memory types.

One database file holds episodic events, semantic triples and procedural
skills.  SQLite is the right default for an OS core: it is in the standard
library on every target platform, crash-safe with WAL, and needs no daemon.
Large deployments swap the storage layer for an embedded vector index behind
the same repository interface.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS episodes (
    id        TEXT PRIMARY KEY,
    ts        REAL NOT NULL,
    session   TEXT NOT NULL,
    actor     TEXT NOT NULL,
    kind      TEXT NOT NULL,
    content   TEXT NOT NULL,
    embedding BLOB NOT NULL,
    salience  REAL NOT NULL DEFAULT 0.5,
    meta      TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_episodes_ts ON episodes(ts);
CREATE INDEX IF NOT EXISTS idx_episodes_session ON episodes(session);

CREATE TABLE IF NOT EXISTS facts (
    subject    TEXT NOT NULL,
    predicate  TEXT NOT NULL,
    object     TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    source     TEXT NOT NULL DEFAULT 'agent',
    ts         REAL NOT NULL,
    PRIMARY KEY (subject, predicate, object)
);
CREATE INDEX IF NOT EXISTS idx_facts_subject ON facts(subject);
CREATE INDEX IF NOT EXISTS idx_facts_predicate ON facts(predicate);
CREATE INDEX IF NOT EXISTS idx_facts_object ON facts(object);

CREATE TABLE IF NOT EXISTS skills (
    name        TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    steps       TEXT NOT NULL,
    success     INTEGER NOT NULL DEFAULT 0,
    failure     INTEGER NOT NULL DEFAULT 0,
    version     INTEGER NOT NULL DEFAULT 1,
    updated     REAL NOT NULL,
    embedding   BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id      TEXT PRIMARY KEY,
    ts      REAL NOT NULL,
    label   TEXT NOT NULL,
    payload TEXT NOT NULL
);
"""


class MemoryStore:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    # -- episodes ---------------------------------------------------------
    def insert_episode(
        self,
        episode_id: str,
        session: str,
        actor: str,
        kind: str,
        content: str,
        embedding: bytes,
        salience: float = 0.5,
        meta: dict[str, Any] | None = None,
        ts: float | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO episodes(id, ts, session, actor, kind, content, embedding, salience, meta)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    episode_id,
                    ts if ts is not None else time.time(),
                    session,
                    actor,
                    kind,
                    content,
                    embedding,
                    float(salience),
                    json.dumps(meta or {}, separators=(",", ":")),
                ),
            )
            self._conn.commit()

    def episodes(self, session: str | None = None, limit: int = 1000) -> list[sqlite3.Row]:
        query = "SELECT * FROM episodes"
        args: list[Any] = []
        if session:
            query += " WHERE session = ?"
            args.append(session)
        query += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return list(self._conn.execute(query, args))

    def episode_ts(self, episode_id: str) -> float | None:
        with self._lock:
            row = self._conn.execute("SELECT ts FROM episodes WHERE id=?", (episode_id,)).fetchone()
        return float(row["ts"]) if row else None

    def episode_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0])

    def sessions(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT DISTINCT session FROM episodes ORDER BY session").fetchall()
        return [r[0] for r in rows]

    # -- facts ------------------------------------------------------------
    def upsert_fact(
        self,
        subject: str,
        predicate: str,
        obj: str,
        confidence: float = 1.0,
        source: str = "agent",
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO facts(subject,predicate,object,confidence,source,ts) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(subject,predicate,object) DO UPDATE SET"
                " confidence=MAX(confidence, excluded.confidence), ts=excluded.ts",
                (subject, predicate, obj, float(confidence), source, time.time()),
            )
            self._conn.commit()

    def query_facts(
        self,
        subject: str | None = None,
        predicate: str | None = None,
        obj: str | None = None,
        limit: int = 500,
    ) -> list[sqlite3.Row]:
        clauses, args = [], []
        for column, value in (("subject", subject), ("predicate", predicate), ("object", obj)):
            if value is not None:
                clauses.append(f"{column} = ?")
                args.append(value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        args.append(limit)
        with self._lock:
            return list(
                self._conn.execute(
                    f"SELECT * FROM facts{where} ORDER BY confidence DESC, ts DESC LIMIT ?", args
                )
            )

    def fact_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0])

    def delete_fact(self, subject: str, predicate: str, obj: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM facts WHERE subject=? AND predicate=? AND object=?", (subject, predicate, obj)
            )
            self._conn.commit()

    # -- skills -----------------------------------------------------------
    def upsert_skill(
        self,
        name: str,
        description: str,
        steps: list[str],
        embedding: bytes,
        success: int = 0,
        failure: int = 0,
        version: int = 1,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO skills(name,description,steps,success,failure,version,updated,embedding)"
                " VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET"
                " description=excluded.description, steps=excluded.steps,"
                " success=excluded.success, failure=excluded.failure,"
                " version=excluded.version, updated=excluded.updated, embedding=excluded.embedding",
                (
                    name,
                    description,
                    json.dumps(steps),
                    int(success),
                    int(failure),
                    int(version),
                    time.time(),
                    embedding,
                ),
            )
            self._conn.commit()

    def skills(self, limit: int = 500) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute("SELECT * FROM skills ORDER BY name LIMIT ?", (limit,)))

    def skill_updated(self, name: str) -> float | None:
        with self._lock:
            row = self._conn.execute("SELECT updated FROM skills WHERE name=?", (name,)).fetchone()
        return float(row["updated"]) if row else None

    def bump_skill(self, name: str, success: bool) -> None:
        column = "success" if success else "failure"
        with self._lock:
            self._conn.execute(
                f"UPDATE skills SET {column}={column}+1, updated=? WHERE name=?", (time.time(), name)
            )
            self._conn.commit()

    # -- checkpoints ------------------------------------------------------
    def save_checkpoint(self, checkpoint_id: str, label: str, payload: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO checkpoints(id,ts,label,payload) VALUES (?,?,?,?)",
                (checkpoint_id, time.time(), label, json.dumps(payload, separators=(",", ":"))),
            )
            self._conn.commit()

    def load_checkpoint(self, checkpoint_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT payload FROM checkpoints WHERE id=?", (checkpoint_id,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def checkpoint_ids(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self._conn.execute("SELECT id FROM checkpoints ORDER BY ts DESC")]

    # -- maintenance ------------------------------------------------------
    def stats(self) -> dict[str, int]:
        return {
            "episodes": self.episode_count(),
            "facts": self.fact_count(),
            "skills": len(self.skills()),
            "checkpoints": len(self.checkpoint_ids()),
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
