#!/usr/bin/env bash
# End-to-end tour: runtime, CLI, API, marketplace, sync.
set -euo pipefail

cd "$(dirname "$0")/.."

python - <<'PY'
from aether import AetherRuntime

rt = AetherRuntime().start()
try:
    for text in (
        "help",
        "calculate 18*24+96",
        "remember that the demo codename is helios",
        "what do you remember about demo",
        "system status",
    ):
        result = rt.ask(text)
        print(f"> {text}\n  {result.text[:300]}\n")
    print("health:", {k: v["ok"] for k, v in rt.health()["components"].items()})
    print("agents:", rt.registry.stats())
finally:
    rt.stop()
PY

echo "--- CLI ---"
python -m aether --version
python -m aether ask "calculate 6*7"
