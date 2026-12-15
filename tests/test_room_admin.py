"""Exercise local host provisioning without exposing an HTTP registration route."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from apps.rooms.server import RoomHTTPServer
from apps.rooms.storage import RoomStore
from apps.tracker.main import parse_room_link
from apps.tracker.room_admin import GuestOriginSettings, RoomAdmin, room_link
from apps.tracker.invitations import parse_invitation


class RoomAdminTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "rooms.sqlite3"

    def test_create_and_invite_persist_distinct_credentials(self):
        with closing(RoomStore(self.path)) as store:
            room, owner_token = store.create_room_with_owner("  Route 101 ", "May")
            guest, guest_token = store.invite_new_player(room.id, "Brendan")
            other, other_token = store.invite_new_player(room.id, "Brendan")
        with closing(RoomStore(self.path)) as store:
            self.assertEqual(store.list_rooms(), [room])
            self.assertEqual(room.name, "Route 101")
            self.assertEqual(store.authenticate(owner_token), room.owner_id)
            self.assertEqual(store.authenticate(guest_token), guest.player_id)
            self.assertEqual(store.authenticate(other_token), other.player_id)
            self.assertEqual(len(store.list_members(room.id)), 3)
            self.assertEqual(len({owner_token, guest_token, other_token}), 3)
            self.assertEqual(store.get_member(room.id, room.owner_id).joined_at, room.created_at)
        for token in (owner_token, guest_token, other_token):
            self.assertNotIn(token.encode(), self.path.read_bytes())

    def test_invalid_inputs_do_not_create_credentials(self):
        with closing(RoomStore(self.path)) as store:
            with self.assertRaises(ValueError):
                store.create_room_with_owner("", "May")
            with self.assertRaises(ValueError):
                store.create_room_with_owner("Route 101", "\n")
            with self.assertRaises(ValueError):
                store.invite_new_player(str(uuid4()), "May")
            self.assertEqual(store.list_rooms(), [])
            self.assertEqual(store.db.execute("SELECT count(*) FROM room_credentials").fetchone()[0], 0)

    def test_failed_member_insert_rolls_back_all_new_rows(self):
        with closing(RoomStore(self.path)) as store:
            room, token = store.create_room_with_owner("First", "May")
            with store.db:
                store.db.execute("""CREATE TRIGGER reject_new_member BEFORE INSERT ON room_members
                                    BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                store.create_room_with_owner("Second", "Brendan")
            with self.assertRaises(sqlite3.IntegrityError):
                store.invite_new_player(room.id, "Brendan")
            self.assertEqual(store.list_rooms(), [room])
            self.assertEqual(len(store.list_members(room.id)), 1)
            self.assertEqual(store.db.execute("SELECT count(*) FROM room_credentials").fetchone()[0], 1)
            self.assertEqual(store.authenticate(token), room.owner_id)

    def test_rotate_existing_player_without_changing_membership(self):
        with closing(RoomStore(self.path)) as store:
            room, owner_token = store.create_room_with_owner("First", "May")
            guest, previous = store.invite_new_player(room.id, "Brendan")
            replacement = store.provision_player(guest.player_id)
            self.assertIsNone(store.authenticate(previous))
            self.assertEqual(store.authenticate(replacement), guest.player_id)
            self.assertEqual(store.get_member(room.id, guest.player_id), guest)
            self.assertEqual(store.authenticate(owner_token), room.owner_id)

    def test_invitation_link_has_no_credential_and_requires_safe_transport(self):
        room_id = str(uuid4())
        for origin in ("http://127.0.0.1:8770", "https://192.168.1.10:8771"):
            self.assertEqual(parse_room_link(room_link(origin, room_id)), (origin, room_id))
        for origin in ("http://192.168.1.10:8770", "http://127.0.0.1:0", "https://user:pass@localhost",
                       "https://localhost/path", "https://localhost?token=x", "https://localhost#x"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                room_link(origin, room_id)

    def test_guest_origin_settings_persist_and_clear(self):
        settings = GuestOriginSettings(self.path)
        self.assertEqual(settings.load(), "")
        self.assertEqual(settings.save(" https://host.example.ts.net/ "), "https://host.example.ts.net")
        self.assertEqual(GuestOriginSettings(self.path).load(), "https://host.example.ts.net")
        self.assertFalse(self.path.exists())
        self.assertEqual(settings.save(""), "")
        self.assertEqual(settings.load(), "")
        self.assertFalse(settings.path.exists())

    def test_invalid_guest_origin_does_not_replace_saved_address(self):
        settings = GuestOriginSettings(self.path)
        origin = "https://host.example.ts.net"
        settings.save(origin)
        for value in ("http://127.0.0.1:8770", "http://host.example.ts.net", "https://host.example.ts.net/health",
                      "https://user:secret@host.example.ts.net", "https://host.example.ts.net?x=1",
                      "https://host.example.ts.net#invite=x", "https://host.example.ts.net:0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                settings.save(value)
            self.assertEqual(settings.load(), origin)

    def test_managed_remote_invite_and_renew_keep_host_local(self):
        admin = RoomAdmin.__new__(RoomAdmin)
        admin.database = self.path
        admin.origin = MagicMock()
        admin.origin.get.return_value = "http://127.0.0.1:8770"
        admin.guest_origin = "https://host.example.ts.net"
        admin.name, admin.owner, admin.guest = MagicMock(), MagicMock(), MagicMock()
        admin.name.get.return_value = "Room"
        admin.owner.get.return_value = "Host"
        admin.guest.get.return_value = "Guest"
        admin.refresh, admin.select_room = MagicMock(), MagicMock()
        admin.use_credentials, admin.status, admin.copy_button = MagicMock(), MagicMock(), MagicMock()
        admin.error = MagicMock(side_effect=AssertionError)
        admin.create()
        with closing(RoomStore(self.path)) as store:
            room = store.list_rooms()[0]
        self.assertEqual(parse_room_link(admin.use_credentials.call_args.args[0]), (admin.origin.get(), room.id))
        admin.selected_room = lambda: room
        admin.invite()
        link, code = parse_invitation(admin.invitation)
        self.assertEqual(parse_room_link(link), (admin.guest_origin, room.id))
        with closing(RoomStore(self.path)) as store:
            admin.members = store.list_members(room.id)
        guest_index = next(i for i, member in enumerate(admin.members) if member.player_id != room.owner_id)
        admin.member_list, admin.messagebox, admin.window = MagicMock(), MagicMock(), MagicMock()
        admin.member_list.current.return_value = guest_index
        admin.messagebox.askyesno.return_value = True
        admin.renew()
        renewed_link, renewed_code = parse_invitation(admin.invitation)
        self.assertEqual(renewed_link, link)
        self.assertNotEqual(code, renewed_code)
        admin.recover_host()
        self.assertEqual(parse_room_link(admin.use_credentials.call_args.args[0]), (admin.origin.get(), room.id))
        admin.guest_origin = ""
        self.assertEqual(parse_room_link(admin.guest_link(room.id)), (admin.origin.get(), room.id))

    def test_real_http_server_accepts_provisioned_members_only(self):
        with RoomHTTPServer(self.path, 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # Provision while the service is already running.
                with closing(RoomStore(self.path)) as store:
                    room, owner_token = store.create_room_with_owner("First", "May")
                    guest, guest_token = store.invite_new_player(room.id, "Brendan")
                    outsider_token = store.provision_player(str(uuid4()))
                origin = f"http://127.0.0.1:{server.server_port}"
                url = f"{origin}/v1/rooms/{room.id}"
                def request(token=None, *, method="GET", body=None, target=url):
                    headers = {"Authorization": f"Bearer {token}"} if token else {}
                    if body is not None:
                        headers["Content-Type"] = "application/json"
                    data = json.dumps(body).encode() if body is not None else None
                    try:
                        with urlopen(Request(target, headers=headers, method=method, data=data), timeout=3) as response:
                            return response.status, json.load(response)
                    except HTTPError as error:
                        with error:
                            return error.code, json.load(error)
                self.assertEqual(request(owner_token)[1]["viewer_id"], room.owner_id)
                self.assertEqual(request(guest_token)[1]["viewer_id"], guest.player_id)
                self.assertEqual(request()[0], 401)
                self.assertEqual(request(outsider_token)[0], 404)
                self.assertEqual(request(guest_token, method="POST", target=url + "/members",
                    body={"player_id": str(uuid4()), "display_name": "Outsider"})[0], 403)
            finally:
                server.shutdown()
                thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
