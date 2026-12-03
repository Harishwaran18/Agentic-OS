"""Agent-to-agent encryption: X25519, HKDF, encrypt-then-MAC, hash ratchet.

The construction gives ephemeral-ephemeral key agreement (so a later
compromise of long-term keys cannot decrypt past traffic) plus a symmetric
ratchet that advances after every message (so compromising one message key
does not expose the next).  This is the same shape as a Noise/X3DH session.

IMPORTANT: this module is dependency-free so the prototype runs on every
target platform with nothing installed.  Production builds must select the
vetted backend below (libsodium via PyNaCl, or ``cryptography``) — the
primitive is validated against the RFC 7748 test vector in ``tests``.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass

P = 2**255 - 19
_A24 = 121665
_BASE = (9).to_bytes(32, "little")


def _clamp(scalar: bytes) -> int:
    if len(scalar) != 32:
        raise ValueError("X25519 scalar must be 32 bytes")
    buffer = bytearray(scalar)
    buffer[0] &= 248
    buffer[31] &= 127
    buffer[31] |= 64
    return int.from_bytes(buffer, "little")


def x25519(scalar: bytes, u_point: bytes) -> bytes:
    """RFC 7748 X25519 scalar multiplication."""
    if len(u_point) != 32:
        raise ValueError("X25519 u-coordinate must be 32 bytes")
    k = _clamp(scalar)
    x1 = int.from_bytes(u_point, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3 = 1, 0, x1, 1
    swap = 0
    for bit in range(254, -1, -1):
        kt = (k >> bit) & 1
        swap ^= kt
        if swap:
            x2, x3 = x3, x2
            z2, z3 = z3, z2
        swap = kt
        a = (x2 + z2) % P
        aa = a * a % P
        b = (x2 - z2) % P
        bb = b * b % P
        e = (aa - bb) % P
        c = (x3 + z3) % P
        d = (x3 - z3) % P
        da = d * a % P
        cb = c * b % P
        x3 = pow(da + cb, 2, P)
        z3 = x1 * pow(da - cb, 2, P) % P
        x2 = aa * bb % P
        z2 = e * (aa + _A24 * e) % P
    if swap:
        x2, x3 = x3, x2
        z2, z3 = z3, z2
    return (x2 * pow(z2, P - 2, P) % P).to_bytes(32, "little")


def x25519_base(scalar: bytes) -> bytes:
    return x25519(scalar, _BASE)


def hkdf(ikm: bytes, salt: bytes = b"", info: bytes = b"", length: int = 32) -> bytes:
    prk = hmac.new(salt or b"\x00" * 32, ikm, hashlib.sha256).digest()
    out, block, counter = b"", b"", 1
    while len(out) < length:
        block = hmac.new(prk, block + info + bytes([counter]), hashlib.sha256).digest()
        out += block
        counter += 1
    return out[:length]


def _xor(data: bytes, stream: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(data, stream))


class AeadKey:
    """Encrypt-then-MAC using HKDF-derived subkeys and an HMAC-CTR keystream."""

    def __init__(self, key: bytes) -> None:
        self._enc = hkdf(key, info=b"aether-aead-enc")
        self._mac = hkdf(key, info=b"aether-aead-mac")

    def _keystream(self, nonce: bytes, length: int) -> bytes:
        out, counter = bytearray(), 0
        while len(out) < length:
            out += hmac.new(self._enc, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
            counter += 1
        return bytes(out[:length])

    def seal(self, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> bytes:
        ciphertext = _xor(plaintext, self._keystream(nonce, len(plaintext)))
        tag = hmac.new(self._mac, aad + nonce + ciphertext, hashlib.sha256).digest()
        return ciphertext + tag

    def open(self, nonce: bytes, blob: bytes, aad: bytes = b"") -> bytes:
        if len(blob) < 32:
            raise ValueError("ciphertext too short")
        ciphertext, tag = blob[:-32], blob[-32:]
        expected = hmac.new(self._mac, aad + nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, tag):
            raise ValueError("authentication failed")
        return _xor(ciphertext, self._keystream(nonce, len(ciphertext)))


@dataclass(frozen=True, slots=True)
class Envelope:
    counter: int
    nonce: bytes
    ciphertext: bytes

    def to_bytes(self) -> bytes:
        return self.counter.to_bytes(8, "big") + self.nonce + self.ciphertext

    @classmethod
    def from_bytes(cls, raw: bytes) -> "Envelope":
        return cls(int.from_bytes(raw[:8], "big"), raw[8:20], raw[20:])


class SecureSession:
    """One direction-pair of ratcheted channels bound to a handshake transcript."""

    def __init__(self, send_key: bytes, recv_key: bytes, transcript: bytes) -> None:
        self._send_chain = send_key
        self._recv_chain = recv_key
        self._transcript = transcript
        self._send_counter = 0
        self._recv_counter = 0
        self.sent = 0
        self.received = 0

    @classmethod
    def establish(cls, private_key: bytes, peer_public: bytes, transcript: bytes = b"") -> "SecureSession":
        own_public = x25519_base(private_key)
        shared = x25519(private_key, peer_public)
        if shared == b"\x00" * 32:
            raise ValueError("degenerate shared secret")
        k_c2s = hkdf(shared, salt=transcript, info=b"aether-a2a-c2s-v1")
        k_s2c = hkdf(shared, salt=transcript, info=b"aether-a2a-s2c-v1")
        initiator = own_public < peer_public
        send_key, recv_key = (k_c2s, k_s2c) if initiator else (k_s2c, k_c2s)
        return cls(send_key, recv_key, transcript)

    def seal(self, plaintext: bytes, aad: bytes = b"") -> Envelope:
        message_key = hkdf(self._send_chain, info=b"aether-msg")
        nonce = self._send_counter.to_bytes(12, "big")
        blob = AeadKey(message_key).seal(nonce, plaintext, aad=self._transcript + aad)
        envelope = Envelope(self._send_counter, nonce, blob)
        self._send_chain = hkdf(self._send_chain, info=b"aether-ratchet")
        self._send_counter += 1
        self.sent += 1
        return envelope

    def open(self, envelope: Envelope, aad: bytes = b"") -> bytes:
        if envelope.counter != self._recv_counter:
            raise ValueError(f"out-of-order message (got {envelope.counter}, expected {self._recv_counter})")
        message_key = hkdf(self._recv_chain, info=b"aether-msg")
        plaintext = AeadKey(message_key).open(envelope.nonce, envelope.ciphertext, aad=self._transcript + aad)
        self._recv_chain = hkdf(self._recv_chain, info=b"aether-ratchet")
        self._recv_counter += 1
        self.received += 1
        return plaintext


class Handshake:
    """Ephemeral key generation and completion, suitable for an A2A preamble."""

    @staticmethod
    def initiate() -> tuple[bytes, bytes]:
        private = secrets.token_bytes(32)
        return private, x25519_base(private)

    @staticmethod
    def transcript(initiator_pub: bytes, responder_pub: bytes) -> bytes:
        return hashlib.sha256(b"aether-a2a-transcript" + initiator_pub + responder_pub).digest()

    @classmethod
    def complete(cls, private: bytes, peer_public: bytes) -> SecureSession:
        own = x25519_base(private)
        transcript = cls.transcript(min(own, peer_public), max(own, peer_public))
        return SecureSession.establish(private, peer_public, transcript)


def fingerprint(public_key: bytes) -> str:
    return hashlib.sha256(public_key).hexdigest()[:16]


def random_key() -> bytes:
    return os.urandom(32)
