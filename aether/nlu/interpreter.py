"""Front door for natural language: budgeted, cached, measurable."""

from __future__ import annotations

import time
from collections import OrderedDict
from typing import Any

from aether.nlu.dialogue import ClarificationDialogue, DialogueSession
from aether.nlu.intent import Interpretation, IntentParser


class NLInterpreter:
    def __init__(
        self,
        language: str = "auto",
        budget_ms: float = 100.0,
        memory: Any | None = None,
        cache_size: int = 256,
    ) -> None:
        self.parser = IntentParser(language=language)
        self.dialogue = ClarificationDialogue(memory)
        self.budget_ms = budget_ms
        self._cache: OrderedDict[str, Interpretation] = OrderedDict()
        self._cache_size = cache_size
        self._latencies: list[float] = []
        self.hits = 0
        self.misses = 0

    def interpret(self, text: str, language: str | None = None) -> Interpretation:
        key = f"{language or 'auto'}::{text.strip().lower()}"
        started = time.perf_counter()
        cached = self._cache.get(key)
        if cached is not None:
            self.hits += 1
            self._cache.move_to_end(key)
            result = Interpretation(**{**cached.__dict__, "latency_ms": (time.perf_counter() - started) * 1000})
            return result

        self.misses += 1
        result = self.parser.parse(text, language)
        elapsed_ms = (time.perf_counter() - started) * 1000
        result.latency_ms = elapsed_ms
        result.degraded = elapsed_ms > self.budget_ms
        self._latencies.append(elapsed_ms)
        if len(self._latencies) > 2048:
            del self._latencies[:1024]
        self._cache[key] = result
        if len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return result

    def begin(self, text: str, language: str | None = None) -> tuple[Interpretation, DialogueSession | None]:
        """Interpret, and open a dialogue session when slots are missing."""
        interp = self.interpret(text, language)
        if interp.missing and interp.confidence >= 0.3:
            return interp, DialogueSession(interp, self.dialogue, self.parser)
        return interp, None

    def stats(self) -> dict[str, Any]:
        latencies = sorted(self._latencies)
        def pct(p: float) -> float:
            if not latencies:
                return 0.0
            return latencies[min(len(latencies) - 1, int(p / 100 * (len(latencies) - 1)))]

        total = self.hits + self.misses
        return {
            "parses": total,
            "cache_hits": self.hits,
            "cache_hit_rate": round(self.hits / total, 3) if total else 0.0,
            "p50_ms": round(pct(50), 3),
            "p95_ms": round(pct(95), 3),
            "p99_ms": round(pct(99), 3),
            "budget_ms": self.budget_ms,
            "within_budget": pct(99) <= self.budget_ms,
        }
