"""Platform detection and the single place adapters are chosen."""

from __future__ import annotations

import os
import platform as _stdlib_platform
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping

from aether.platform_adapters import ADAPTERS, PlatformAdapter

_ANDROID_MARKERS = ("android", "lineage", "termux", "graphene")


def _looks_like_android(env: Mapping[str, str]) -> bool:
    if env.get("ANDROID_ROOT") or env.get("ANDROID_DATA"):
        return True
    if "com.termux" in env.get("PREFIX", ""):
        return True
    try:
        release = os.uname().release.lower()  # type: ignore[attr-defined]
    except AttributeError:
        return False
    return any(marker in release for marker in _ANDROID_MARKERS) or Path("/system/build.prop").exists()


def detect_adapter(env: Mapping[str, str] | None = None) -> PlatformAdapter:
    """Return the adapter for the current host, honouring ``AETHER_PLATFORM``."""
    env = dict(os.environ if env is None else env)
    override = env.get("AETHER_PLATFORM", "").lower()
    if override in ADAPTERS:
        return ADAPTERS[override](env)

    if sys.platform.startswith("win"):
        return ADAPTERS["windows"](env)
    if sys.platform == "darwin":
        return ADAPTERS["macos"](env)
    if _looks_like_android(env):
        return ADAPTERS["android"](env)
    return ADAPTERS["linux"](env)


@dataclass(frozen=True)
class PlatformInfo:
    adapter: PlatformAdapter
    display_name: str
    python: str
    roots: dict[str, Path]

    @property
    def name(self) -> str:
        return self.adapter.name

    @property
    def is_android(self) -> bool:
        return self.adapter.name == "android"

    def ensure_roots(self) -> None:
        for path in self.roots.values():
            path.mkdir(parents=True, exist_ok=True)

    def as_dict(self) -> dict:
        return {
            "platform": self.adapter.describe(),
            "display_name": self.display_name,
            "python": self.python,
            "roots": {k: str(v) for k, v in self.roots.items()},
            "sandbox": asdict(self.adapter.sandbox()),
            "transport": asdict(self.adapter.kernel_transport()),
        }


def platform_info(env: Mapping[str, str] | None = None) -> PlatformInfo:
    adapter = detect_adapter(env)
    return PlatformInfo(
        adapter=adapter,
        display_name=_stdlib_platform.platform(),
        python=sys.version.split()[0],
        roots=adapter.roots(),
    )
