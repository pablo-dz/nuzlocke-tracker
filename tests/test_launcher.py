"""Exercise desktop launch arguments and the real worker lifecycle without Tk."""

from contextlib import closing, nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
import os
import re
import socket
import sqlite3
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from apps.rooms.server import RoomHTTPServer
from apps.rooms.storage import RoomStore
from apps.tracker.launcher import TrackerProcess, build_launch
from apps.tracker.main import main
from apps.tracker.storage import TrackerStorage
from test_inventory_receiver import snapshot, wire
from test_room_http import QuietHandler


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "tracker #1.sqlite3"
        self.room = str(uuid4())
        self.link = f"http://127.0.0.1:8770/dashboard?room={self.room}"
        self.token = "A" * 43

    def test_shell_free_arguments_and_private_credentials(self):
        name = '--odd name; echo "hello"'
        with patch.dict(os.environ, {"NUZLOCKE_ROOM_TOKEN": "ambient"}):
            args, env = build_launch(self.path, "start", name, profile="hardcore", room_link=self.link,
                                     token=self.token, remember=True)
            self.assertIn(f"--start={name}", args)
            self.assertIn("--remember-token", args)
            self.assertIn("hardcore", args)
            self.assertNotIn(self.token, " ".join(args))
            self.assertEqual(env["NUZLOCKE_ROOM_TOKEN"], self.token)
            self.assertEqual(os.environ["NUZLOCKE_ROOM_TOKEN"], "ambient")
            args, env = build_launch(self.path, "resume", name, room_link=self.link)
            self.assertNotIn("--rules", args)
            self.assertNotIn("NUZLOCKE_ROOM_TOKEN", env)

    def test_invalid_combinations(self):
        for action, name, options in (("resume", "x", {"profile": "classic"}),
                                      ("start", " ", {}),
                                      ("start", "x", {"token": self.token}),
                                      ("start", "x", {"room_link": self.link, "remember": True}),
                                      ("start", "x", {"room_link": self.link, "ca": str(self.path)}),
                                      ("start", "x", {"room_link": self.link + "&token=secret"})):
            with self.subTest(action=action, options=options), self.assertRaises(ValueError):
                build_launch(self.path, action, name, **options)
        self.assertFalse(self.path.exists())

    def test_gui_prompt_reuses_the_same_vault_contract(self):
        vault = MagicMock()
        vault.get_password.return_value = self.token
        prompt = MagicMock(return_value=self.token)
        with (patch.dict(os.environ, {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("sys.stdin.isatty", return_value=False),
              patch("apps.tracker.main.background_sync", return_value=nullcontext()),
              redirect_stdout(StringIO()) as output):
            main(["--database", str(self.path), "--start", "gui", "--room-link", self.link,
                  "--remember-token"], receiver=MagicMock(), token_prompt=prompt)
            main(["--database", str(self.path), "--resume", "gui", "--room-link", self.link],
                 receiver=MagicMock(), token_prompt=prompt)
        prompt.assert_called_once_with("http://127.0.0.1:8770", use_environment=False)
        self.assertEqual(vault.set_password.call_args.args[:2], vault.get_password.call_args.args)
        self.assertNotIn(self.token, output.getvalue())

    def start_worker(self, action="start", **options):
        args, env = build_launch(self.path, action, "gui", **options)
        # Exercise the actual worker with an ephemeral port so tests do not
        # interfere with a running tracker on the user's machine.
        args[2:4] = ["-c", "from apps.tracker import main; main.INVENTORY_PORT = 0; main.native_store = lambda: None; "
                            "from apps.tracker.launcher_worker import run; run()"]
        child = TrackerProcess(args, env)
        self.addCleanup(self.cleanup_child, child)
        return child

    def cleanup_child(self, child):
        child.stop()
        try:
            child.process.wait(timeout=5)
        except TimeoutExpired:
            child.process.kill()
            child.process.wait(timeout=5)
            raise
        finally:
            child._reader.join(timeout=5)

    def wait_for(self, child, needle):
        output = ""
        deadline = monotonic() + 8
        while monotonic() < deadline:
            output += "".join(child.drain())
            if needle in output:
                return output
            if child.poll() is not None:
                break
            sleep(0.02)
        self.fail(f"Missing {needle!r} in output: {output}")

    def finish(self, child, expected=0):
        deadline = monotonic() + 8
        while child.poll() is None and monotonic() < deadline:
            sleep(0.02)
        self.assertEqual(child.poll(), expected)
        return "".join(child.drain())

    def test_worker_start_resume_and_graceful_stop_with_live_socket(self):
        child = self.start_worker(profile="hardcore")
        output = self.wait_for(child, "Waiting for mGBA")
        port = int(re.search(r"Listening on 127.0.0.1:(\d+)", output)[1])
        self.assertIn("Level cap stages: 9", output)
        with socket.create_connection(("127.0.0.1", port), timeout=3) as emulator:
            emulator.sendall(wire(snapshot(1)))
            self.wait_for(child, "[DB] State updated")
            child.stop()
            self.assertIn("Session ended", self.finish(child))
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions WHERE ended_at IS NULL").fetchone(), (0,))
        child = self.start_worker("resume")
        output = self.wait_for(child, "Waiting for mGBA")
        self.assertIn("Level cap stages: 9", output)
        self.assertIn("Last stored snapshot: #1", output)
        child.stop()
        self.finish(child)
        self.assertEqual(len(TrackerStorage.list_runs(self.path)), 1)

    def test_worker_room_sync_uses_real_http_and_never_logs_token(self):
        database = self.path.with_name("rooms.sqlite3")
        player = str(uuid4())
        with closing(RoomStore(database)) as store:
            token = store.provision_player(player)
            store.create_room(self.room, "Test room", player, "May")
        with RoomHTTPServer(database, 0) as server:
            server.RequestHandlerClass = QuietHandler
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                link = f"http://127.0.0.1:{server.server_port}/dashboard?room={self.room}"
                child = self.start_worker(room_link=link, token=token)
                output = self.wait_for(child, "[SYNC] Room connected")
                self.assertNotIn(token, output)
                child.stop()
                self.assertNotIn(token, self.finish(child))
                with closing(RoomStore(database)) as store:
                    self.assertIsNotNone(store.get_run(self.room, player))
                self.assertNotIn(token.encode(), self.path.read_bytes())
            finally:
                server.shutdown()
                thread.join(timeout=3)

    def test_missing_token_worker_exits_without_creating_run(self):
        # An isolated database has no saved vault entry on any OS.
        child = self.start_worker(room_link=self.link)
        output = self.finish(child, expected=2)
        self.assertIn("room token", output)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
