"""Command line interface: chat, serve, inspect, sync, benchmark."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from aether import __codename__, __version__
from aether.config import Settings
from aether.runtime.engine import AetherRuntime, AskResult

BANNER = f"""
  AETHER  {__version__} "{__codename__}"
  agentic operating system core · Apache-2.0
"""


def _color(code: str, text: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return text
    return f"\033[{code}m{text}\033[0m"


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.load()
    if getattr(args, "data_dir", None):
        settings.data_dir = Path(args.data_dir).expanduser()
        settings.sandbox_root = settings.data_dir / "sandbox"
    if getattr(args, "autonomy", None):
        settings.autonomy = args.autonomy
    if getattr(args, "allow_network", False):
        settings.allow_network = True
    if getattr(args, "language", None):
        settings.language = args.language
    if getattr(args, "power_mode", None):
        settings.extra["power_mode"] = args.power_mode
    return settings


def _print_result(result: AskResult, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(result.as_dict(), indent=2, default=str))
        return
    if result.text:
        print(result.text)
    meta = f"intent={result.intent} confidence={result.confidence:.2f} latency={result.latency_ms:.0f}ms"
    print(_color("2", meta))
    if not result.ok and result.error:
        print(_color("31", f"error: {result.error}"), file=sys.stderr)


def _print_health(runtime: AetherRuntime) -> None:
    report = runtime.health()
    state = _color("32", "healthy") if report["ok"] else _color("31", "degraded")
    print(f"overall: {state}")
    for name, component in report["components"].items():
        mark = _color("32", "ok") if component["ok"] else _color("33", "attention")
        detail = ", ".join(f"{k}={v}" for k, v in component.items() if k != "ok")
        print(f"  {name:<18} {mark:<12} {detail}")


def cmd_version(_: argparse.Namespace) -> int:
    print(f"aether {__version__} ({__codename__})")
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        result = runtime.ask(args.text, approve=args.approve)
        _print_result(result, as_json=args.json)
        return 0 if result.ok else 1
    finally:
        runtime.stop()


def cmd_status(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        report = runtime.status()
        if args.json:
            print(json.dumps(report, indent=2, default=str))
            return 0
        print(_color("1", f"AETHER {report['version']} · {report['platform']['display_name']}"))
        print(f"device      {report['device_id']}")
        print(f"uptime      {report['uptime_s']}s")
        print(f"autonomy    {report['autonomy']}")
        print(f"agents      {report['agents']['agents']} ({report['agents']['tools']} tools)")
        print(f"memory      {report['memory']}")
        print(f"self-heal   {report['selfheal']}")
        print(f"updates     {report['updates']['version']}")
        return 0
    finally:
        runtime.stop()


def cmd_health(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        if args.json:
            print(json.dumps(runtime.health(), indent=2, default=str))
        else:
            _print_health(runtime)
        return 0
    finally:
        runtime.stop()


def cmd_agents(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        agents = runtime.registry.all()
        if args.json:
            print(json.dumps([a.as_dict() for a in agents], indent=2, default=str))
            return 0
        for agent in agents:
            tools = ", ".join(tool.name for tool in agent.tools)
            print(f"{_color('1', agent.name):<12} {agent.description}")
            print(f"  {_color('2', tools)}")
        return 0
    finally:
        runtime.stop()


def cmd_catalogue(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        for listing in runtime.catalogue():
            price = f"${listing['price_usd']}" if listing["price_usd"] else "free"
            print(f"{listing['id']:<18} {listing['name']:<16} {price:<8} {listing['description']}")
        return 0
    finally:
        runtime.stop()


def cmd_install(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        result = runtime.install_plugin(args.listing)
        print(json.dumps(result, indent=2, default=str))
        return 0 if result.get("ok") else 1
    finally:
        runtime.stop()


def cmd_sync(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        if args.direction == "export":
            Path(args.file).write_text(runtime.export_state(), encoding="utf-8")
            print(f"exported {args.file}")
        else:
            counts = runtime.import_state(Path(args.file).read_text(encoding="utf-8"))
            print(f"imported {counts}")
        return 0
    finally:
        runtime.stop()


def cmd_serve(args: argparse.Namespace) -> int:
    from aether.api.server import create_server

    runtime = AetherRuntime(settings=_settings(args)).start()
    server = create_server(runtime, args.host, args.port, args.token)
    print(BANNER)
    print(f"  console  http://{args.host}:{args.port}/")
    print(f"  api      http://{args.host}:{args.port}/api/status")
    print(f"  health   http://{args.host}:{args.port}/health")
    if args.token:
        print("  auth     bearer token required")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        runtime.stop()
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    try:
        from benchmarks.run import main as bench_main
    except ModuleNotFoundError:
        print("benchmarks are shipped in the source tree: python benchmarks/run.py")
        return 2
    return bench_main(["--quick"] if args.quick else [])


def cmd_demo(args: argparse.Namespace) -> int:
    from aether.demo import run_demo

    run_demo(_settings(args))
    return 0


def _repl(runtime: AetherRuntime) -> int:
    print(BANNER)
    print(_color("2", "  type /help for commands, /quit to exit\n"))
    while True:
        try:
            line = input(_color("36", "you› ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in ("/quit", "/exit", "/q"):
            return 0
        if line == "/help":
            print("  /status  /health  /agents  /memory  /explain  /sync <file>  /quit")
            continue
        if line == "/status":
            print(json.dumps(runtime.status(), indent=2, default=str)[:4000])
            continue
        if line == "/health":
            _print_health(runtime)
            continue
        if line == "/agents":
            for agent in runtime.registry.all():
                print(f"  {agent.name:<12} {', '.join(t.name for t in agent.tools)}")
            continue
        if line == "/memory":
            print(runtime.memory.stats())
            continue
        if line == "/explain":
            last = runtime.sessions[runtime.session_id].last_result
            print(runtime.explain(last) if last else "nothing to explain yet")
            continue
        if line.startswith("/sync"):
            parts = line.split(maxsplit=1)
            target = parts[1] if len(parts) > 1 else "aether-state.json"
            Path(target).write_text(runtime.export_state(), encoding="utf-8")
            print(f"exported {target}")
            continue

        result = runtime.ask(line)
        if result.kind == "clarification":
            print(_color("33", result.text))
            continue
        if result.ok:
            print(_color("32", "aether› ") + result.text)
            print(_color("2", f"        intent={result.intent} conf={result.confidence:.2f} {result.latency_ms:.0f}ms"))
        else:
            print(_color("31", f"aether› {result.error}"))


def cmd_chat(args: argparse.Namespace) -> int:
    runtime = AetherRuntime(settings=_settings(args)).start()
    try:
        return _repl(runtime)
    finally:
        runtime.stop()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aether", description="AETHER agentic OS runtime")
    parser.add_argument("--version", action="version", version=f"aether {__version__}")
    sub = parser.add_subparsers(dest="command")

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--data-dir", help="override the data directory")
        p.add_argument("--autonomy", choices=("suggest", "supervised", "autonomous", "unbounded"))
        p.add_argument("--allow-network", action="store_true", help="enable outbound web search")
        p.add_argument("--language", help="force a language instead of auto-detection")
        p.add_argument("--power-mode", choices=("eco", "balanced", "performance"))

    chat = sub.add_parser("chat", help="interactive session (default)")
    common(chat)
    chat.set_defaults(func=cmd_chat)

    ask = sub.add_parser("ask", help="run one request")
    ask.add_argument("text")
    ask.add_argument("--approve", action="store_true", help="auto-approve high-risk steps")
    ask.add_argument("--json", action="store_true")
    common(ask)
    ask.set_defaults(func=cmd_ask)

    status = sub.add_parser("status", help="print runtime status")
    status.add_argument("--json", action="store_true")
    common(status)
    status.set_defaults(func=cmd_status)

    health = sub.add_parser("health", help="health report")
    health.add_argument("--json", action="store_true")
    common(health)
    health.set_defaults(func=cmd_health)

    agents = sub.add_parser("agents", help="list agents")
    agents.add_argument("--json", action="store_true")
    common(agents)
    agents.set_defaults(func=cmd_agents)

    catalogue = sub.add_parser("catalogue", help="list marketplace plugins")
    common(catalogue)
    catalogue.set_defaults(func=cmd_catalogue)

    install = sub.add_parser("install", help="install a marketplace plugin")
    install.add_argument("listing")
    common(install)
    install.set_defaults(func=cmd_install)

    sync = sub.add_parser("sync", help="export or import cross-device state")
    sync.add_argument("direction", choices=("export", "import"))
    sync.add_argument("file")
    common(sync)
    sync.set_defaults(func=cmd_sync)

    serve = sub.add_parser("serve", help="run the HTTP API and web console")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--token", default=os.environ.get("AETHER_API_TOKEN"))
    common(serve)
    serve.set_defaults(func=cmd_serve)

    bench = sub.add_parser("bench", help="run the benchmark suite")
    bench.add_argument("--quick", action="store_true")
    common(bench)
    bench.set_defaults(func=cmd_bench)

    demo = sub.add_parser("demo", help="run the scripted end-to-end demo")
    common(demo)
    demo.set_defaults(func=cmd_demo)

    version = sub.add_parser("version", help="print version")
    version.set_defaults(func=cmd_version)
    return parser


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    _configure_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        args = parser.parse_args(["chat"])
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
