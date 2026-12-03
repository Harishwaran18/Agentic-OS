"""Controlled self-modification and release management."""

from __future__ import annotations

from aether.update.manager import Patch, Release, UpdateError, UpdateManager, parse_version
from aether.update.verify import Issue, PatchVerification, verify_patch, verify_source

__all__ = [
    "Issue",
    "Patch",
    "PatchVerification",
    "Release",
    "UpdateError",
    "UpdateManager",
    "parse_version",
    "verify_patch",
    "verify_source",
]
