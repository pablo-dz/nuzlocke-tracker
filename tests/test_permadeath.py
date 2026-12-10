"""Verify permanent rule state through the normal inventory receiver."""

import io
import json
import socket
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from apps.tracker.main import handle_inventory_connection, main
from apps.tracker.storage import SCHEMA_VERSION, TrackerStorage


IDENTITY = "0000007B:0000002A"
POKEMON = {
    "pid": 42, "ot_id": 123, "species": 290, "slot": 1, "level": 5,
    "hp": 12, "max_hp": 12, "moves": [1, 0, 0, 0],
}


def snapshot(sequence, hp=None, storage=()):
    party = [] if hp is None else [dict(POKEMON, hp=hp)]
    return dict(schema_version=2, type="inventory_snapshot", game_code="BPEE",
                sequence=sequence, party=party, storage=list(storage))


def interruption(sequence):
    return dict(schema_version=3, type="game_context", game_code="BPEE",
                sequence=sequence, kind="observation_interrupted",
                data={"reason": "frame_rewind", "last_frame": 100, "frame": 10})


class PermadeathTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "tracker.sqlite3"
        self.store = self.enterContext(closing(TrackerStorage(self.path, "test", "BPEE")))

    def receive(self, *messages, game_context=True):
        if game_context:
            state = dict(schema_version=3, type="game_context", game_code="BPEE", sequence=1,
                         kind="context_state", data={"frame": 1, "active": False})
            messages = (state, *messages)
        payload = b"".join((json.dumps(message) + "\n").encode() for message in messages)
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()) as output:
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver, self.store)
            return output.getvalue()

    def events(self, kind):
        return self.store.db.execute(
            "SELECT id FROM events WHERE type=? ORDER BY id", (kind,)).fetchall()

    def test_healing_and_repeated_faint_keep_first_evidence_across_sessions(self):
        self.store.enable_permadeath()
        output = self.receive(snapshot(1, 12), snapshot(2, 0), snapshot(2, 0),
                              snapshot(3, 12), snapshot(4, 0), snapshot(5, 12))
        death = self.store.get_permadeath(IDENTITY)
        self.assertEqual(death["event_id"], self.events("POKEMON_FAINTED")[0][0])
        self.assertEqual(death["sequence"], 2)
        self.assertEqual(len(self.events("POKEMON_FAINTED")), 2)
        self.assertEqual(len(self.events("POKEMON_REVIVED")), 2)
        self.assertEqual(output.count("[RULE] PERMADEATH"), 1)
        self.receive(snapshot(1, 12), interruption(2), snapshot(2, 5))
        with closing(TrackerStorage(self.path, "test", "BPEE")) as reopened:
            self.assertEqual(reopened.get_permadeath(IDENTITY), death)
            self.assertEqual(reopened.get_checkpoint()["party"][0]["hp"], 5)

    def test_activation_is_opt_in_prospective_and_run_scoped(self):
        self.receive(snapshot(1, 12), snapshot(2, 0))
        self.assertIsNone(self.store.get_permadeath(IDENTITY))
        self.store.enable_permadeath()
        self.store.enable_permadeath()
        self.assertIsNone(self.store.get_permadeath(IDENTITY))
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM permadeath_runs").fetchone(), (1,))
        with closing(TrackerStorage(self.path, "test", "BPEE")) as enabled:
            self.store = enabled
            self.receive(snapshot(1, 0), snapshot(2, 12), snapshot(3, 0))
            death = enabled.get_permadeath(IDENTITY)
            self.assertEqual(death["sequence"], 3)
            self.assertEqual(death["event_id"], self.events("POKEMON_FAINTED")[-1][0])
        with closing(TrackerStorage(self.path, "another", "BPEE")) as other:
            self.store = other
            self.receive(snapshot(1, 12), snapshot(2, 0))
            self.assertIsNone(other.get_permadeath(IDENTITY))

    def test_initial_zero_absence_and_pc_return_are_insufficient(self):
        self.store.enable_permadeath()
        self.receive(snapshot(1, 0), snapshot(2, 12), snapshot(3),
                     snapshot(4, storage=[dict(POKEMON, box=1)]), snapshot(5, 0))
        self.assertEqual(self.events("POKEMON_FAINTED"), [])
        self.assertIsNone(self.store.get_permadeath(IDENTITY))

    def test_sequence_and_context_gaps_are_insufficient(self):
        self.store.enable_permadeath()
        self.receive(snapshot(1, 12), snapshot(3, 0), snapshot(4, 12),
                     interruption(2), snapshot(5, 0))
        self.receive(snapshot(1, 0))
        self.assertEqual(len(self.events("SNAPSHOT_GAP")), 1)
        self.assertEqual(self.events("POKEMON_FAINTED"), [])
        self.assertIsNone(self.store.get_permadeath(IDENTITY))

    def test_legacy_inventory_without_context_keeps_the_faint_as_physical_evidence(self):
        self.store.enable_permadeath()
        self.receive(snapshot(1, 12), snapshot(2, 0), game_context=False)
        self.assertEqual(len(self.events("POKEMON_FAINTED")), 1)
        self.assertIsNone(self.store.get_permadeath(IDENTITY))

    def test_failed_projection_rolls_back_faint_and_inventory(self):
        self.store.enable_permadeath()
        with self.store.db:
            self.store.db.execute("""
                CREATE TRIGGER fail_rule BEFORE INSERT ON permadeath_deaths
                BEGIN SELECT RAISE(ABORT, 'rule write failed'); END
            """)
        output = self.receive(snapshot(1, 12), snapshot(2, 0), snapshot(3, 5))
        self.assertIn("Database write failed", output)
        self.assertNotIn("[RULE]", output)
        self.assertEqual(self.events("POKEMON_FAINTED"), [])
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)
        self.assertEqual(self.store.get_checkpoint()["party"][0]["hp"], 12)

    def test_cli_enables_the_rule_for_the_persistent_run(self):
        with (
            patch("apps.tracker.main.DATABASE_PATH", self.path),
            patch("apps.tracker.main.serve") as serve,
            patch("sys.argv", ["main.py", "--mode", "inventory", "--run", "test", "--permadeath"]),
            redirect_stdout(io.StringIO()),
        ):
            main()
        serve.assert_called_once()
        self.receive(snapshot(1, 12), snapshot(2, 0))
        self.assertIsNotNone(self.store.get_permadeath(IDENTITY))

    def test_cli_requires_persistent_inventory_for_activation(self):
        for args in (["--mode", "inventory"], ["--mode", "party", "--run", "test"]):
            with self.subTest(args=args):
                with (
                    patch("sys.argv", ["main.py", *args, "--permadeath"]),
                    patch("apps.tracker.main.serve") as serve,
                    redirect_stdout(io.StringIO()),
                    patch("sys.stderr", new_callable=io.StringIO),
                    self.assertRaises(SystemExit) as error,
                ):
                    main()
                self.assertEqual(error.exception.code, 2)
                serve.assert_not_called()

    def test_migrate_v3_preserving_context_inventory_and_history(self):
        self.receive(snapshot(1, 12), snapshot(2, 0), interruption(2))
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("DROP TABLE level_cap_findings")
            self.store.db.execute("DROP TABLE level_cap_stages")
            self.store.db.execute("DROP INDEX idx_context_continuity")
            self.store.db.execute("DROP TABLE capture_decisions")
            self.store.db.execute("DROP TABLE capture_zone_options")
            self.store.db.execute("DROP TABLE capture_opportunities")
            self.store.db.execute("DROP TABLE capture_zone_maps")
            self.store.db.execute("DROP TABLE permadeath_deaths")
            self.store.db.execute("DROP TABLE permadeath_runs")
            self.store.db.execute("PRAGMA user_version=3")
        self.store.close()
        with closing(TrackerStorage(self.path, "test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.db.execute("SELECT COUNT(*) FROM context_events").fetchone(), (3,))
            self.assertEqual(upgraded.get_checkpoint()["sequence"], 2)
            self.assertIsNone(upgraded.get_permadeath(IDENTITY))
            upgraded.enable_permadeath()
            self.assertIsNone(upgraded.get_permadeath(IDENTITY))
