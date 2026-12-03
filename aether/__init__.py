"""AETHER — Agentic Execution & Heterogeneous Environment Runtime.

A platform-agnostic agentic operating system core that runs on Android,
Windows, macOS and Linux.  The public surface is intentionally small:

    from aether import AetherRuntime
    rt = AetherRuntime()
    rt.start()
    result = rt.ask("summarise the files in ./reports")
"""

from __future__ import annotations

__version__ = "0.9.0"
__codename__ = "Helios"

from typing import TYPE_CHECKING, Any

from aether.config import Settings

if TYPE_CHECKING:  # pragma: no cover
    from aether.runtime.engine import AetherRuntime

__all__ = ["AetherRuntime", "Settings", "__version__", "__codename__"]


def __getattr__(name: str) -> Any:
    if name == "AetherRuntime":
        from aether.runtime.engine import AetherRuntime

        return AetherRuntime
    raise AttributeError(f"module 'aether' has no attribute {name!r}")
