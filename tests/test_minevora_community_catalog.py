"""Offline validation tests for read-only community catalogue adapter."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from minevora_community_catalog import (  # noqa: E402
    CommunityFeedError,
    fetch_community_servers,
    is_public_address,
    parse_feed,
)


def fixture(items):
    return json.dumps({
        "schema_version": 1,
        "edition": "Java",
        "categories": ["SkyBlock", "BedWars"],
        "items": items,
    }).encode("utf-8")


def record(**changes):
    data = {
        "id": "server-123",
        "name": "Test Server",
        "address": "play.example.net",
        "category": "SkyBlock",
        "description": "A sample survival server for validation.",
        "version": "1.21.1",
        "featured": False,
        "created_at": "2026-11-28",
    }
    data.update(changes)
    return data


class CommunityCatalogueTest(unittest.TestCase):
    def test_valid_server(self):
        items = parse_feed(fixture([record()]))
        self.assertEqual(len(items), 1)
        row = items[0].as_launcher_row()
        self.assertEqual(row["host"], "play.example.net")
        self.assertEqual(row["tags"], ["SkyBlock"])
        self.assertEqual(row["status"], "unknown")
        self.assertIsNone(row["players"])

    def test_deduplicates_addresses(self):
        items = parse_feed(fixture([record(), record(id="server-124", address="PLAY.example.net")]))
        self.assertEqual(len(items), 1)

    def test_blocks_private_addresses(self):
        for address in ["localhost", "192.168.0.1", "127.0.0.1:25565", "10.1.2.3", "172.16.4.5", "server.local", "invalid", "play.example.com:90000"]:
            with self.subTest(address=address):
                self.assertFalse(is_public_address(address))

    def test_public_addresses(self):
        for address in ["play.example.com", "play.example.com:25565", "8.8.8.8:25565"]:
            with self.subTest(address=address):
                self.assertTrue(is_public_address(address))

    def test_rejects_new_schema(self):
        payload = json.loads(fixture([]))
        payload["schema_version"] = 2
        with self.assertRaises(CommunityFeedError):
            parse_feed(json.dumps(payload))

    def test_skips_invalid_records(self):
        items = parse_feed(fixture([
            record(category="Unapproved", address="a.example.org"),
            record(name="x", address="b.example.org"),
            record(address="192.168.1.1"),
            record(featured="true", address="c.example.org"),
            record(),
        ]))
        self.assertEqual(len(items), 1)

    def test_size_limit(self):
        with self.assertRaises(CommunityFeedError):
            parse_feed(b"x" * 512001)

    @patch("minevora_community_catalog.urlopen")
    def test_network_request(self, mock_urlopen):
        response = MagicMock()
        response.read.return_value = fixture([record()])
        mock_urlopen.return_value.__enter__.return_value = response
        items = fetch_community_servers(timeout=3)
        self.assertEqual(len(items), 1)
        mock_urlopen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
