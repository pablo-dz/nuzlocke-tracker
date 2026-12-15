"""Tests for tracker startup and room synchronization recovery."""

from contextlib import closing, nullcontext, redirect_stderr, redirect_stdout
from getpass import GetPassWarning
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from apps.rooms.storage import RoomStore
from apps.tracker.main import INVENTORY_PORT, main, parse_room_link
from apps.tracker.room_client import DEFAULT_ROOM_URL, RetrySync, RoomClient, sync_loop
from apps.tracker.room_credentials import ACCOUNT, credential_service
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.storage import TrackerStorage


class TrackerRoomClientTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "tracker.sqlite3"
        self.room_id = str(uuid4())
        self.token = "A" * 43
        self.enterContext(patch("apps.tracker.main.native_store", return_value=None))

    def test_windows_https_uses_public_ca_bundle(self):
        with (patch("apps.tracker.room_client.sys.platform", "win32"),
              patch.dict("sys.modules", {"certifi": SimpleNamespace(where=lambda: "public.pem")}),
              patch("apps.tracker.room_client.ssl.create_default_context") as context):
            client = RoomClient("https://rooms.example.test", self.room_id, self.token)
            context.assert_called_once_with(cafile="public.pem")
            self.assertIs(client.tls, context.return_value)

    def test_explicit_ca_overrides_windows_public_bundle(self):
        with (patch("apps.tracker.room_client.sys.platform", "win32"),
              patch.dict("sys.modules", {"certifi": SimpleNamespace(where=lambda: "public.pem")}),
              patch("apps.tracker.room_client.ssl.create_default_context") as context):
            RoomClient("https://rooms.example.test", self.room_id, self.token, cafile="private.pem")
            context.assert_called_once_with(cafile="private.pem")

    def test_missing_optional_bundle_and_other_platforms_keep_default_verification(self):
        for platform in ("win32", "linux", "darwin"):
            with (self.subTest(platform=platform),
                  patch("apps.tracker.room_client.sys.platform", platform),
                  patch.dict("sys.modules", {"certifi": None}),
                  patch("apps.tracker.room_client.ssl.create_default_context") as context):
                RoomClient("https://rooms.example.test", self.room_id, self.token)
                context.assert_called_once_with(cafile=None)
                self.assertIsNone(RoomClient(DEFAULT_ROOM_URL, self.room_id, self.token).tls)

    def test_start_and_resume_enable_worker_without_changing_local_receiver(self):
        url = "http://127.0.0.1:9999"
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": self.token}),
              patch("apps.tracker.main.background_sync", side_effect=lambda *args: nullcontext()) as sync,
              patch("apps.tracker.main.serve") as serve, redirect_stdout(StringIO())):
            for action in ("--start", "--resume"):
                with patch("sys.argv", ["tracker", "--database", str(self.path), action, "save",
                                        "--room", self.room_id, "--room-url", url]):
                    main()
        start, resume = [call.args for call in sync.call_args_list]
        self.assertEqual(start[:4], resume[:4])
        self.assertEqual(start[:3], (self.path, "save", "BPEE"))
        self.assertEqual(start[4].port, 9999)
        self.assertEqual([call.args[0] for call in serve.call_args_list], [INVENTORY_PORT, INVENTORY_PORT])
        with closing(TrackerStorage(self.path, "save", "BPEE", run_mode="inspect")) as storage:
            self.assertEqual(read_batch(storage, 0)["source_id"], start[3])

    def test_rejects_missing_token_before_creating_a_run(self):
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}), redirect_stderr(StringIO()),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save", "--room", self.room_id]),
              self.assertRaises(SystemExit) as error):
            main()
        self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.path.exists())
        with self.assertRaisesRegex(ValueError, "127.0.0.1"):
            RoomClient("http://rooms.example.test", self.room_id, self.token)

    def test_dashboard_link_parses_local_and_https_origins(self):
        for origin in ("http://127.0.0.1:8770", "https://192.168.1.10:8770", "https://[::1]:8770"):
            with self.subTest(origin=origin):
                self.assertEqual(parse_room_link(f"{origin}/dashboard?room={self.room_id}"),
                                 (origin, self.room_id))

    def test_invalid_dashboard_links_are_rejected(self):
        for link in (f"http://192.168.1.10/dashboard?room={self.room_id}",
                     f"https://user@host/dashboard?room={self.room_id}",
                     f"https://host:0/dashboard?room={self.room_id}",
                     f"https://host:bad/dashboard?room={self.room_id}",
                     f"https://host/dashboard?room={self.room_id}&room={self.room_id}",
                     f"https://host/dashboard?room={self.room_id}&token=bad",
                     f"https://host/dashboard?room={self.room_id}#x",
                     f"https://host/other?room={self.room_id}",
                     "https://host/dashboard?room=bad", "https://host/dashboard", "\nhttps://host/dashboard"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                parse_room_link(link)

    def test_dashboard_link_start_and_resume_prompt_without_saving_token(self):
        origin = "http://127.0.0.1:9999"
        link = f"{origin}/dashboard?room={self.room_id}"
        output = StringIO()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.getpass.getpass", return_value=self.token) as prompt,
              patch("apps.tracker.main.background_sync", return_value=nullcontext()) as sync,
              patch("apps.tracker.main.serve") as serve, redirect_stdout(output)):
            for action in ("--start", "--resume"):
                with patch("sys.argv", ["tracker", "--database", str(self.path), action, "save",
                                        "--room-link", link]):
                    main()
        self.assertEqual(prompt.call_count, 2)
        self.assertIn(origin, prompt.call_args.args[0])
        self.assertEqual(sync.call_args_list[0].args[:4], sync.call_args_list[1].args[:4])
        self.assertEqual(sync.call_args.args[4].port, 9999)
        self.assertEqual(sync.call_args.args[4].room_path, f"/v1/rooms/{self.room_id}")
        self.assertEqual(serve.call_count, 2)
        self.assertNotIn(self.token, output.getvalue())
        self.assertNotIn(self.token.encode(), self.path.read_bytes())
        self.assertNotIn(self.token, (self.path.parent / "connect-mgba.lua").read_text())

    def test_dashboard_link_uses_existing_environment_token_without_prompt(self):
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": self.token}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.getpass.getpass") as prompt,
              patch("apps.tracker.main.background_sync", return_value=nullcontext()) as sync,
              patch("apps.tracker.main.serve"), redirect_stdout(StringIO()),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"])):
            main()
        prompt.assert_not_called()
        self.assertEqual(sync.call_args.args[4].headers["Authorization"], f"Bearer {self.token}")

    def test_dashboard_link_errors_do_not_create_a_run_or_prompt(self):
        link = f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"
        for args in (["--start", "save", "--room-link", link, "--room-url", DEFAULT_ROOM_URL],
                     ["--start", "save", "--room-link", link, "--room", self.room_id],
                     ["--list-runs", "--room-link", link],
                     ["--start", "save", "--room-link", "https://host/dashboard?room=bad"],
                     ["--start", "save", "--room-link", link]):
            with (self.subTest(args=args), patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
                  patch("sys.stdin.isatty", return_value=False),
                  patch("apps.tracker.main.getpass.getpass") as prompt, redirect_stderr(StringIO()),
                  patch("sys.argv", ["tracker", "--database", str(self.path), *args]),
                  self.assertRaises(SystemExit)):
                main()
            prompt.assert_not_called()
            self.assertFalse(self.path.exists())

    def test_dashboard_link_refuses_echoing_token_input(self):
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.getpass.getpass", side_effect=GetPassWarning),
              redirect_stderr(StringIO()) as errors,
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"]),
              self.assertRaises(SystemExit)):
            main()
        self.assertIn("Could not read a hidden token", errors.getvalue())
        self.assertFalse(self.path.exists())

    def test_remember_and_reuse_room_token(self):
        link = f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"
        vault = MagicMock()
        saved = {}
        vault.set_password.side_effect = lambda service, account, token: saved.update({(service, account): token})
        vault.get_password.side_effect = lambda service, account: saved.get((service, account))
        output = StringIO()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("apps.tracker.main.getpass.getpass", return_value=self.token) as prompt,
              patch("apps.tracker.main.background_sync", return_value=nullcontext()) as sync,
              patch("apps.tracker.main.serve"), redirect_stdout(output)):
            for action, flags in (("--start", ["--remember-token"]), ("--resume", [])):
                with patch("sys.argv", ["tracker", "--database", str(self.path), action, "save",
                                        "--room-link", link, *flags]):
                    main()
        key = credential_service(DEFAULT_ROOM_URL, self.room_id, self.path, "save")
        vault.set_password.assert_called_once_with(key, ACCOUNT, self.token)
        vault.get_password.assert_called_once_with(key, ACCOUNT)
        prompt.assert_called_once()
        self.assertEqual(sync.call_args_list[0].args[:4], sync.call_args_list[1].args[:4])
        self.assertEqual(sync.call_args.args[4].headers["Authorization"], f"Bearer {self.token}")
        self.assertNotIn(self.token, output.getvalue())
        self.assertNotIn(self.token.encode(), self.path.read_bytes())
        self.assertNotIn(self.token, (self.path.parent / "connect-mgba.lua").read_text())

    def test_remember_replaces_token_even_when_environment_is_set(self):
        link = f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"
        replacement = "B" * 43
        vault = MagicMock()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": self.token}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("apps.tracker.main.getpass.getpass", return_value=replacement) as prompt,
              patch("apps.tracker.main.background_sync", return_value=nullcontext()) as sync,
              patch("apps.tracker.main.serve"), redirect_stdout(StringIO()),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", link, "--remember-token"])):
            main()
        prompt.assert_called_once()
        vault.get_password.assert_not_called()
        vault.set_password.assert_called_once_with(
            credential_service(DEFAULT_ROOM_URL, self.room_id, self.path, "save"), ACCOUNT, replacement)
        self.assertEqual(sync.call_args.args[4].headers["Authorization"], f"Bearer {replacement}")

    def test_credential_scope_isolated_by_origin_room_database_and_run(self):
        args = (DEFAULT_ROOM_URL, self.room_id, self.path, "save")
        key = credential_service(*args)
        self.assertEqual(key, credential_service(*args))
        for index, replacement in enumerate(("https://other.example", str(uuid4()),
                                              self.directory / "other.sqlite3", "other")):
            other = list(args)
            other[index] = replacement
            self.assertNotEqual(key, credential_service(*other))

    def test_remember_requires_native_vault_and_interactive_room_link(self):
        link = f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"
        for flags, interactive in ((["--room-link", link], True), (["--room-link", link], False),
                                   (["--room", self.room_id], True)):
            with (self.subTest(flags=flags, interactive=interactive),
                  patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
                  patch("sys.stdin.isatty", return_value=interactive),
                  patch("apps.tracker.main.getpass.getpass") as prompt, redirect_stderr(StringIO()),
                  patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                     *flags, "--remember-token"]), self.assertRaises(SystemExit)):
                main()
            prompt.assert_not_called()
            self.assertFalse(self.path.exists())

    def test_invalid_token_is_never_saved(self):
        vault = MagicMock()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("apps.tracker.main.getpass.getpass", return_value="invalid"),
              redirect_stderr(StringIO()), self.assertRaises(SystemExit),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}",
                                 "--remember-token"])):
            main()
        vault.set_password.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_vault_read_failure_falls_back_to_hidden_prompt(self):
        vault = MagicMock()
        vault.get_password.side_effect = RuntimeError("secret backend detail")
        output = StringIO()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("apps.tracker.main.getpass.getpass", return_value=self.token) as prompt,
              patch("apps.tracker.main.background_sync", return_value=nullcontext()) as sync,
              patch("apps.tracker.main.serve"), redirect_stdout(output),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}"])):
            main()
        prompt.assert_called_once()
        vault.set_password.assert_not_called()
        self.assertIn("Saved credential unavailable", output.getvalue())
        self.assertNotIn("secret backend detail", output.getvalue())
        self.assertEqual(sync.call_args.args[4].headers["Authorization"], f"Bearer {self.token}")

    def test_vault_write_failure_does_not_prevent_tracking(self):
        vault = MagicMock()
        vault.set_password.side_effect = RuntimeError("secret backend detail")
        output = StringIO()
        with (patch.dict("os.environ", {"NUZLOCKE_ROOM_TOKEN": ""}),
              patch("sys.stdin.isatty", return_value=True),
              patch("apps.tracker.main.native_store", return_value=vault),
              patch("apps.tracker.main.getpass.getpass", return_value=self.token),
              patch("apps.tracker.main.background_sync", return_value=nullcontext()),
              patch("apps.tracker.main.serve") as serve, redirect_stdout(output),
              patch("sys.argv", ["tracker", "--database", str(self.path), "--start", "save",
                                 "--room-link", f"{DEFAULT_ROOM_URL}/dashboard?room={self.room_id}",
                                 "--remember-token"])):
            main()
        serve.assert_called_once()
        self.assertIn("Could not save the credential", output.getvalue())
        self.assertNotIn("secret backend detail", output.getvalue())

    def test_truncated_confirmation_is_retryable(self):
        client = RoomClient(DEFAULT_ROOM_URL, self.room_id, self.token)
        response = MagicMock(status=200, length=32)
        response.read.return_value = b'{"last_position":'
        with patch("apps.tracker.room_client.HTTPConnection") as connection:
            connection.return_value.getresponse.return_value.__enter__.return_value = response
            with self.assertRaises(RetrySync):
                client.send_batch({"facts": [{"position": 1}]})

    def test_lost_confirmation_rebinds_and_sends_only_new_facts(self):
        player = str(uuid4())
        with (closing(TrackerStorage(self.path, "save", "BPEE")) as tracker,
              closing(RoomStore(self.directory / "rooms.sqlite3")) as rooms, redirect_stdout(StringIO())):
            session = tracker.start_session()
            source = enroll_run(tracker)
            tracker.record_context_event(session, 0, "context_started", {})
            rooms.create_room(self.room_id, "Route 101", player, "Player")
            stop = Event()
            client = MagicMock()

            def bind(source_id, game):
                return rooms.bind_run(self.room_id, player, source_id, game).last_position

            def send(batch):
                position = rooms.apply_batch(self.room_id, player, batch)
                if batch["after"] == 0:
                    tracker.record_context_event(session, 1, "observation_interrupted", {"reason": "frame_gap"})
                    raise RetrySync("Connection closed after commit")
                stop.set()
                return position

            client.bind.side_effect = bind
            client.send_batch.side_effect = send
            with patch.object(stop, "wait", side_effect=[False, True]) as wait:
                sync_loop(self.path, "save", "BPEE", source, client, stop)
            wait.assert_called_once()
            self.assertTrue(stop.is_set())
            self.assertEqual(client.bind.call_count, 2)
            self.assertEqual([len(call.args[0]["facts"]) for call in client.send_batch.call_args_list], [1, 1])
            self.assertEqual(rooms.read_facts(self.room_id, player), read_batch(tracker, 0)["facts"])
