"""Filesystem jail and isolated code execution.

Every tool the agents use goes through this sandbox: paths are resolved and
re-checked against the jail root (so ``..`` cannot escape), writes are size
limited, and generated code runs in a fresh isolated interpreter with
resource limits and a wall-clock timeout.

Production hardening replaces the subprocess with a WASM runtime or an
OS-native confinement profile (see ``PlatformAdapter.sandbox``); the API here
is unchanged.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from aether.core.errors import SandboxViolation


@dataclass(frozen=True, slots=True)
class ExecResult:
    ok: bool
    stdout: str
    stderr: str
    returncode: int
    duration_ms: float
    timed_out: bool = False

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "returncode": self.returncode,
            "duration_ms": round(self.duration_ms, 2),
            "timed_out": self.timed_out,
        }


class Sandbox:
    def __init__(
        self,
        root: Path | str,
        max_file_bytes: int = 2_000_000,
        allow_suffixes: set[str] | None = None,
    ) -> None:
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_file_bytes = max_file_bytes
        self.allow_suffixes = allow_suffixes
        self.violations = 0

    # -- path safety ------------------------------------------------------
    def resolve(self, path: str | Path, must_exist: bool = False) -> Path:
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        try:
            resolved = candidate.resolve(strict=False)
        except OSError as exc:
            self.violations += 1
            raise SandboxViolation(f"cannot resolve {path!r}: {exc}") from exc
        if resolved != self.root and self.root not in resolved.parents:
            self.violations += 1
            raise SandboxViolation(f"{path!r} escapes sandbox root {self.root}")
        if must_exist and not resolved.exists():
            raise FileNotFoundError(str(resolved))
        return resolved

    def _check_suffix(self, path: Path) -> None:
        if self.allow_suffixes and path.suffix and path.suffix.lower() not in self.allow_suffixes:
            self.violations += 1
            raise SandboxViolation(f"suffix {path.suffix!r} is not permitted")

    # -- file operations --------------------------------------------------
    def read_text(self, path: str | Path, max_bytes: int | None = None) -> str:
        target = self.resolve(path, must_exist=True)
        limit = max_bytes or self.max_file_bytes
        if target.stat().st_size > limit:
            raise SandboxViolation(f"{target.name} exceeds {limit} byte read limit")
        return target.read_text("utf-8", errors="replace")

    def write_text(self, path: str | Path, content: str) -> Path:
        target = self.resolve(path)
        self._check_suffix(target)
        data = content.encode("utf-8")
        if len(data) > self.max_file_bytes:
            raise SandboxViolation(f"write of {len(data)} bytes exceeds limit")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def append_text(self, path: str | Path, content: str) -> Path:
        existing = self.read_text(path) if self.resolve(path).exists() else ""
        return self.write_text(path, existing + content)

    def list_dir(self, path: str | Path = ".") -> list[dict]:
        target = self.resolve(path, must_exist=True)
        if not target.is_dir():
            raise SandboxViolation(f"{target} is not a directory")
        entries = []
        for child in sorted(target.iterdir()):
            try:
                stat = child.stat()
            except OSError:
                continue
            entries.append(
                {
                    "name": child.name,
                    "path": str(child.relative_to(self.root)),
                    "is_dir": child.is_dir(),
                    "size": stat.st_size,
                    "mtime": stat.st_mtime,
                }
            )
        return entries

    def delete(self, path: str | Path) -> None:
        target = self.resolve(path, must_exist=True)
        if target == self.root:
            raise SandboxViolation("refusing to delete the sandbox root")
        if target.is_dir():
            for child in sorted(target.rglob("*"), reverse=True):
                child.unlink() if child.is_file() else child.rmdir()
            target.rmdir()
        else:
            target.unlink()

    def exists(self, path: str | Path) -> bool:
        try:
            return self.resolve(path).exists()
        except SandboxViolation:
            return False

    # -- isolated execution ----------------------------------------------
    def execute_python(self, code: str, timeout: float = 5.0, memory_mb: int = 256) -> ExecResult:
        script = self.root / ".aether_exec.py"
        script.write_text(code, "utf-8")
        env = {"PATH": "/usr/bin:/bin", "PYTHONHASHSEED": "0", "HOME": str(self.root)}
        preexec = _limits(memory_mb) if os.name == "posix" else None
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                [sys.executable, "-I", "-B", str(script)],
                cwd=str(self.root),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                preexec_fn=preexec,
            )
            duration = (time.perf_counter() - started) * 1000
            return ExecResult(
                ok=completed.returncode == 0,
                stdout=completed.stdout[-8000:],
                stderr=completed.stderr[-8000:],
                returncode=completed.returncode,
                duration_ms=duration,
            )
        except subprocess.TimeoutExpired as exc:
            duration = (time.perf_counter() - started) * 1000
            return ExecResult(
                ok=False,
                stdout=(exc.stdout or b"").decode("utf-8", "replace")[-4000:] if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                stderr="execution timed out",
                returncode=-1,
                duration_ms=duration,
                timed_out=True,
            )
        finally:
            script.unlink(missing_ok=True)


def _limits(memory_mb: int):
    import resource

    def apply() -> None:
        limit = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))

    return apply
