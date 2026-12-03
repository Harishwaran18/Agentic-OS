"""Scripted end-to-end tour used by ``aether demo``."""

from __future__ import annotations

from aether.config import Settings
from aether.runtime.engine import AetherRuntime


def run_demo(settings: Settings | None = None) -> None:
    runtime = AetherRuntime(settings=settings or Settings()).start()
    try:
        _section("1. Natural language and arithmetic")
        _ask(runtime, "calculate 18*24+96")

        _section("2. Memory write and recall")
        _ask(runtime, "remember that the demo codename is helios")
        _ask(runtime, "what do you remember about demo")

        _section("3. Capability discovery")
        _ask(runtime, "help")

        _section("4. System status and health")
        result = _ask(runtime, "system status")
        print(f"  intent={result.intent} confidence={result.confidence:.2f}")
        health = runtime.health()
        print("  components:", {k: v["ok"] for k, v in health["components"].items()})

        _section("5. Explanation of the last decision")
        _ask(runtime, "explain")

        _section("6. Marketplace and agents")
        installed = runtime.install_plugin("research-pack")
        print(f"  install research-pack: {installed['ok']}")
        print("  agents:", sorted(a.name for a in runtime.registry.all()))
        print("  listings:", [item["id"] for item in runtime.marketplace.catalogue()])

        _section("7. Cross-device state bundle")
        bundle = runtime.export_state()
        print(f"  bundle: {len(bundle)} bytes, device {runtime.device_id[:12]}…")
        print(f"  import: {runtime.import_state(bundle)}")

        print("\ndemo complete — try `aether serve` for the API and web console.")
    finally:
        runtime.stop()


def _ask(runtime: AetherRuntime, text: str):
    result = runtime.ask(text)
    preview = result.text if len(result.text) <= 220 else result.text[:220] + "…"
    print(f"\n> {text}\n  {preview}")
    return result


def _section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))
