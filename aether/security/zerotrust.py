"""Zero-trust authorization at every layer.

No caller is implicitly trusted: every action carries a principal, a layer, a
resource and a risk tier, and is denied unless an explicit capability rule
covers it.  High-risk actions in supervised autonomy produce an approval
obligation instead of a silent allow — that obligation is what the
human-in-the-loop gate consumes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from fnmatch import fnmatch
from typing import Any

from aether.core.errors import CapabilityDenied

LAYERS = ("app", "service", "agent", "network", "kernel")


class Risk(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4

    @classmethod
    def parse(cls, value: str | int | "Risk") -> "Risk":
        if isinstance(value, Risk):
            return value
        if isinstance(value, int):
            return cls(value)
        return cls[value.upper()]


@dataclass(frozen=True, slots=True)
class CapabilityRule:
    principal: str
    action: str
    resource: str
    layer: str = "*"
    max_risk: Risk = Risk.LOW
    note: str = ""


@dataclass(frozen=True, slots=True)
class Decision:
    allow: bool
    reason: str
    requires_approval: bool = False
    obligations: tuple[str, ...] = ()
    rule: CapabilityRule | None = None

    def raise_for_status(self, principal: str, action: str) -> None:
        if not self.allow:
            raise CapabilityDenied(principal, action, self.reason)


@dataclass
class Principal:
    id: str
    kind: str = "agent"
    trust: float = 0.5
    autonomy: str = "supervised"
    attestation: str = "unattested"
    labels: set[str] = field(default_factory=set)


class PolicyEngine:
    def __init__(self) -> None:
        self._rules: list[CapabilityRule] = []
        self._revoked: set[tuple[str, str, str]] = set()
        self.decisions = {"allow": 0, "deny": 0, "approval": 0}

    # -- administration ---------------------------------------------------
    def add_rule(self, rule: CapabilityRule) -> None:
        self._rules.append(rule)

    def grant(
        self,
        principal: str,
        action: str,
        resource: str,
        layer: str = "*",
        max_risk: Risk | str = Risk.LOW,
        note: str = "",
    ) -> CapabilityRule:
        rule = CapabilityRule(principal, action, resource, layer, Risk.parse(max_risk), note)
        self.add_rule(rule)
        return rule

    def revoke(self, principal: str, action: str, resource: str) -> None:
        self._revoked.add((principal, action, resource))

    def rules(self) -> list[CapabilityRule]:
        return list(self._rules)

    # -- enforcement ------------------------------------------------------
    def authorize(
        self,
        principal: Principal | str,
        action: str,
        resource: str,
        risk: Risk | str | int = Risk.LOW,
        layer: str = "agent",
        autonomy: str | None = None,
    ) -> Decision:
        if isinstance(principal, str):
            principal = Principal(id=principal)
        risk = Risk.parse(risk)
        autonomy = autonomy or principal.autonomy
        # Resource paths arrive with platform separators; match them uniformly.
        resource = str(resource).replace("\\", "/")

        if layer not in LAYERS and layer != "*":
            return self._decide(False, f"unknown layer {layer!r}")

        if (principal.id, action, resource) in self._revoked:
            return self._decide(False, "capability revoked")

        if principal.kind == "agent" and principal.attestation == "failed":
            return self._decide(False, "device attestation failed")

        matching = [
            rule
            for rule in self._rules
            if fnmatch(principal.id, rule.principal)
            and fnmatch(action, rule.action)
            and fnmatch(resource, rule.resource)
            and (rule.layer == "*" or rule.layer == layer)
        ]
        if not matching:
            return self._decide(False, "no capability covers this action (default deny)")

        best = max(matching, key=lambda r: int(r.max_risk))
        if risk > best.max_risk:
            return self._decide(False, f"risk {risk.name} exceeds capability ceiling {best.max_risk.name}")

        if principal.trust < 0.3:
            return self._decide(False, f"principal trust {principal.trust:.2f} below floor 0.30")

        requires_approval = risk >= Risk.HIGH and autonomy in ("suggest", "supervised")
        obligations: tuple[str, ...] = ()
        if requires_approval:
            obligations = ("human_approval",)
        elif risk >= Risk.HIGH:
            obligations = ("explain_decision", "record_audit")

        return self._decide(
            True,
            f"allowed by rule {best.principal}:{best.action}@{best.resource}",
            requires_approval=requires_approval,
            obligations=obligations,
            rule=best,
        )

    def enforce(self, *args: Any, **kwargs: Any) -> Decision:
        decision = self.authorize(*args, **kwargs)
        if not decision.allow:
            principal = args[0] if args else kwargs.get("principal", "?")
            action = args[1] if len(args) > 1 else kwargs.get("action", "?")
            raise CapabilityDenied(str(principal), str(action), decision.reason)
        return decision

    def _decide(
        self,
        allow: bool,
        reason: str,
        requires_approval: bool = False,
        obligations: tuple[str, ...] = (),
        rule: CapabilityRule | None = None,
    ) -> Decision:
        key = "allow" if allow and not requires_approval else ("approval" if allow else "deny")
        self.decisions[key] += 1
        return Decision(allow, reason, requires_approval, obligations, rule)


def default_policy() -> PolicyEngine:
    """Baseline capabilities shipped with the runtime."""
    engine = PolicyEngine()
    # Read-only introspection is broadly available to agents.
    engine.grant("agent:*", "fs.read", "*", layer="app", max_risk=Risk.LOW)
    engine.grant("agent:*", "fs.list", "*", layer="app", max_risk=Risk.LOW)
    engine.grant("agent:*", "memory.*", "*", layer="agent", max_risk=Risk.MEDIUM)
    engine.grant("agent:*", "kernel.probe", "*", layer="kernel", max_risk=Risk.LOW)
    engine.grant("agent:*", "hal.dispatch", "*", layer="service", max_risk=Risk.MEDIUM)
    # Writes stay inside the sandbox and need at least medium risk clearance.
    engine.grant("agent:*", "fs.write", "*/sandbox/*", layer="app", max_risk=Risk.MEDIUM)
    engine.grant("agent:*", "proc.spawn", "*/sandbox/*", layer="service", max_risk=Risk.HIGH)
    engine.grant("agent:*", "compute", "*", layer="app", max_risk=Risk.LOW)
    engine.grant("agent:*", "help.read", "*", layer="agent", max_risk=Risk.LOW)
    engine.grant("agent:*", "app.open", "*", layer="app", max_risk=Risk.MEDIUM)
    engine.grant("agent:*", "agent.delegate", "*", layer="agent", max_risk=Risk.MEDIUM)
    engine.grant("agent:*", "system.status", "*", layer="service", max_risk=Risk.LOW)
    engine.grant("agent:*", "system.heal", "*", layer="service", max_risk=Risk.HIGH)
    engine.grant("agent:*", "schedule.create", "*", layer="service", max_risk=Risk.MEDIUM)
    engine.grant("agent:*", "net.fetch", "https://*", layer="network", max_risk=Risk.HIGH)
    engine.grant("agent:*", "plugin.install", "*", layer="service", max_risk=Risk.HIGH)
    engine.grant("agent:*", "system.update", "*", layer="kernel", max_risk=Risk.CRITICAL)
    # The human operator can do everything, still audited.
    engine.grant("user:*", "*", "*", layer="*", max_risk=Risk.CRITICAL)
    return engine
