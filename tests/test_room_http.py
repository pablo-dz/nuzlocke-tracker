"""Exercise the HTTP room API over connected sockets and a temporary database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPResponse
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from apps.rooms.server import MAX_BODY_BYTES, RoomHandler, RoomHTTPServer
from apps.rooms.storage import RoomStore


class QuietHandler(RoomHandler):
    def log_message(self, *_):
        pass


class RoomHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        database = Path(folder) / "rooms.sqlite3"
        self.server = SimpleNamespace(database=database)
        self.store = self.enterContext(closing(RoomStore(database)))
        self.executor = self.enterContext(ThreadPoolExecutor(max_workers=1))
        self.room, self.owner, self.guest, self.outsider, self.source = (str(uuid4()) for _ in range(5))
        self.owner_token = self.store.provision_player(self.owner)
        self.guest_token = self.store.provision_player(self.guest)
        self.outsider_token = self.store.provision_player(self.outsider)
        self.path = f"/v1/rooms/{self.room}"

    def request(self, method, path, token=None, body=None, headers=None):
        request_headers = {"Host": "localhost"}
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
        content = b""
        if body is not None:
            content = json.dumps(body).encode()
            request_headers.update({"Content-Type": "application/json", "Content-Length": str(len(content))})
        request_headers.update(headers or {})
        raw = [f"{method} {path} HTTP/1.0", *(f"{key}: {value}" for key, value in request_headers.items()), "", ""]
        client, server = socket.socketpair()
        with client, server:
            client.settimeout(3)
            server.settimeout(3)
            future = self.executor.submit(QuietHandler, server, ("local", 0), self.server)
            client.sendall("\r\n".join(raw).encode() + content)
            with closing(HTTPResponse(client)) as response:
                response.begin()
                raw = response.read()
                result = response.status, (json.loads(raw) if response.headers.get_content_type() == "application/json"
                                           else raw.decode())
            future.result(timeout=3)
        return result

    def add_members(self):
        created = {"room_id": self.room, "name": "Route 101", "display_name": "May"}
        status, room = self.request("POST", "/v1/rooms", self.owner_token, created)
        self.assertEqual(status, 200)
        self.assertEqual(room["owner_id"], self.owner)
        status, member = self.request("POST", self.path + "/members", self.owner_token,
                                      {"player_id": self.guest, "display_name": "Brendan"})
        self.assertEqual(status, 200)
        self.assertEqual(member["player_id"], self.guest)

    def test_api_discovery_is_public_but_room_data_needs_authentication(self):
        self.assertEqual(self.request("GET", "/")[1]["health"], "/health")
        self.assertEqual(self.request("GET", "/health"),
                         (200, {"status": "ok", "service": "nuzlocke-rooms", "api_version": 1}))
        self.assertEqual(self.request("GET", self.path)[0], 401)

    def test_dashboard_assets_and_species_catalog_are_served_without_a_token(self):
        status, page = self.request("GET", "/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("Abre tu sala", page)
        self.assertIn("/dashboard/app.js", page)
        self.assertEqual(self.request("GET", "/dashboard/species.json")[1]["280"], "Torchic")
        self.assertEqual(self.request("GET", "/dashboard/unknown.js")[0], 401)

    def test_private_network_listener_rejects_plain_http_before_opening_the_database(self):
        target = self.server.database.with_name("unexpected.sqlite3")
        with self.assertRaisesRegex(ValueError, "requires TLS"):
            RoomHTTPServer(target, 0, host="192.168.1.10")
        with self.assertRaisesRegex(ValueError, "specific private IPv4"):
            RoomHTTPServer(target, 0, host="0.0.0.0")
        self.assertFalse(target.exists())

    def test_only_members_can_read_and_only_owner_can_add_players(self):
        self.add_members()
        self.assertEqual(self.request("GET", self.path)[0], 401)
        self.assertEqual(self.request("GET", self.path, self.outsider_token)[0], 404)
        self.assertEqual(self.request("PUT", self.path + "/run", self.outsider_token,
                                      {"source_id": self.source, "game_code": "BPEE"})[0], 404)
        status, contents = self.request("GET", self.path, self.guest_token)
        self.assertEqual(status, 200)
        self.assertEqual(contents["viewer_id"], self.guest)
        self.assertEqual(contents["room"]["owner_id"], self.owner)
        self.assertEqual({member["player_id"] for member in contents["members"]}, {self.owner, self.guest})
        self.assertEqual(self.request("POST", self.path + "/members", self.guest_token,
                                      {"player_id": self.outsider, "display_name": "Guest"})[0], 403)

    def test_batches_can_retry_and_are_written_only_for_authenticated_player(self):
        self.add_members()
        binding = {"source_id": self.source, "game_code": "BPEE"}
        self.assertEqual(self.request("PUT", self.path + "/run", self.guest_token, binding)[1]["player_id"], self.guest)
        fact = {"position": 4, "session_id": str(uuid4()), "sequence": 0, "event_id": None, "event_index": None,
                "kind": "context_started", "pokemon_id": None, "occurred_at": "2026-12-10T12:00:00+00:00", "payload": {}}
        batch = {**binding, "version": 1, "after": 0, "facts": [fact]}
        path = self.path + "/facts"
        self.assertEqual(self.request("POST", path, self.owner_token, batch)[0], 400)
        self.assertEqual(self.request("POST", path, self.outsider_token, batch)[0], 404)
        self.assertEqual(self.request("POST", path, self.guest_token, dict(batch, player_id=self.owner))[0], 400)
        self.assertEqual(self.request("POST", path, self.guest_token, batch), (200, {"last_position": 4}))
        self.assertEqual(self.request("POST", path, self.guest_token, batch), (200, {"last_position": 4}))
        self.assertEqual(self.request("GET", self.path + "/run", self.guest_token)[1]["last_position"], 4)
        peer_path = f"{path}?player_id={self.guest}&after=0&limit=1"
        self.assertEqual(self.request("GET", peer_path, self.owner_token), (200, {"facts": [fact]}))
        self.assertEqual(self.request("GET", peer_path, self.outsider_token)[0], 404)

    def test_rotation_and_request_body_limits(self):
        self.add_members()
        token = self.store.provision_player(self.owner)
        self.assertEqual(self.request("GET", self.path, self.owner_token)[0], 401)
        self.assertEqual(self.request("GET", self.path, token)[0], 200)
        oversized = {"Content-Length": str(MAX_BODY_BYTES + 1), "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", self.path + "/facts", token, headers=oversized)[0], 413)

    def test_shared_view_reads_are_scoped_to_room_members(self):
        self.add_members()
        path = self.path + "/view"
        binding = {"source_id": self.source, "game_code": "BPEE"}
        self.assertEqual(self.request("PUT", self.path + "/run", self.guest_token, binding)[0], 200)
        review = {name: {"items": [], "has_more": False}
                  for name in ("permadeath", "capture_gaps", "capture_decisions", "level_caps")}
        state = dict(version=1, source_id=self.source, position=0, inventory=None, progress=None, review=review)
        self.assertEqual(self.request("PUT", path, self.owner_token, state)[0], 400)
        self.assertEqual(self.request("PUT", path, self.guest_token, dict(state, position=1))[0], 409)
        status, receipt = self.request("PUT", path, self.guest_token, state)
        self.assertEqual(status, 200)
        target = f"{path}?player_id={self.guest}"
        status, result = self.request("GET", target, self.owner_token)
        self.assertEqual((status, result["received_at"]), (200, receipt["received_at"]))
        self.assertEqual(result["observation"]["review"], review)
        self.assertEqual(self.request("GET", target, self.outsider_token)[0], 404)

    def test_schema_upgrade_keeps_room_and_accepts_provisioning(self):
        self.add_members()
        with self.store.db:
            self.store.db.execute("DROP TABLE room_invitations")
            self.store.db.execute("DROP TABLE room_views")
            self.store.db.execute("DROP TABLE room_credentials")
            self.store.db.execute("PRAGMA user_version=2")
        with closing(RoomStore(self.server.database)) as upgraded:
            token = upgraded.provision_player(self.owner)
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (6,))
        self.assertEqual(self.request("GET", self.path, token)[0], 200)
