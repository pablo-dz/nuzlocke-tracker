"""Invitation lifecycle, private storage and compatibility with room authentication."""
from contextlib import closing
from pathlib import Path
from secrets import token_urlsafe
import json
import ssl
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch, MagicMock
from uuid import uuid4

from apps.rooms.server import RoomHTTPServer
from apps.rooms.storage import RoomStore
from apps.tracker import invitations
from apps.tracker.launcher import Launcher
from apps.tracker.room_admin import room_link
from apps.tracker.room_client import RoomClient
from test_room_http import QuietHandler


class MemoryVault:
    def __init__(self):
        self.values = {}

    def set_password(self, service, account, value):
        self.values[service, account] = value

    def get_password(self, service, account):
        return self.values.get((service, account))


class InvitationsTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "rooms.sqlite3"
        self.store = self.enterContext(closing(RoomStore(self.path)))
        self.room, self.owner_token = self.store.create_room_with_owner("Route 101", "Host")

    def test_certificate_failure_is_reported_without_exposing_invitation(self):
        _, code = self.store.invite_guest(self.room.id, "Guest")
        link = invitations.invitation_link(room_link("https://rooms.example.test", self.room.id), code)
        with patch("apps.tracker.invitations.HTTPSConnection") as connection:
            connection.return_value.request.side_effect = ssl.SSLCertVerificationError("expired")
            with self.assertRaisesRegex(ValueError, "certificado HTTPS") as error:
                invitations.redeem(link)
            self.assertNotIn(code, str(error.exception))

    def test_invitation_is_private_one_use_and_room_specific(self):
        guest, code = self.store.invite_guest(self.room.id, "Guest")
        other, _ = self.store.create_room_with_owner("Other", "Host")
        token = token_urlsafe(32)
        self.assertFalse(self.store.has_player(guest.player_id))
        with self.assertRaises(ValueError):
            self.store.redeem_invitation(other.id, code, token)
        self.assertEqual(self.store.redeem_invitation(self.room.id, code, token), guest)
        self.assertEqual(self.store.authenticate(token), guest.player_id)
        with self.assertRaises(ValueError):
            self.store.redeem_invitation(self.room.id, code, token_urlsafe(32))
        self.assertEqual(self.store.authenticate(self.owner_token), self.room.owner_id)
        self.assertNotIn(code.encode(), self.path.read_bytes())
        self.assertNotIn(token.encode(), self.path.read_bytes())

    def test_expiry_renewal_and_preservation_of_identity(self):
        guest, code = self.store.invite_guest(self.room.id, "Guest")
        with self.store.db:
            self.store.db.execute("UPDATE room_invitations SET expires_at=0")
        with self.assertRaises(ValueError):
            self.store.redeem_invitation(self.room.id, code, token_urlsafe(32))
        code = self.store.renew_invitation(self.room.id, guest.player_id)
        old_token = token_urlsafe(32)
        self.store.redeem_invitation(self.room.id, code, old_token)
        run = self.store.bind_run(self.room.id, guest.player_id, str(uuid4()), "BPEE")
        old_code = self.store.renew_invitation(self.room.id, guest.player_id)
        code = self.store.renew_invitation(self.room.id, guest.player_id)
        self.assertEqual(self.store.authenticate(old_token), guest.player_id)
        with self.assertRaises(ValueError):
            self.store.redeem_invitation(self.room.id, old_code, token_urlsafe(32))
        new_token = token_urlsafe(32)
        self.store.redeem_invitation(self.room.id, code, new_token)
        self.assertIsNone(self.store.authenticate(old_token))
        self.assertEqual(self.store.authenticate(new_token), guest.player_id)
        self.assertEqual(self.store.get_run(self.room.id, guest.player_id), run)
        code = self.store.renew_invitation(self.room.id, guest.player_id)
        self.store.provision_player(guest.player_id)
        with self.assertRaises(ValueError):
            self.store.redeem_invitation(self.room.id, code, token_urlsafe(32))

    def test_invalid_invitation_does_not_consume_valid_slot(self):
        guest, code = self.store.invite_guest(self.room.id, "Guest")
        for bad_code, bad_token in (("short", token_urlsafe(32)), (code, "short"), (code, code)):
            with self.assertRaises(ValueError):
                self.store.redeem_invitation(self.room.id, bad_code, bad_token)
        self.assertEqual(self.store.redeem_invitation(self.room.id, code, token_urlsafe(32)), guest)

    def test_v5_upgrade_preserves_existing_members_and_credentials(self):
        with self.store.db:
            self.store.db.execute("DROP TABLE room_invitations")
            self.store.db.execute("PRAGMA user_version=5")
        with closing(RoomStore(self.path)) as upgraded:
            self.assertEqual(upgraded.authenticate(self.owner_token), self.room.owner_id)
            self.assertEqual(upgraded.get_room(self.room.id), self.room)
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (6,))
            member, code = upgraded.invite_guest(self.room.id, "Guest")
            self.assertEqual(upgraded.redeem_invitation(self.room.id, code, token_urlsafe(32)), member)

    def test_real_http_invitation_and_separate_profiles(self):
        guest, code = self.store.invite_guest(self.room.id, "Guest")
        with RoomHTTPServer(self.path, 0) as server:
            server.RequestHandlerClass = QuietHandler
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"
                link = room_link(origin, self.room.id)
                invitation = invitations.invitation_link(link, code)
                profile = invitations.redeem(invitation)
                self.assertEqual(profile["name"], "Guest")
                self.assertEqual(profile["link"], link)
                self.assertNotIn(profile["token"], invitation)
                self.assertEqual(self.store.authenticate(profile["token"]), guest.player_id)
                client = RoomClient(origin, self.room.id, profile["token"])
                self.assertEqual(client.bind(str(uuid4()), "BPEE"), 0)
                with self.assertRaisesRegex(ValueError, "ya utilizada"):
                    invitations.redeem(invitation)
                vault = MemoryVault()
                database = self.directory / "tracker.sqlite3"
                invitations.save_profile(vault, database, "guest", profile)
                self.assertEqual(invitations.load_profile(vault, database, "guest"), profile)
                self.assertIsNone(invitations.load_profile(vault, database, "host"))
                self.assertIsNone(invitations.load_profile(vault, database.with_name("other.sqlite3"), "guest"))
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_dashboard_handoff_requires_membership_and_is_one_use(self):
        with RoomHTTPServer(self.path, 0) as server:
            server.RequestHandlerClass = QuietHandler
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"
                link = room_link(origin, self.room.id)
                profile = {"link": link, "token": self.owner_token, "ca": ""}
                def post(room_id, route, body, token=None):
                    headers = {"Content-Type": "application/json"}
                    if token:
                        headers["Authorization"] = f"Bearer {token}"
                    request = Request(f"{origin}/v1/rooms/{room_id}/{route}",
                                      data=json.dumps(body).encode(), headers=headers)
                    try:
                        with urlopen(request, timeout=3) as response:
                            self.assertEqual(response.headers["Cache-Control"], "no-store")
                            return response.status, json.load(response)
                    except HTTPError as error:
                        with error:
                            return error.code, json.load(error)
                self.assertEqual(post(self.room.id, "dashboard-ticket", {})[0], 401)
                self.assertEqual(post(str(uuid4()), "dashboard-ticket", {}, self.owner_token)[0], 404)
                handoff = invitations.dashboard_access_link(profile)
                self.assertNotIn(self.owner_token, handoff)
                code = handoff.split("#access=")[1]
                self.assertEqual(post(str(uuid4()), "dashboard-access", {"code": code})[0], 400)
                self.assertEqual(post(self.room.id, "dashboard-access", {"code": code}), (200, {"token": self.owner_token}))
                self.assertEqual(post(self.room.id, "dashboard-access", {"code": code})[0], 400)
                code = invitations.dashboard_access_link(profile).split("#access=")[1]
                self.store.provision_player(self.room.owner_id)
                self.assertEqual(post(self.room.id, "dashboard-access", {"code": code})[0], 401)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_invitation_transport_and_vault_failure(self):
        code = token_urlsafe(32)
        for invalid in (f"http://192.168.1.5/dashboard?room={self.room.id}#invite={code}",
                        f"https://localhost/dashboard?room={self.room.id}&token=secret#invite={code}",
                        "https://localhost/dashboard?room=bad#invite=" + code, "just a code"):
            with self.assertRaises(ValueError):
                invitations.parse_invitation(invalid)
        with patch.object(invitations, "native_store", return_value=None):
            with self.assertRaisesRegex(ValueError, "llavero"):
                invitations.vault_required()

    def test_join_invitation_guides_direct_start_or_resume(self):
        _, code = self.store.invite_guest(self.room.id, "Guest")
        value = invitations.invitation_link(room_link("http://127.0.0.1:8770", self.room.id), code)
        for choice in (None, ("start", "new", "hardcore"), ("resume", "saved", None)):
            with self.subTest(choice=choice):
                launcher = Launcher.__new__(Launcher)
                launcher.child = None
                launcher.root = MagicMock()
                launcher.run_ids = ["saved"]
                launcher.pending_invitation = None
                launcher.pending_profile = None
                launcher.local_only = True
                for name in ("simpledialog", "messagebox", "link", "token", "remember", "room_status",
                             "name", "profile", "runs", "launch"):
                    setattr(launcher, name, MagicMock())
                launcher.simpledialog.askstring.return_value = value
                with (patch.object(invitations, "vault_required", return_value=MemoryVault()),
                      patch("apps.tracker.launcher.choose_invitation_run", return_value=choice) as dialog,
                      patch.object(invitations, "redeem") as redeem):
                    launcher.join_invitation()
                    dialog.assert_called_once_with(launcher.root, ("saved",))
                    redeem.assert_not_called()
                if choice is None:
                    launcher.launch.assert_not_called()
                    self.assertIsNone(launcher.pending_invitation)
                    self.assertTrue(launcher.local_only)
                else:
                    self.assertEqual(launcher.pending_invitation, value)
                    self.assertFalse(launcher.local_only)
                    launcher.launch.assert_called_once_with(choice[0])
                    if choice[0] == "start":
                        launcher.name.set.assert_called_once_with("new")
                        launcher.profile.set.assert_called_once_with("hardcore")
                    else:
                        launcher.runs.selection_set.assert_called_once_with("0")


    def test_launcher_uses_named_saved_profile_without_manual_credentials(self):
        launcher = Launcher.__new__(Launcher)
        launcher.database = self.directory / "tracker.sqlite3"
        launcher.pending_invitation = None
        launcher.pending_profile = dict(link=room_link("http://127.0.0.1:8770", self.room.id),
                                        token=self.owner_token, name="Host", ca="")
        launcher.local_only = False
        launcher.ca, launcher.link, launcher.room_status = MagicMock(), MagicMock(), MagicMock()
        launcher.ca.get.return_value = launcher.link.get.return_value = ""
        vault = MemoryVault()
        with patch.object(invitations, "native_store", return_value=vault):
            first = launcher.room_options("start", "host")
            launcher.pending_profile = None
            self.assertEqual(launcher.room_options("resume", "host"), first)
            self.assertEqual(launcher.room_options("resume", "different"), {})
            launcher.local_only = True
            self.assertEqual(launcher.room_options("resume", "host"), {})
            launcher.local_only = False
            self.assertEqual(launcher.room_options("resume", "host"), first)


if __name__ == "__main__":
    unittest.main()
