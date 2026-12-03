"""AetherRuntime — the public entry point.

    from aether import AetherRuntime
    rt = AetherRuntime(); rt.start(); rt.ask("summarise report.md")

The runtime owns every subsystem, wires them together once, and exposes a
small surface: ``ask``, ``status``, ``health``, ``explain``, sync, plugins and
updates.  It is safe to start twice and safe to stop twice.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

from aether import __codename__, __version__
from aether.agents.base import AgentContext
from aether.agents.builtins import default_agents
from aether.agents.orchestrator import OrchestrationResult, Orchestrator
from aether.agents.registry import AgentRegistry
from aether.config import Settings
from aether.core.events import EventBus
from aether.core.kernel_bus import KernelBridge
from aether.core.platform import PlatformInfo, platform_info
from aether.hal import HALManager
from aether.memory import MemorySystem
from aether.memory.sync import export_bundle, import_bundle
from aether.nlu.dialogue import ClarificationQuestion, DialogueSession
from aether.nlu.interpreter import NLInterpreter
from aether.runtime.maintenance import PredictiveMaintenance
from aether.runtime.resources import ResourceManager
from aether.runtime.sandbox import Sandbox
from aether.runtime.scheduler import RLScheduler
from aether.runtime.selfheal import demo_stack
from aether.security.manager import SecurityManager
from aether.security.zerotrust import Principal
from aether.sdk.marketplace import Marketplace
from aether.update.manager import Release, UpdateManager


@dataclass
class Session:
    id: str
    device: str
    created: float = field(default_factory=time.time)
    turns: int = 0
    last_intent: str = ""
    last_confidence: float = 0.0
    pending: DialogueSession | None = None
    last_result: "AskResult | None" = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "device": self.device,
            "created": self.created,
            "turns": self.turns,
            "last_intent": self.last_intent,
            "last_confidence": round(self.last_confidence, 3),
            "awaiting_clarification": self.pending is not None,
        }


@dataclass
class AskResult:
    ok: bool
    kind: str
    text: str
    output: Any = None
    confidence: float = 0.0
    intent: str = ""
    language: str = "en"
    explanation: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    alternatives: list[tuple[str, float]] = field(default_factory=list)
    pending_approval: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: float = 0.0
    session_id: str = ""
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "kind": self.kind,
            "text": self.text,
            "output": self.output,
            "confidence": round(self.confidence, 3),
            "intent": self.intent,
            "language": self.language,
            "explanation": self.explanation,
            "steps": self.steps,
            "alternatives": [(name, round(score, 3)) for name, score in self.alternatives],
            "pending_approval": self.pending_approval,
            "latency_ms": round(self.latency_ms, 2),
            "session_id": self.session_id,
            "error": self.error,
        }


class AetherRuntime:
    def __init__(
        self,
        settings: Settings | None = None,
        platform: PlatformInfo | None = None,
        session_id: str | None = None,
        auto_start: bool = False,
    ) -> None:
        self.settings = settings or Settings.load()
        self.platform = platform or platform_info()
        self.session_id = session_id or f"s-{uuid.uuid4().hex[:12]}"
        self.started = False
        self.start_time = 0.0
        self.sessions: dict[str, Session] = {}
        if auto_start:
            self.start()

    # -- lifecycle --------------------------------------------------------
    def start(self) -> "AetherRuntime":
        if self.started:
            return self
        self.platform.ensure_roots()
        self.settings.resolve(self.platform.roots)
        self.settings.ensure_dirs()

        self.bus = EventBus()
        self.memory = MemorySystem(self.settings.db_path)
        self.security = SecurityManager(self.settings.audit_path)
        self.kernel = KernelBridge(self.platform.adapter)
        self.sandbox = Sandbox(self.settings.sandbox_root)
        self.resources = ResourceManager()
        self.hal = HALManager(power_mode=self.settings.extra.get("power_mode", "balanced"))
        self.scheduler = RLScheduler(seed=self.settings.seed)
        self.scheduler.learn(episodes=int(self.settings.extra.get("scheduler_episodes", 60)))
        self.selfheal, self.faults = demo_stack()
        self.maintenance = PredictiveMaintenance()
        self.marketplace = Marketplace(self.settings.data_dir / "plugins")
        self.updater = UpdateManager(
            current_version=__version__,
            state_dir=self.settings.data_dir / "updates",
            health_fn=self._update_health,
        )

        self.registry = AgentRegistry(default_agents())
        self.marketplace.load_agents(self.registry)
        self.orchestrator = Orchestrator("aether", self.registry, self.memory, self.security, self.bus)
        self._spawn_children()

        self.interpreter = NLInterpreter(
            language=self.settings.language,
            budget_ms=self.settings.intent_budget_ms,
            memory=self.memory,
        )
        self.principal = Principal("agent:orchestrator", trust=0.9, autonomy=self.settings.autonomy)
        self.device_id = self.settings.extra.get("device_id") or self._derive_device_id()
        self.sessions[self.session_id] = Session(self.session_id, self.device_id)

        self._seed_demo_faults()
        self.selfheal.run_cycle()
        self.start_time = time.time()
        self.started = True
        self.bus.publish("runtime.started", version=__version__, platform=self.platform.name)
        return self

    def stop(self) -> None:
        if not self.started:
            return
        self.bus.publish("runtime.stopping", version=__version__)
        try:
            self.memory.close()
        finally:
            self.started = False

    def __enter__(self) -> "AetherRuntime":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    # -- primary API ------------------------------------------------------
    def ask(self, text: str, approve: bool | None = None, session_id: str | None = None) -> AskResult:
        self._require_started()
        started = time.perf_counter()
        session = self._session(session_id)
        if approve is None:
            approve = self.settings.autonomy == "autonomous" or bool(self.settings.extra.get("auto_approve"))
        ctx = self._context(session, approve=approve)

        interp, question = self._interpret(session, text)
        if interp.intent not in {"recall", "explain"}:
            self.memory.record(session.id, "user", "request", text, salience=0.7)
        if question is not None:
            return AskResult(
                ok=True,
                kind="clarification",
                text=question.render(),
                output={"slot": question.slot, "options": question.options},
                confidence=interp.confidence,
                intent=interp.intent,
                language=interp.language,
                explanation=interp.explanation,
                latency_ms=(time.perf_counter() - started) * 1000,
                session_id=session.id,
            )

        if interp.intent == "explain":
            previous = session.last_result
            if previous is None:
                return self._finish(
                    session,
                    AskResult(
                        ok=False,
                        kind="answer",
                        text="There is nothing to explain yet.",
                        intent=interp.intent,
                        language=interp.language,
                        session_id=session.id,
                    ),
                    started,
                )
            return self._finish(
                session,
                AskResult(
                    ok=True,
                    kind="explanation",
                    text=previous.explanation,
                    output=previous.as_dict(),
                    confidence=previous.confidence,
                    intent=interp.intent,
                    language=interp.language,
                    explanation="replayed the reasoning trace of the previous request",
                    steps=previous.steps,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    session_id=session.id,
                ),
                started,
            )

        result = self.orchestrator.handle(text, interp, ctx)
        ask_result = self._to_ask_result(result, session)
        self._observe(session, interp, result)
        return self._finish(session, ask_result, started)

    def status(self) -> dict[str, Any]:
        self._require_started()
        return {
            "version": __version__,
            "codename": __codename__,
            "platform": self.platform.as_dict(),
            "device_id": self.device_id,
            "uptime_s": round(time.time() - self.start_time, 1),
            "autonomy": self.settings.autonomy,
            "sessions": [session.as_dict() for session in self.sessions.values()],
            "memory": self.memory.stats(),
            "security": self.security.status(),
            "kernel": {
                "transport": asdict(self.platform.adapter.kernel_transport()),
                "channels": self.kernel.stats(),
            },
            "hal": self.hal.status(),
            "resources": self.resources.stats(),
            "scheduler": self.scheduler.stats(),
            "selfheal": self.selfheal.health(),
            "agents": self.registry.stats(),
            "orchestrator": self.orchestrator.stats(),
            "interpreter": self.interpreter.stats(),
            "marketplace": {
                "installed": len(self.marketplace.installed()),
                "revenue": self.marketplace.revenue_report(),
            },
            "updates": self.updater.status(),
        }

    def health(self) -> dict[str, Any]:
        self._require_started()
        audit_ok, first_bad_seq = self.security.verify_audit()
        formal = self.security.verify_formal()
        channel = self.kernel.stats()["request"]
        p99_ms = channel.get("p99_us", 0.0) / 1000.0
        pressure = self.resources.pressure_index()
        healing = self.selfheal.health()
        unhealthy = [name for name, state in healing["components"].items() if not state["healthy"]]
        components = {
            "audit_chain": {"ok": audit_ok, "entries": self.security.audit.count(), "first_bad_seq": first_bad_seq},
            "formal_model": {"ok": formal.ok, "states": formal.states_explored},
            "kernel_channel": {
                "ok": p99_ms < 5.0 and channel.get("rejected", 0) == 0,
                "p99_ms": round(p99_ms, 4),
                "sent": channel.get("sent", 0),
                "verified": channel.get("verified", 0),
            },
            "resource_pressure": {"ok": pressure < 0.9, "index": round(pressure, 3)},
            "self_healing": {
                "ok": not unhealthy and healing["escalated"] == 0,
                "unhealthy": unhealthy,
                "incidents": healing["incidents"],
                "recovered": healing["recovered"],
            },
        }
        return {
            "ok": all(component["ok"] for component in components.values()),
            "components": components,
            "timestamp": time.time(),
        }

    def explain(self, result: AskResult | OrchestrationResult | None = None) -> str:
        return "" if result is None else result.explanation

    # -- plugins and updates ---------------------------------------------
    def catalogue(self) -> list[dict[str, Any]]:
        self._require_started()
        return self.marketplace.catalogue()

    def install_plugin(self, listing_id: str) -> dict[str, Any]:
        self._require_started()
        result = self.marketplace.install(listing_id)
        if result.get("ok"):
            self.marketplace.load_agents(self.registry)
            self.bus.publish("plugin.installed", listing=listing_id)
        return result

    def propose_patch(self, source: str, description: str, critical: bool = False) -> dict[str, Any]:
        self._require_started()
        return self.updater.propose_patch(source, description, critical=critical).as_dict()

    def apply_patch(self, patch_id: str, approve: bool = False) -> dict[str, Any]:
        self._require_started()
        patch = self.updater.patches.get(patch_id)
        if patch is None:
            return {"ok": False, "reason": "unknown patch"}
        return self.updater.apply_patch(patch, approve=approve)

    def rollout(self, version: str, notes: str = "") -> dict[str, Any]:
        self._require_started()
        release = Release(version=version, notes=notes)
        self.updater.publish(release)
        staged = self.updater.stage(release)
        if not staged.get("ok"):
            return staged
        return self.updater.rollout(release)

    # -- cross-device sync ------------------------------------------------
    def export_state(self) -> str:
        self._require_started()
        return export_bundle(self.memory.store, self.device_id).to_json()

    def import_state(self, raw: str) -> dict[str, int]:
        self._require_started()
        from aether.memory.sync import SyncBundle

        imported = import_bundle(self.memory.store, SyncBundle.from_json(raw))
        self.bus.publish("state.imported", counts=imported)
        return imported

    # -- internals --------------------------------------------------------
    def _session(self, session_id: str | None) -> Session:
        sid = session_id or self.session_id
        if sid not in self.sessions:
            self.sessions[sid] = Session(sid, self.device_id)
        return self.sessions[sid]

    def _interpret(self, session: Session, text: str) -> tuple[Any, ClarificationQuestion | None]:
        if session.pending is not None:
            interp = session.pending.answer(text)
            if not session.pending.done:
                return interp, session.pending.next_question()
            session.pending = None
            return interp, None

        interp, dialogue = self.interpreter.begin(text)
        if dialogue is not None and not dialogue.done:
            session.pending = dialogue
            return interp, dialogue.next_question()
        return interp, None

    def _context(self, session: Session, approve: bool) -> AgentContext:
        return AgentContext(
            session_id=session.id,
            principal=self.principal,
            memory=self.memory,
            sandbox=self.sandbox,
            security=self.security,
            kernel=self.kernel,
            hal=self.hal,
            resources=self.resources,
            bus=self.bus,
            settings=self.settings,
            approve=(lambda request: True) if approve else None,
            extra={
                "selfheal": self.selfheal,
                "interpreter": self.interpreter,
                "agent_registry": self.registry,
                "marketplace": self.marketplace,
                "sub_orchestrators": self.orchestrator.children,
            },
        )

    def _to_ask_result(self, result: OrchestrationResult, session: Session) -> AskResult:
        kind = "approval" if result.pending_approval else "answer"
        return AskResult(
            ok=result.ok,
            kind=kind,
            text=self._render(result.output) if result.ok else (result.error or "request failed"),
            output=result.output,
            confidence=result.confidence,
            intent=result.intent,
            language=result.language,
            explanation=result.explanation,
            steps=result.steps,
            alternatives=result.alternatives,
            pending_approval=result.pending_approval,
            latency_ms=result.latency_ms,
            session_id=session.id,
            error=result.error,
        )

    def _finish(self, session: Session, result: AskResult, started: float) -> AskResult:
        result.latency_ms = result.latency_ms or (time.perf_counter() - started) * 1000
        session.turns += 1
        session.last_intent = result.intent
        session.last_confidence = result.confidence
        if result.kind in ("answer", "explanation"):
            session.last_result = result
        return result

    def _observe(self, session: Session, interp: Any, result: OrchestrationResult) -> None:
        alert = self.security.anomaly.observe(
            self.principal.id,
            interp.intent,
            {
                "latency_ms": result.latency_ms,
                "steps": float(len(result.steps)),
                "confidence": result.confidence,
                "backtracks": float(result.backtracks),
            },
        )
        if alert is not None:
            self.bus.publish("security.anomaly", score=alert.score, severity=alert.severity)
        self.bus.publish(
            "request.completed",
            session=session.id,
            intent=interp.intent,
            ok=result.ok,
            confidence=result.confidence,
        )

    def _spawn_children(self) -> None:
        research = [self.registry.get(name) for name in ("research", "text", "files")]
        ops = [self.registry.get(name) for name in ("system", "data", "memory")]
        self.orchestrator.spawn("research", [agent for agent in research if agent])
        self.orchestrator.spawn("ops", [agent for agent in ops if agent])

    def _seed_demo_faults(self) -> None:
        for component in self.selfheal.components.values():
            if component.tier == "app" and component.name.endswith("shell"):
                self.faults[component.name.split(".")[0]] = True

    def _derive_device_id(self) -> str:
        seed = f"{self.platform.name}:{self.settings.data_dir}".encode()
        return f"{self.platform.name}-{hashlib.sha256(seed).hexdigest()[:8]}"  # noqa: E501

    def _update_health(self, cohort: float) -> dict[str, Any]:
        if not self.started:
            return {"ok": True, "cohort": cohort}
        report = self.health()
        return {
            "ok": report["ok"],
            "cohort": cohort,
            "pressure": report["components"]["resource_pressure"]["index"],
        }

    def _require_started(self) -> None:
        if not self.started:
            raise RuntimeError("runtime is not started; call start() first")

    @staticmethod
    def _render(output: Any) -> str:
        if output is None:
            return ""
        if isinstance(output, str):
            return output
        if isinstance(output, dict):
            for key in ("summary", "message", "text", "statement"):
                if isinstance(output.get(key), str):
                    return output[key]
            if "expression" in output and "value" in output:
                return f"{output['expression']} = {output['value']}"
            if "hits" in output:
                hits = output["hits"]
                if not hits:
                    return "No matching memories."
                return "\n".join(
                    f"- [{hit.get('kind', 'memory')}] {hit.get('text', '')} ({hit.get('score', 0):.2f})"
                    for hit in hits[:5]
                )
            if "agents" in output:
                return "Available agents: " + ", ".join(agent["name"] for agent in output["agents"])
            if "incidents" in output and not output["incidents"]:
                return "All components healthy; no incidents."
        return json.dumps(output, indent=2, default=str)[:4000]
