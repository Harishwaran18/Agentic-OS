"""Zero-dependency HTTP API and web host.

Uses only ``http.server`` so the runtime can be deployed anywhere Python runs,
including a phone.  A token, when configured, is required for every /api route;
the static UI and the health probe stay public so a load balancer can reach
them.
"""

from __future__ import annotations

import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from aether import __version__
from aether.runtime.engine import AetherRuntime

WEB_ROOT = Path(__file__).resolve().parent.parent / "web" / "static"


class AetherServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], runtime: AetherRuntime, token: str | None = None) -> None:
        super().__init__(address, AetherHandler)
        self.runtime = runtime
        self.token = token
        self.runtime_lock = threading.Lock()


class AetherHandler(BaseHTTPRequestHandler):
    server_version = f"AetherOS/{__version__}"
    protocol_version = "HTTP/1.1"

    # -- plumbing ---------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # keep stdout clean
        return

    @property
    def runtime(self) -> AetherRuntime:
        return self.server.runtime  # type: ignore[attr-defined]

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        body = path.read_bytes()
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json",
        }.get(path.suffix, "application/octet-stream")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        token = getattr(self.server, "token", None)
        if not token:
            return True
        header = self.headers.get("Authorization", "")
        return header == f"Bearer {token}"

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return payload if isinstance(payload, dict) else {}

    # -- routes -----------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_json(HTTPStatus.NO_CONTENT, {})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self._send_file(WEB_ROOT / "index.html")
            return
        if path.startswith("/static/"):
            relative = path.removeprefix("/static/")
            target = (WEB_ROOT / relative).resolve()
            if WEB_ROOT.resolve() not in target.parents and target != WEB_ROOT.resolve():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "invalid path"})
                return
            self._send_file(target)
            return
        if path == "/health":
            self._send_json(HTTPStatus.OK, self.runtime.health())
            return
        if not self._authorized():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return
        if path == "/api/status":
            self._send_json(HTTPStatus.OK, self.runtime.status())
            return
        if path == "/api/agents":
            self._send_json(HTTPStatus.OK, {"agents": [a.as_dict() for a in self.runtime.registry.all()]})
            return
        if path == "/api/catalogue":
            self._send_json(HTTPStatus.OK, {"listings": self.runtime.catalogue()})
            return
        if path == "/api/memory/search":
            query = parse_qs(parsed.query)
            text = (query.get("q") or [""])[0]
            k = int((query.get("k") or ["8"])[0])
            hits = self.runtime.memory.search(text, k=k)
            self._send_json(
                HTTPStatus.OK,
                {"hits": [{"kind": h.kind, "text": h.text, "score": round(h.score, 3)} for h in hits]},
            )
            return
        if path == "/api/metrics":
            health = self.runtime.health()
            metrics = [
                f'aether_up {1 if health["ok"] else 0}',
                f'aether_audit_entries {health["components"]["audit_chain"]["entries"]}',
                f'aether_resource_pressure {health["components"]["resource_pressure"]["index"]}',
                f'aether_kernel_p99_ms {health["components"]["kernel_channel"]["p99_ms"]}',
            ]
            body = ("\n".join(metrics) + "\n").encode()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/openapi.json":
            self._send_json(HTTPStatus.OK, OPENAPI)
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            return
        path = urlparse(self.path).path
        payload = self._body()
        try:
            with self.server.runtime_lock:  # type: ignore[attr-defined]
                if path == "/api/ask":
                    text = str(payload.get("text", "")).strip()
                    if not text:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "text is required"})
                        return
                    result = self.runtime.ask(
                        text,
                        approve=payload.get("approve"),
                        session_id=payload.get("session_id"),
                    )
                    self._send_json(HTTPStatus.OK, result.as_dict())
                    return
                if path == "/api/plugins/install":
                    listing = str(payload.get("id", "")).strip()
                    if not listing:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "id is required"})
                        return
                    self._send_json(HTTPStatus.OK, self.runtime.install_plugin(listing))
                    return
                if path == "/api/patches/propose":
                    source = str(payload.get("source", ""))
                    if not source:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "source is required"})
                        return
                    result = self.runtime.propose_patch(
                        source,
                        str(payload.get("description", "")),
                        bool(payload.get("critical", False)),
                    )
                    self._send_json(HTTPStatus.OK, result)
                    return
                if path == "/api/patches/apply":
                    result = self.runtime.apply_patch(
                        str(payload.get("id", "")), approve=bool(payload.get("approve", False))
                    )
                    self._send_json(HTTPStatus.OK, result)
                    return
        except Exception as exc:  # pragma: no cover - defensive boundary
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})


OPENAPI = {
    "openapi": "3.0.3",
    "info": {"title": "Aether Runtime API", "version": __version__},
    "paths": {
        "/health": {"get": {"summary": "Health probe"}},
        "/api/status": {"get": {"summary": "Full runtime status"}},
        "/api/agents": {"get": {"summary": "Registered agents and capabilities"}},
        "/api/catalogue": {"get": {"summary": "Marketplace listings"}},
        "/api/memory/search": {"get": {"summary": "Search memory", "parameters": [{"name": "q", "in": "query"}]}},
        "/api/ask": {
            "post": {
                "summary": "Ask the runtime",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["text"],
                                "properties": {
                                    "text": {"type": "string"},
                                    "approve": {"type": "boolean"},
                                    "session_id": {"type": "string"},
                                },
                            }
                        }
                    },
                },
            }
        },
        "/api/plugins/install": {"post": {"summary": "Install a marketplace listing"}},
        "/api/patches/propose": {"post": {"summary": "Propose a verified patch"}},
        "/api/patches/apply": {"post": {"summary": "Apply a proposed patch"}},
    },
}


def create_server(
    runtime: AetherRuntime,
    host: str = "127.0.0.1",
    port: int = 8000,
    token: str | None = None,
) -> AetherServer:
    return AetherServer((host, port), runtime, token)


def serve(
    runtime: AetherRuntime,
    host: str = "127.0.0.1",
    port: int = 8000,
    token: str | None = None,
) -> None:
    server = create_server(runtime, host, port, token)
    try:
        server.serve_forever()
    finally:
        server.server_close()
