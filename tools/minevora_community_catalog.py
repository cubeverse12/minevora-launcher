#!/usr/bin/env python3
"""MINEVORA community server feed (read-only).

Public listings approved by MINEVORA moderators are supplied as JSON by
https://minevora.pl/v4/data/servers.json; never mix this feed with locally
stored favorites or server credentials without a deliberate user action.

This adapter does NOT modify the main PySide6 UI by itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import ipaddress
import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


COMMUNITY_URL = "https://raw.githubusercontent.com/cubeverse12/cubeverse/main/v4/data/servers.json"
CATEGORIES = frozenset({
    "SkyBlock", "BedWars", "Survival", "SMP", "SkyWars",
    "OneBlock", "Lifesteal", "BoxPvP", "Duels", "Parkour",
    "Creative", "Prison", "RPG", "Minigry", "Inne",
})
MAX_RESPONSE_BYTES = 512_000
MAX_ITEMS = 2000
HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]{1,251}(?::[0-9]{1,5})?$", re.I)


class CommunityFeedError(ValueError):
    """Untrusted remote JSON is unavailable, malformed or unsupported."""


@dataclass(frozen=True)
class CommunityServer:
    id: str
    name: str
    address: str
    category: str
    description: str
    version: str
    featured: bool
    created_at: str

    def as_launcher_row(self) -> dict[str, Any]:
        """Adapt to MINEVORA server list keys; no assumed live player counts."""
        return {
            "id": self.id,
            "name": self.name,
            "host": self.address,
            "address": self.address,
            "description": self.description,
            "tags": [self.category],
            "version": self.version,
            "featured": self.featured,
            "source": "MINEVORA community",
            "players": None,
            "max_players": None,
            "status": "unknown",
        }


def is_public_address(address: str) -> bool:
    if not isinstance(address, str) or not HOST_RE.fullmatch(address):
        return False
    host, _, port = address.partition(":")
    if port and not (1 <= int(port) <= 65535):
        return False
    try:
        ip = ipaddress.IPv4Address(host)
        return ip.is_global
    except ipaddress.AddressValueError:
        pass
    if re.fullmatch(r"[0-9.]+", host):
        return False
    labels = host.lower().split(".")
    if len(labels) < 2 or any(
        not label or len(label) > 63 or label.startswith("-") or label.endswith("-")
        for label in labels
    ):
        return False
    return not host.lower().endswith((".local", ".lan", ".home", ".internal", ".localhost"))


def parse_feed(content: bytes | str) -> list[CommunityServer]:
    """Validate JSON schema and restrict the content to approved entries."""
    if isinstance(content, bytes):
        if len(content) > MAX_RESPONSE_BYTES:
            raise CommunityFeedError("Too many bytes in server catalogue")
        try:
            content = content.decode("utf-8")
        except UnicodeError as exc:
            raise CommunityFeedError("Invalid UTF-8 catalogue") from exc
    if len(content.encode("utf-8")) > MAX_RESPONSE_BYTES:
        raise CommunityFeedError("Too many bytes in server catalogue")
    try:
        feed = json.loads(content)
    except (TypeError, ValueError) as exc:
        raise CommunityFeedError("Invalid JSON catalogue") from exc
    if (
        not isinstance(feed, dict)
        or feed.get("schema_version") != 1
        or feed.get("edition") != "Java"
        or not isinstance(feed.get("items"), list)
        or len(feed["items"]) > MAX_ITEMS
    ):
        raise CommunityFeedError("Unsupported catalogue schema")
    items: list[CommunityServer] = []
    seen: set[str] = set()
    for raw in feed["items"]:
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        address = raw.get("address")
        category = raw.get("category")
        description = raw.get("description")
        version = raw.get("version", "")
        record_id = raw.get("id")
        created_at = raw.get("created_at", "")
        if not (
            isinstance(name, str) and 3 <= len(name.strip()) <= 55
            and isinstance(address, str) and is_public_address(address)
            and isinstance(category, str) and category in CATEGORIES
            and isinstance(description, str) and 20 <= len(description) <= 400
            and isinstance(version, str) and len(version) <= 60
            and isinstance(record_id, str)
            and 1 <= len(record_id) <= 64
            and re.fullmatch(r"[A-Za-z0-9-]+", record_id)
            and isinstance(created_at, str)
            and (not created_at or _valid_iso_date(created_at))
            and type(raw.get("featured", False)) is bool
        ):
            continue
        key = address.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append(CommunityServer(
            id=record_id,
            name=name.strip(),
            address=address.lower(),
            category=category,
            description=description.strip(),
            version=version.strip(),
            featured=raw.get("featured", False),
            created_at=created_at,
        ))
    return items


def _valid_iso_date(value: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def fetch_community_servers(*, timeout: float = 8.0) -> list[CommunityServer]:
    """Download on a worker thread, not in the Qt main event loop."""
    if not (1 <= timeout <= 30):
        raise ValueError("timeout must be 1–30 seconds")
    request = Request(
        COMMUNITY_URL,
        headers={"Accept": "application/json", "User-Agent": "MINEVORA-Launcher-Community/1.0"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            blob = response.read(MAX_RESPONSE_BYTES + 1)
    except (OSError, URLError, HTTPError) as exc:
        raise CommunityFeedError("Community server feed is unavailable") from exc
    return parse_feed(blob)


def load_for_launcher() -> list[dict[str, Any]]:
    """Read-only launcher-facing adapter, never changes favorites/settings."""
    return [row.as_launcher_row() for row in fetch_community_servers()]


if __name__ == "__main__":
    try:
        rows = load_for_launcher()
    except CommunityFeedError as exc:
        raise SystemExit(f"Feed error: {exc}") from exc
    print(json.dumps(rows, ensure_ascii=False, indent=2))
