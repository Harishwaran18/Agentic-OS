"""Dependency-free, deterministic embeddings.

Production deployments plug in a transformer encoder.  The default backend is
a signed feature-hash projection over unigrams and bigrams: it is stable across
processes (blake2b, not Python's salted ``hash``), needs no model download and
runs in microseconds, which keeps the offline agent loop usable on phones.

The interface is the same either way, so swapping in a neural encoder is a
one-line change in :class:`aether.memory.store.MemoryStore`.
"""

from __future__ import annotations

import math
import re
from array import array

DIM = 256

_TOKEN_RE = re.compile(r"[a-z0-9_]+|[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")

_STOP = frozenset(
    "a an the and or of to in on for with is are was were be been this that it its "
    "as at by from i you we they he she my your our please can could would".split()
)


def tokenize(text: str) -> list[str]:
    tokens = [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP]
    bigrams = [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
    return tokens + bigrams


def embed(text: str, dim: int = DIM) -> array:
    vec = [0.0] * dim
    for token in tokenize(text):
        digest = __import__("hashlib").blake2b(token.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if digest[4] & 1 else -1.0
        vec[idx] += sign * (1.0 + 0.15 * min(len(token), 12))
    norm = math.sqrt(sum(v * v for v in vec))
    if norm:
        vec = [v / norm for v in vec]
    return array("f", vec)


def to_bytes(vec: array) -> bytes:
    return vec.tobytes()


def from_bytes(raw: bytes) -> array:
    vec = array("f")
    vec.frombytes(raw)
    return vec


def cosine(a: array, b: array) -> float:
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    dot = sum(a[i] * b[i] for i in range(n))
    na = math.sqrt(sum(a[i] * a[i] for i in range(n)))
    nb = math.sqrt(sum(b[i] * b[i] for i in range(n)))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))
