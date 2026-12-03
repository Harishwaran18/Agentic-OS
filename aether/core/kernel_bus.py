"""Secure, performance-optimised channel between the AI engine and the kernel.

Every request is a fixed-layout frame authenticated with HMAC-SHA256 over
``seq | op | ts | payload``.  Sequence numbers are strictly monotonic, so a
replayed or reordered frame is rejected before it reaches a handler.  The
wire format is intentionally simple enough to mirror byte-for-byte in a C
kernel helper (see ``platform/windows/driver`` and ``platform/linux``).

Production backends swap :class:`SecureChannel` for the platform transport
(io_uring on Linux/Android, ALPC on Windows, Mach ports on macOS) while the
frame layout and the handler contract stay identical.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from aether.core.errors import KernelChannelError
from aether.platform_adapters import PlatformAdapter

_HEADER = struct.Struct("<QHII")  # seq, op_len, payload_len, ts_ms
_MAX_PAYLOAD = 1 << 20
_MAX_OP = 64


@dataclass(frozen=True, slots=True)
class Frame:
    seq: int
    op: str
    payload: bytes
    mac: bytes
    ts: float

    def wire_size(self) -> int:
        return _HEADER.size + len(self.op) + len(self.payload) + len(self.mac)


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    idx = min(len(ordered) - 1, int(round((pct / 100.0) * (len(ordered) - 1))))
    return ordered[idx]


class SecureChannel:
    """Authenticated, replay-resistant, in-order frame channel."""

    def __init__(self, key: bytes, name: str = "channel", history: int = 4096) -> None:
        if len(key) < 16:
            raise KernelChannelError("channel key must be at least 16 bytes")
        self.key = key
        self.name = name
        self._send_seq = 0
        self._recv_seq = 0
        self._history = history
        self._latencies: list[float] = []
        self._lock = threading.Lock()
        self.sent = 0
        self.verified = 0
        self.rejected = 0

    def _mac(self, seq: int, op: str, ts_ms: int, payload: bytes) -> bytes:
        material = _HEADER.pack(seq, len(op), len(payload), ts_ms) + op.encode() + payload
        return hmac.new(self.key, material, hashlib.sha256).digest()

    def seal(self, op: str, payload: bytes) -> Frame:
        op_bytes = op.encode()
        if not op_bytes or len(op_bytes) > _MAX_OP:
            raise KernelChannelError("invalid op length")
        if len(payload) > _MAX_PAYLOAD:
            raise KernelChannelError("payload exceeds frame budget")
        with self._lock:
            self._send_seq += 1
            seq = self._send_seq
        ts = time.time()
        ts_ms = int(ts * 1000) & 0xFFFFFFFF
        frame = Frame(seq=seq, op=op, payload=payload, mac=self._mac(seq, op, ts_ms, payload), ts=ts)
        with self._lock:
            self.sent += 1
        return frame

    def open(self, frame: Frame) -> bytes:
        with self._lock:
            expected = self._recv_seq + 1
            if frame.seq != expected:
                self.rejected += 1
                raise KernelChannelError(
                    f"{self.name}: sequence violation (got {frame.seq}, expected {expected})"
                )
            ts_ms = int(frame.ts * 1000) & 0xFFFFFFFF
            expected_mac = self._mac(frame.seq, frame.op, ts_ms, frame.payload)
            if not hmac.compare_digest(expected_mac, frame.mac):
                self.rejected += 1
                raise KernelChannelError(f"{self.name}: frame authentication failed")
            self._recv_seq = frame.seq
            self.verified += 1
        return frame.payload

    def record_latency(self, seconds: float) -> None:
        with self._lock:
            self._latencies.append(seconds)
            if len(self._latencies) > self._history:
                del self._latencies[: len(self._latencies) - self._history]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            latencies = list(self._latencies)
        return {
            "channel": self.name,
            "sent": self.sent,
            "verified": self.verified,
            "rejected": self.rejected,
            "p50_us": round(_percentile(latencies, 50) * 1e6, 1),
            "p99_us": round(_percentile(latencies, 99) * 1e6, 1),
        }


Handler = Callable[[dict[str, Any]], dict[str, Any]]


class KernelBridge:
    """AI-engine side of the kernel channel.

    Handlers model the in-kernel helper module.  In a real deployment they are
    RPC stubs over the platform transport; the contract is unchanged.
    """

    def __init__(self, adapter: PlatformAdapter, key: bytes | None = None) -> None:
        self.adapter = adapter
        self.request = SecureChannel(key or os.urandom(32), "ai->kernel")
        self.response = SecureChannel(
            hmac.new(self.request.key, b"kernel->ai", hashlib.sha256).digest(), "kernel->ai"
        )
        self._handlers: dict[str, Handler] = {}
        self._lock = threading.Lock()
        self._install_default_handlers()

    # -- registration -----------------------------------------------------
    def register(self, op: str, handler: Handler) -> None:
        with self._lock:
            self._handlers[op] = handler

    def handlers(self) -> list[str]:
        with self._lock:
            return sorted(self._handlers)

    # -- invocation -------------------------------------------------------
    def invoke(self, op: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        import json

        with self._lock:
            handler = self._handlers.get(op)
        if handler is None:
            raise KernelChannelError(f"unknown kernel op {op!r}")

        started = time.perf_counter()
        body = json.dumps(dict(payload or {}), separators=(",", ":")).encode()
        request_frame = self.request.seal(op, body)
        received = self.request.open(request_frame)
        result = handler(json.loads(received or b"{}"))

        response_frame = self.response.seal(op, json.dumps(result, separators=(",", ":")).encode())
        decoded = json.loads(self.response.open(response_frame) or b"{}")
        elapsed = time.perf_counter() - started
        self.request.record_latency(elapsed)
        return decoded

    def stats(self) -> dict[str, Any]:
        return {"request": self.request.stats(), "response": self.response.stats()}

    # -- default in-kernel helpers ---------------------------------------
    def _install_default_handlers(self) -> None:
        self.register("probe", lambda _: {"status": "ok", "adapter": self.adapter.name})
        self.register("sysinfo", self._sysinfo)
        self.register("power", lambda _: self.adapter.power_state())
        self.register("meminfo", self._meminfo)
        self.register("translate", self._translate)
        self.register("clock", lambda _: {"monotonic_ns": time.monotonic_ns()})

    def _sysinfo(self, _: dict[str, Any]) -> dict[str, Any]:
        try:
            cpu = os.cpu_count() or 1
        except Exception:
            cpu = 1
        return {
            "cpus": cpu,
            "loadavg": list(os.getloadavg()) if hasattr(os, "getloadavg") else [],
            "kernel": self.adapter.kernel,
            "arch": self.adapter.arch,
        }

    def _meminfo(self, _: dict[str, Any]) -> dict[str, Any]:
        info: dict[str, Any] = {}
        try:
            page = os.sysconf("SC_PAGE_SIZE")
            total = os.sysconf("SC_PHYS_PAGES") * page
            info = {"page_size": page, "total_bytes": total}
        except (ValueError, OSError, AttributeError):
            info = {"total_bytes": None}
        return info

    def _translate(self, payload: dict[str, Any]) -> dict[str, Any]:
        op = payload.get("op", "open")
        args = payload.get("args", [])
        call = self.adapter.translate(op, *args)
        return {"native": call.native, "args": list(call.args), "notes": call.notes}
