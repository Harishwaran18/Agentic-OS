"""Controlled evolution: signed releases, staged rollout, verified patches.

Nothing here executes generated code.  A patch is verified, staged on disk,
and only becomes active after the rollout gates pass; rollback is a file
removal plus a recorded event, so it is always available.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from aether.update.verify import PatchVerification, verify_patch


class UpdateError(ValueError):
    pass


def parse_version(version: str) -> tuple[int, ...]:
    core = re.split(r"[-+]", version.strip().lstrip("v"))[0]
    parts = []
    for piece in core.split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _canonical(release: "Release") -> bytes:
    return json.dumps(
        {
            "version": release.version,
            "channel": release.channel,
            "artifact_hash": release.artifact_hash,
            "notes": release.notes,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


@dataclass
class Release:
    version: str
    channel: str = "stable"
    notes: str = ""
    artifact_hash: str = ""
    signature: str = ""
    cohorts: tuple[float, ...] = (0.05, 0.25, 1.0)
    critical: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "channel": self.channel,
            "notes": self.notes,
            "artifact_hash": self.artifact_hash,
            "cohorts": list(self.cohorts),
            "critical": self.critical,
            "signed": bool(self.signature),
        }


@dataclass
class Patch:
    id: str
    target: str
    description: str
    source: str
    critical: bool = False
    status: str = "proposed"
    verification: PatchVerification | None = None
    created: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "target": self.target,
            "description": self.description,
            "critical": self.critical,
            "status": self.status,
            "created": self.created,
            "verification": self.verification.as_dict() if self.verification else None,
        }


class UpdateManager:
    def __init__(
        self,
        current_version: str = "0.9.0",
        key: bytes | None = None,
        state_dir: Path | str | None = None,
        health_fn: Callable[[float], dict[str, Any]] | None = None,
    ) -> None:
        self.current_version = current_version
        self.key = key or b"aether-release-key"
        self.state_dir = Path(state_dir or ".aether/updates")
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.patch_dir = self.state_dir / "patches"
        self.patch_dir.mkdir(exist_ok=True)
        self.health_fn = health_fn or (lambda cohort: {"ok": True, "cohort": cohort})
        self.history: list[dict[str, Any]] = []
        self.releases: list[Release] = []
        self.patches: dict[str, Patch] = {}
        self.active_patch: str | None = None

    # -- releases ---------------------------------------------------------
    def sign(self, release: Release) -> Release:
        release.signature = hmac.new(self.key, _canonical(release), hashlib.sha256).hexdigest()
        return release

    def verify(self, release: Release) -> bool:
        expected = hmac.new(self.key, _canonical(release), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, release.signature)

    def publish(self, release: Release) -> dict[str, Any]:
        self.sign(release)
        self.releases.append(release)
        return {"ok": True, "release": release.as_dict()}

    def check(self) -> list[dict[str, Any]]:
        current = parse_version(self.current_version)
        available = [
            release
            for release in self.releases
            if parse_version(release.version) > current and self.verify(release)
        ]
        return [release.as_dict() for release in sorted(available, key=lambda r: parse_version(r.version))]

    def stage(self, release: Release) -> dict[str, Any]:
        if not self.verify(release):
            return {"ok": False, "reason": "signature verification failed"}
        if parse_version(release.version) <= parse_version(self.current_version):
            return {"ok": False, "reason": "release is not newer than the running version"}
        payload = release.as_dict()
        payload["staged_at"] = time.time()
        (self.state_dir / f"release-{release.version}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return {"ok": True, "staged": release.version}

    def rollout(self, release: Release) -> dict[str, Any]:
        if not self.verify(release):
            return {"ok": False, "status": "rejected", "reason": "signature verification failed"}
        gates = []
        for cohort in release.cohorts:
            health = self.health_fn(cohort)
            gates.append({"cohort": cohort, "health": health})
            if not health.get("ok", False):
                self.history.append(
                    {"ts": time.time(), "kind": "rollback", "version": release.version, "cohort": cohort}
                )
                return {"ok": False, "status": "rolled_back", "gates": gates, "reason": "health gate failed"}
        self.current_version = release.version
        self.history.append({"ts": time.time(), "kind": "rollout", "version": release.version})
        return {"ok": True, "status": "deployed", "version": release.version, "gates": gates}

    # -- patches ----------------------------------------------------------
    def propose_patch(
        self, source: str, description: str, target: str = "core", critical: bool = False
    ) -> Patch:
        patch = Patch(
            id=f"patch-{uuid.uuid4().hex[:10]}",
            target=target,
            description=description,
            source=source,
            critical=critical,
        )
        patch.verification = verify_patch(source)
        self.patches[patch.id] = patch
        return patch

    def apply_patch(self, patch: Patch, approve: bool = False) -> dict[str, Any]:
        if patch.verification is None:
            patch.verification = verify_patch(patch.source)
        if not patch.verification.ok:
            patch.status = "rejected"
            return {"ok": False, "status": "rejected", "issues": patch.verification.as_dict()["issues"]}
        if patch.critical and not approve:
            patch.status = "pending_approval"
            return {"ok": False, "status": "pending_approval", "reason": "critical patch needs human approval"}

        path = self.patch_dir / f"{patch.id}.py"
        path.write_text(patch.source, encoding="utf-8")
        health = self.health_fn(1.0)
        if not health.get("ok", False):
            path.unlink(missing_ok=True)
            patch.status = "rolled_back"
            self.history.append({"ts": time.time(), "kind": "patch_rollback", "id": patch.id})
            return {"ok": False, "status": "rolled_back", "reason": "post-apply health gate failed"}

        previous = self.active_patch
        self.active_patch = patch.id
        patch.status = "applied"
        self.history.append({"ts": time.time(), "kind": "patch_applied", "id": patch.id, "previous": previous})
        return {
            "ok": True,
            "status": "applied",
            "id": patch.id,
            "path": str(path),
            "previous": previous,
            "metrics": patch.verification.metrics,
        }

    def rollback_patch(self, patch_id: str | None = None) -> dict[str, Any]:
        target = patch_id or self.active_patch
        if target is None:
            return {"ok": False, "reason": "no active patch"}
        patch = self.patches.get(target)
        if patch is not None:
            patch.status = "rolled_back"
        (self.patch_dir / f"{target}.py").unlink(missing_ok=True)
        self.active_patch = None
        self.history.append({"ts": time.time(), "kind": "patch_rolled_back", "id": target})
        return {"ok": True, "rolled_back": target}

    def status(self) -> dict[str, Any]:
        return {
            "version": self.current_version,
            "staged_releases": len(list(self.state_dir.glob("release-*.json"))),
            "patches": {pid: patch.status for pid, patch in self.patches.items()},
            "active_patch": self.active_patch,
            "history": self.history[-10:],
        }
