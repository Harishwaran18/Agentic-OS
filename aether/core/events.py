"""In-process event bus with bounded replay and per-topic metrics.

The bus is deliberately synchronous and allocation-light: the hot path is a
dictionary lookup plus a list iteration, which keeps publish latency in the
low microseconds and therefore inside the natural-language <100 ms budget.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque


@dataclass(frozen=True, slots=True)
class Event:
    topic: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)
    seq: int = 0


Handler = Callable[[Event], None]


class EventBus:
    """Topic-based pub/sub with wildcard support and a replay ring buffer."""

    def __init__(self, replay: int = 512) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)
        self._replay: Deque[Event] = deque(maxlen=replay)
        self._lock = threading.RLock()
        self._seq = 0
        self.counters: dict[str, int] = defaultdict(int)

    def subscribe(self, topic: str, handler: Handler) -> Callable[[], None]:
        with self._lock:
            self._handlers[topic].append(handler)
        return lambda: self.unsubscribe(topic, handler)

    def unsubscribe(self, topic: str, handler: Handler) -> None:
        with self._lock:
            if handler in self._handlers.get(topic, []):
                self._handlers[topic].remove(handler)

    def publish(self, topic: str, **payload: Any) -> Event:
        with self._lock:
            self._seq += 1
            event = Event(topic=topic, payload=payload, seq=self._seq)
            self._replay.append(event)
            handlers = list(self._handlers.get(topic, ()))
            if "*" in self._handlers:
                handlers.extend(self._handlers["*"])
            self.counters[topic] += 1
        for handler in handlers:
            try:
                handler(event)
            except Exception:  # a broken subscriber must not break the bus
                self.counters["__handler_errors__"] += 1
        return event

    def replay(self, topic: str | None = None, limit: int = 50) -> list[Event]:
        with self._lock:
            events = [e for e in self._replay if topic is None or e.topic == topic]
        return events[-limit:]

    def stats(self) -> dict[str, int]:
        with self._lock:
            return dict(self.counters)
