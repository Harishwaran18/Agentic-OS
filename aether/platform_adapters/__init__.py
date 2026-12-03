"""Thin platform adapters.  Selection lives in :mod:`aether.core.platform`."""

from __future__ import annotations

from aether.platform_adapters.android import AndroidAdapter
from aether.platform_adapters.base import (
    CANONICAL_SYSCALLS,
    KernelTransport,
    PlatformAdapter,
    SandboxProfile,
    TranslatedCall,
)
from aether.platform_adapters.darwin import DarwinAdapter
from aether.platform_adapters.linux import LinuxAdapter
from aether.platform_adapters.nt import WindowsAdapter

ADAPTERS: dict[str, type[PlatformAdapter]] = {
    "linux": LinuxAdapter,
    "android": AndroidAdapter,
    "windows": WindowsAdapter,
    "macos": DarwinAdapter,
}

__all__ = [
    "ADAPTERS",
    "CANONICAL_SYSCALLS",
    "AndroidAdapter",
    "DarwinAdapter",
    "KernelTransport",
    "LinuxAdapter",
    "PlatformAdapter",
    "SandboxProfile",
    "TranslatedCall",
    "WindowsAdapter",
]
