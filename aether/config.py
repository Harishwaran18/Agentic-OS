"""Runtime configuration with sane, cross-platform defaults."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

from aether.core.errors import ConfigurationError

AUTONOMY_LEVELS = ("suggest", "supervised", "autonomous", "unbounded")


@dataclass
class Settings:
    """All tunables in one place; every field can be set with ``AETHER_<FIELD>``."""

    data_dir: Path | None = None
    sandbox_root: Path | None = None
    autonomy: str = "supervised"
    language: str = "auto"
    max_steps: int = 24
    max_retries: int = 2
    step_timeout_s: float = 20.0
    intent_budget_ms: float = 100.0
    min_confidence: float = 0.55
    determinism: bool = False
    seed: int = 1337
    log_level: str = "INFO"
    allow_network: bool = False
    allow_shell: bool = False
    key_hex: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.autonomy not in AUTONOMY_LEVELS:
            raise ConfigurationError(f"autonomy must be one of {AUTONOMY_LEVELS}")
        if not 0.0 <= self.min_confidence <= 1.0:
            raise ConfigurationError("min_confidence must be within [0, 1]")

    # -- loading ----------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None, env: Mapping[str, str] | None = None) -> "Settings":
        env = dict(os.environ if env is None else env)
        payload: dict[str, Any] = {}
        config_path = path or Path(env.get("AETHER_CONFIG", Path.home() / ".aether" / "config.json"))
        if config_path.exists():
            try:
                payload = json.loads(config_path.read_text("utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ConfigurationError(f"cannot read {config_path}: {exc}") from exc

        for key in cls.__dataclass_fields__:
            env_key = f"AETHER_{key.upper()}"
            if env_key in env:
                payload[key] = env[env_key]

        for key in ("data_dir", "sandbox_root"):
            if key in payload and payload[key] is not None:
                payload[key] = Path(payload[key]).expanduser()
        for key in ("max_steps", "max_retries", "seed"):
            if key in payload:
                payload[key] = int(payload[key])
        for key in ("step_timeout_s", "intent_budget_ms", "min_confidence"):
            if key in payload:
                payload[key] = float(payload[key])
        for key in ("determinism", "allow_network", "allow_shell"):
            if key in payload and isinstance(payload[key], str):
                payload[key] = payload[key].lower() in {"1", "true", "yes", "on"}
        return cls(**payload)

    # -- derived paths ----------------------------------------------------
    def resolve(self, roots: Mapping[str, Path]) -> None:
        self.data_dir = Path(self.data_dir or roots["data"]).expanduser()
        self.sandbox_root = Path(self.sandbox_root or (self.data_dir / "sandbox")).expanduser()

    @property
    def db_path(self) -> Path:
        assert self.data_dir is not None, "call resolve() first"
        return self.data_dir / "aether.db"

    @property
    def audit_path(self) -> Path:
        assert self.data_dir is not None, "call resolve() first"
        return self.data_dir / "audit.log"

    def ensure_dirs(self) -> None:
        assert self.data_dir is not None and self.sandbox_root is not None
        for path in (self.data_dir, self.sandbox_root, self.data_dir / "plugins", self.data_dir / "logs"):
            path.mkdir(parents=True, exist_ok=True)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("data_dir", "sandbox_root"):
            data[key] = str(data[key]) if data[key] else None
        return data
