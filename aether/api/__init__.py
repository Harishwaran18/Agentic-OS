"""HTTP API and web host."""

from __future__ import annotations

from aether.api.client import AetherClient
from aether.api.server import AetherHandler, AetherServer, create_server, serve

__all__ = ["AetherClient", "AetherHandler", "AetherServer", "create_server", "serve"]
