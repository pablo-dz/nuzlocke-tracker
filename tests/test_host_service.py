"""Exercise the owned desktop room server using real loopback HTTP."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import json
import unittest
from unittest.mock import MagicMock

from apps.rooms.storage import RoomStore
from apps.tracker.host_service import HostService
from apps.tracker.launcher import Launcher
from apps.tracker.room_admin import room_link
from apps.tracker.room_client import RoomClient
from apps.tracker.invitations import redeem, invitation_link


class HostServiceTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "nested" / "rooms.sqlite3"
        self.host = HostService(self.path, 0)
        self.addCleanup(self.host.stop)

    def test_start_once_stop_and_restart_preserves_room(self):
        self.assertFalse(self.path.exists())
        self.host.start()
        self.assertTrue(self.host.running)
        address, port = self.host.server.server_address
        self.assertEqual(address, "127.0.0.1")
        with urlopen(f"http://{address}:{port}/health", timeout=3) as response:
            self.assertEqual(json.load(response)["service"], "nuzlocke-rooms")
        server = self.host.server
        self.host.start()
        self.assertIs(self.host.server, server)
        with closing(RoomStore(self.path)) as store:
            room, _ = store.create_room_with_owner("Test", "Host")
        self.host.stop()
        self.assertFalse(self.host.running)
        self.assertEqual(server.socket.fileno(), -1)
        self.host.stop()
        self.host.port = port
        self.host.start()
        self.assertEqual(self.host.server.server_port, port)
        with closing(RoomStore(self.path)) as store:
            self.assertEqual(store.list_rooms(), [room])

    def test_invitation_on_managed_server(self):
        self.host.start()
        origin = f"http://127.0.0.1:{self.host.server.server_port}"
        with closing(RoomStore(self.path)) as store:
            room, token = store.create_room_with_owner("Room", "Host")
            guest, code = store.invite_guest(room.id, "Guest")
        profile = redeem(invitation_link(room_link(origin, room.id), code))
        self.assertEqual(RoomClient(origin, room.id, token)._request("GET", "", None)["viewer_id"], room.owner_id)
        self.assertEqual(RoomClient(origin, room.id, profile["token"])._request("GET", "", None)["viewer_id"], guest.player_id)

    def test_port_conflict_does_not_attach_to_or_stop_existing_server(self):
        self.host.start()
        other = HostService(self.path.parent / "other.sqlite3", self.host.server.server_port)
        self.addCleanup(other.stop)
        with self.assertRaisesRegex(ValueError, "otro servidor"):
            other.start()
        self.assertFalse(other.running)
        other.stop()
        self.assertTrue(self.host.running)
        with urlopen(f"http://127.0.0.1:{self.host.server.server_port}/health", timeout=3) as response:
            self.assertEqual(response.status, 200)

    def test_closing_host_requires_confirmation_and_does_not_stop_on_cancel(self):
        launcher = Launcher.__new__(Launcher)
        launcher.child = None
        launcher.closing = False
        launcher.host_service = self.host
        launcher.root = MagicMock()
        launcher.messagebox = MagicMock()
        self.host.start()
        launcher.messagebox.askyesno.return_value = False
        launcher.close()
        self.assertTrue(self.host.running)
        launcher.root.destroy.assert_not_called()
        launcher.messagebox.askyesno.return_value = True
        launcher.close()
        self.assertFalse(self.host.running)
        launcher.root.destroy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
