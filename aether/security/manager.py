"""One facade the rest of the runtime uses for every security decision."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aether.security.anomaly import BehavioralAnomalyDetector
from aether.security.audit import AuditLog
from aether.security.crypto import Handshake, SecureSession, fingerprint
from aether.security.verification import VerificationResult, verify_security_model
from aether.security.zerotrust import Decision, PolicyEngine, Principal, Risk, default_policy


@dataclass
class Peer:
    peer_id: str
    public_key: bytes
    session: SecureSession


class SecurityManager:
    def __init__(self, audit_path: Path | str | None = None, policy: PolicyEngine | None = None) -> None:
        self.policy = policy or default_policy()
        self.audit = AuditLog(audit_path)
        self.anomaly = BehavioralAnomalyDetector()
        self._peers: dict[str, Peer] = {}

    # -- authorization ----------------------------------------------------
    def authorize(
        self,
        principal: Principal | str,
        action: str,
        resource: str,
        risk: Risk | str | int = Risk.LOW,
        layer: str = "agent",
        autonomy: str | None = None,
        context: dict[str, float] | None = None,
    ) -> Decision:
        decision = self.policy.authorize(principal, action, resource, risk, layer, autonomy)
        principal_id = principal.id if isinstance(principal, Principal) else principal
        self.audit.append(
            principal_id,
            action,
            resource,
            "allow" if decision.allow else "deny",
            {
                "risk": Risk.parse(risk).name,
                "layer": layer,
                "reason": decision.reason,
                "requires_approval": decision.requires_approval,
            },
        )
        if context:
            alert = self.anomaly.observe(principal_id, action, context)
            if alert is not None:
                self.audit.append(
                    principal_id,
                    "anomaly.detected",
                    resource,
                    "alert",
                    {"score": alert.score, "feature": alert.feature, "severity": alert.severity},
                )
        return decision

    def enforce(self, *args: Any, **kwargs: Any) -> Decision:
        decision = self.authorize(*args, **kwargs)
        decision.raise_for_status(
            args[0].id if args and isinstance(args[0], Principal) else (args[0] if args else "?"),
            args[1] if len(args) > 1 else kwargs.get("action", "?"),
        )
        return decision

    # -- agent-to-agent sessions ------------------------------------------
    def open_session(self, peer_id: str, peer_public: bytes, private_key: bytes | None = None) -> SecureSession:
        private, _ = Handshake.initiate()
        session = Handshake.complete(private_key or private, peer_public)
        self._peers[peer_id] = Peer(peer_id, peer_public, session)
        self.audit.append(
            "security",
            "a2a.session.open",
            peer_id,
            "allow",
            {"peer_fingerprint": fingerprint(peer_public)},
        )
        return session

    def session(self, peer_id: str) -> SecureSession | None:
        peer = self._peers.get(peer_id)
        return peer.session if peer else None

    def peers(self) -> list[dict[str, Any]]:
        return [
            {"peer": p.peer_id, "fingerprint": fingerprint(p.public_key), "sent": p.session.sent, "received": p.session.received}
            for p in self._peers.values()
        ]

    # -- assurance --------------------------------------------------------
    def verify_audit(self) -> tuple[bool, int]:
        return self.audit.verify()

    def verify_formal(self) -> VerificationResult:
        return verify_security_model()

    def status(self) -> dict[str, Any]:
        intact, bad_seq = self.audit.verify()
        return {
            "policy_rules": len(self.policy.rules()),
            "decisions": dict(self.policy.decisions),
            "audit_entries": self.audit.count(),
            "audit_intact": intact,
            "audit_first_bad_seq": bad_seq,
            "anomaly": self.anomaly.summary(),
            "peers": len(self._peers),
        }
