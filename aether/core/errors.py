"""Typed error hierarchy so callers never have to guess at failure modes."""

from __future__ import annotations


class AetherError(Exception):
    """Base class for every AETHER error."""


class ConfigurationError(AetherError):
    pass


class CapabilityDenied(AetherError):
    """Raised when a zero-trust policy refuses an action."""

    def __init__(self, principal: str, action: str, reason: str) -> None:
        self.principal = principal
        self.action = action
        self.reason = reason
        super().__init__(f"denied {action!r} for {principal!r}: {reason}")


class PolicyViolation(AetherError):
    pass


class MemoryError_(AetherError):
    pass


class KernelChannelError(AetherError):
    pass


class AgentError(AetherError):
    pass


class VerificationError(AetherError):
    """Raised when generated code fails formal / static verification."""


class SandboxViolation(AetherError):
    pass
