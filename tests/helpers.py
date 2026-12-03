from __future__ import annotations

import pathlib
import shutil
import tempfile
from contextlib import contextmanager

from aether.config import Settings
from aether.runtime.engine import AetherRuntime


def make_settings(**overrides):
    root = pathlib.Path(tempfile.mkdtemp(prefix="aether-test-"))
    extra = {"scheduler_episodes": 5}
    extra.update(overrides.pop("extra", {}))
    settings = Settings(data_dir=root, sandbox_root=root / "sandbox", extra=extra, **overrides)
    return settings, root


@contextmanager
def runtime(**overrides):
    settings, root = make_settings(**overrides)
    instance = AetherRuntime(settings=settings).start()
    try:
        yield instance
    finally:
        instance.stop()
        shutil.rmtree(root, ignore_errors=True)
