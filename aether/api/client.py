"""Small synchronous client for the HTTP API."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class AetherClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8000", token: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode() if payload is not None else None
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Content-Type", "application/json")
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"{exc.code}: {detail}") from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def status(self) -> dict[str, Any]:
        return self._request("GET", "/api/status")

    def agents(self) -> dict[str, Any]:
        return self._request("GET", "/api/agents")

    def catalogue(self) -> dict[str, Any]:
        return self._request("GET", "/api/catalogue")

    def search(self, query: str, k: int = 8) -> dict[str, Any]:
        return self._request("GET", f"/api/memory/search?q={urllib.parse.quote(query)}&k={k}")

    def ask(self, text: str, approve: bool | None = None, session_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"text": text}
        if approve is not None:
            payload["approve"] = approve
        if session_id:
            payload["session_id"] = session_id
        return self._request("POST", "/api/ask", payload)

    def install(self, listing_id: str) -> dict[str, Any]:
        return self._request("POST", "/api/plugins/install", {"id": listing_id})
