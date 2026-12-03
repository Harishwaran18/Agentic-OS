"""Zero-trust security: policy, audit, anomaly detection, A2A crypto, verification."""

from __future__ import annotations

from aether.security.anomaly import AnomalyAlert, BehavioralAnomalyDetector, RunningStats
from aether.security.audit import AuditEntry, AuditLog
from aether.security.crypto import (
    AeadKey,
    Envelope,
    Handshake,
    SecureSession,
    fingerprint,
    hkdf,
    x25519,
    x25519_base,
)
from aether.security.manager import SecurityManager
from aether.security.verification import (
    StateMachine,
    Transition,
    VerificationResult,
    explore,
    secure_model,
    verify_security_model,
    vulnerable_model,
)
from aether.security.zerotrust import (
    CapabilityRule,
    Decision,
    PolicyEngine,
    Principal,
    Risk,
    default_policy,
)

__all__ = [
    "AeadKey",
    "AnomalyAlert",
    "AuditEntry",
    "AuditLog",
    "BehavioralAnomalyDetector",
    "CapabilityRule",
    "Decision",
    "Envelope",
    "Handshake",
    "PolicyEngine",
    "Principal",
    "Risk",
    "RunningStats",
    "SecureSession",
    "SecurityManager",
    "StateMachine",
    "Transition",
    "VerificationResult",
    "default_policy",
    "explore",
    "fingerprint",
    "hkdf",
    "secure_model",
    "verify_security_model",
    "vulnerable_model",
    "x25519",
    "x25519_base",
]
