"""Smallest useful AETHER program: start, ask, inspect, stop."""

from aether import AetherRuntime


def main() -> None:
    rt = AetherRuntime()
    rt.start()
    try:
        for text in (
            "calculate 18*24+96",
            "remember that the launch date is 2026-09-01",
            "what do you remember about launch",
            "system status",
            "explain",
        ):
            result = rt.ask(text)
            print(f"\n> {text}")
            print(f"  intent={result.intent} confidence={result.confidence:.2f} kind={result.kind}")
            print(f"  {result.text[:400]}")

        print("\nhealth:", {k: v["ok"] for k, v in rt.health()["components"].items()})
    finally:
        rt.stop()


if __name__ == "__main__":
    main()
