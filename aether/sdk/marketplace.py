"""Plugin marketplace with signed listings and revenue sharing.

Installing a listing never executes third-party code: it writes a validated
declarative definition and (optionally) registers a sandboxed agent built from
the runtime's own tool catalogue.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aether.agents.base import Agent
from aether.agents.registry import AgentRegistry
from aether.sdk.definition import AgentDefinition, DefinitionError, build_agent

PLATFORM_SHARE = 0.30


def _canonical(data: dict[str, Any]) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def sign_listing(data: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, _canonical(data), hashlib.sha256).hexdigest()


@dataclass
class Listing:
    id: str
    name: str
    version: str
    description: str
    author: str
    definition: dict[str, Any]
    price_usd: float = 0.0
    rating: float = 4.5
    downloads: int = 0
    verified: bool = True
    signature: str = ""
    tags: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "price_usd": self.price_usd,
            "rating": self.rating,
            "downloads": self.downloads,
            "verified": self.verified,
            "tags": self.tags,
            "capabilities": self.definition.get("tools", []),
            "revenue_share": 1 - PLATFORM_SHARE,
        }


def builtin_listings(key: bytes) -> list[Listing]:
    specs = [
        (
            "research-pack",
            "Research Pack",
            "Adds web research, summarisation and document reading.",
            ["web.search", "text.summarise", "fs.read"],
            0.0,
            ["research", "web"],
        ),
        (
            "data-analyst",
            "Data Analyst",
            "Adds CSV statistics, text analytics and arithmetic.",
            ["data.csv", "text.analyse", "calc"],
            4.99,
            ["data", "analytics"],
        ),
        (
            "system-ops",
            "System Ops",
            "Adds status reporting, self-healing and workload placement.",
            ["system.status", "system.heal", "hal.plan"],
            9.99,
            ["ops", "observability"],
        ),
        (
            "memory-curator",
            "Memory Curator",
            "Adds fact storage, retrieval and knowledge-graph exploration.",
            ["memory.remember", "memory.recall", "memory.graph"],
            2.99,
            ["memory", "knowledge"],
        ),
    ]
    listings = []
    for listing_id, name, description, tools, price, tags in specs:
        definition = AgentDefinition(
            name=listing_id.replace("-", "_"),
            description=description,
            version="1.0.0",
            author="Aether Labs",
            tools=tools,
            limits={"max_calls": 200},
        ).to_dict()
        signature = sign_listing({"id": listing_id, "version": "1.0.0", "definition": definition}, key)
        listings.append(
            Listing(
                id=listing_id,
                name=name,
                version="1.0.0",
                description=description,
                author="Aether Labs",
                definition=definition,
                price_usd=price,
                rating=4.7,
                signature=signature,
                tags=tags,
            )
        )
    return listings


class Marketplace:
    def __init__(self, install_dir: Path | str, key: bytes | None = None) -> None:
        self.install_dir = Path(install_dir)
        self.install_dir.mkdir(parents=True, exist_ok=True)
        self.key = key or b"aether-marketplace-key"
        self.listings: dict[str, Listing] = {listing.id: listing for listing in builtin_listings(self.key)}
        self.ledger_path = self.install_dir / "ledger.json"
        self._ledger: list[dict[str, Any]] = self._load_ledger()

    # -- catalogue --------------------------------------------------------
    def catalogue(self, query: str | None = None) -> list[dict[str, Any]]:
        items = list(self.listings.values())
        if query:
            needle = query.lower()
            items = [
                item
                for item in items
                if needle in item.id.lower()
                or needle in item.name.lower()
                or needle in item.description.lower()
                or any(needle in tag for tag in item.tags)
            ]
        return [item.as_dict() for item in sorted(items, key=lambda i: (-i.rating, i.name))]

    def get(self, listing_id: str) -> Listing | None:
        return self.listings.get(listing_id)

    # -- install ----------------------------------------------------------
    def install(self, listing_id: str, buyer: str = "user:local") -> dict[str, Any]:
        listing = self.get(listing_id)
        if listing is None:
            return {"ok": False, "reason": f"unknown listing {listing_id!r}"}
        expected = sign_listing(
            {"id": listing.id, "version": listing.version, "definition": listing.definition}, self.key
        )
        if listing.verified and listing.signature != expected:
            return {"ok": False, "reason": "signature mismatch"}

        try:
            definition = AgentDefinition.from_dict(listing.definition)
            definition.validate()
        except DefinitionError as exc:
            return {"ok": False, "reason": f"invalid definition: {exc}"}

        target = self.install_dir / f"{listing.id}.json"
        target.write_text(json.dumps({"listing": listing.as_dict(), "definition": definition.to_dict()}, indent=2), encoding="utf-8")
        listing.downloads += 1
        if listing.price_usd > 0:
            self._record_purchase(listing, buyer)
        return {"ok": True, "path": str(target), "listing": listing.as_dict()}

    def uninstall(self, listing_id: str) -> dict[str, Any]:
        target = self.install_dir / f"{listing_id}.json"
        if not target.exists():
            return {"ok": False, "reason": "not installed"}
        target.unlink()
        return {"ok": True}

    def installed(self) -> list[dict[str, Any]]:
        items = []
        for path in sorted(self.install_dir.glob("*.json")):
            if path.name == "ledger.json":
                continue
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                listing = record["listing"]
                listing["definition"] = record["definition"]
                items.append(listing)
            except (json.JSONDecodeError, KeyError):
                continue
        return items

    def load_agents(self, registry: AgentRegistry) -> list[Agent]:
        agents: list[Agent] = []
        for record in self.installed():
            definition = AgentDefinition.from_dict(record["definition"])
            agent = build_agent(definition)
            registry.register(agent)
            agents.append(agent)
        return agents

    # -- revenue ----------------------------------------------------------
    def _record_purchase(self, listing: Listing, buyer: str) -> None:
        author_share = round(listing.price_usd * (1 - PLATFORM_SHARE), 2)
        platform_share = round(listing.price_usd - author_share, 2)
        self._ledger.append(
            {
                "ts": time.time(),
                "listing": listing.id,
                "buyer": buyer,
                "amount": listing.price_usd,
                "author": listing.author,
                "author_share": author_share,
                "platform_share": platform_share,
            }
        )
        self._save_ledger()

    def revenue_report(self) -> dict[str, Any]:
        authors: dict[str, float] = {}
        total = 0.0
        for entry in self._ledger:
            authors[entry["author"]] = round(authors.get(entry["author"], 0.0) + entry["author_share"], 2)
            total += entry["amount"]
        return {
            "gross_usd": round(total, 2),
            "platform_usd": round(total * PLATFORM_SHARE, 2),
            "authors": authors,
            "transactions": len(self._ledger),
        }

    def _load_ledger(self) -> list[dict[str, Any]]:
        if self.ledger_path.exists():
            try:
                return json.loads(self.ledger_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return []
        return []

    def _save_ledger(self) -> None:
        self.ledger_path.write_text(json.dumps(self._ledger, indent=2), encoding="utf-8")
