"""Cover mixed-stream persistence and failure boundaries with local sockets."""

from contextlib import closing, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest

from apps.tracker.main import handle_inventory_connection
from apps.tracker.storage import TrackerStorage


def context(sequence, kind, data):
    return dict(schema_version=3, type="game_context", game_code="BPEE",
                sequence=sequence, kind=kind, data=data)


def inventory(sequence, *party):
    return dict(schema_version=2, type="inventory_snapshot", game_code="BPEE",
                sequence=sequence, party=list(party), storage=[])


RIVAL = dict(pid=42, ot_id=91, species=290, slot=1, level=5)
CAPTURED = dict(RIVAL, ot_id=123, moves=[1, 0, 0, 0], hp=12, max_hp=12)
EVIDENCE = dict(status="observed", battle_type="wild", flags=4, opponents=[RIVAL],
                opponents_frame=10, map_id=16, map_frame=12)
BATTLE_STATE = dict(active=True, first_frame=9, frame=12, encounter=EVIDENCE, partial=False)
BATTLE_EXIT = dict(kind="battle_exited", first_frame=9, frame=100, partial=False, flags=4,
                   raw_outcome=7, last_active_outcome=7, candidate_frame=51, candidate_outcome=7,
                   outcome=7, outcome_status="observed", encounter=EVIDENCE)
CAPTURE = dict(kind="encounter_result", capture_status="confirmed", battle=BATTLE_EXIT,
               pokemon=dict(CAPTURED, container="party"), inventory_frame=50)


class GameContextTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "tracker.sqlite3"
        self.store = self.enterContext(closing(TrackerStorage(self.path, "context-test", "BPEE")))

    def receive(self, *messages):
        payload = b"".join((json.dumps(message) + "\n").encode() for message in messages)
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()):
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver, self.store)

    def context_rows(self):
        return [(seq, kind, identity, json.loads(raw)) for seq, kind, identity, raw in
                self.store.db.execute("""SELECT sequence,type,pokemon_id,payload
                    FROM context_events ORDER BY sequence""")]

    def test_mixed_stream_keeps_inventory_checkpoint_and_save_only_significant_context(self):
        self.receive(inventory(1), context(1, "context_state", BATTLE_STATE),
                     inventory(2, CAPTURED), context(2, "encounter_result", CAPTURE),
                     context(3, "context_state", dict(active=False, frame=100)))
        start, caught, ended = self.context_rows()
        self.assertEqual(start[:3], (0, "context_started", None))
        self.assertEqual(caught[:3], (2, "encounter_result", "0000007B:0000002A"))
        self.assertEqual(caught[3]["location"], {"type": "party", "slot": 1})
        self.assertEqual(caught[3]["battle"]["encounter"]["map_id"], 16)
        self.assertNotIn("pokemon", caught[3])
        self.assertEqual(ended[3], {"reason": "transport_closed", "last_context_frame": 100})
        self.assertEqual(self.store.get_checkpoint()["sequence"], 2)

    def test_context_sequence_gap_closes_stream(self):
        self.receive(context(1, "context_state", BATTLE_STATE),
                     context(3, "context_state", dict(active=False, frame=100)), inventory(1))
        self.assertIsNone(self.store.get_checkpoint())
        self.assertEqual(self.context_rows()[-1][:3], (2, "observation_interrupted", None))
        self.assertEqual(self.context_rows()[-1][3]["reason"], "context_sequence_gap")

    def test_reject_inconsistent_or_unbacked_capture(self):
        wrong = deepcopy(CAPTURE)
        wrong["battle"]["candidate_outcome"] = 4
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", wrong))
        self.receive(inventory(1), context(1, "encounter_result", CAPTURE))
        self.assertEqual([(kind, data["reason"]) for _, kind, _, data in self.context_rows()],
                         [("observation_interrupted", "invalid_context")] * 2)

    def test_invalid_inventory_resynchronizes_without_inferring_faint(self):
        self.receive(inventory(1, CAPTURED), context(1, "inventory_invalid", {"frame": 50}),
                     inventory(2, dict(CAPTURED, hp=0)))
        events = self.store.db.execute("SELECT type FROM events ORDER BY sequence").fetchall()
        self.assertEqual(events, [("INVENTORY_INITIALIZED",)] * 2)
        self.assertEqual(self.store.get_checkpoint()["party"][0]["hp"], 0)

    def test_restart_marks_stale_context_session_closed(self):
        session = self.store.start_session()
        self.store.record_context_event(session, 0, "context_started", {})
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as reopened:
            reopened.start_session()
            data, = reopened.db.execute("SELECT payload FROM context_events WHERE sequence=1").fetchone()
            self.assertEqual(json.loads(data), {"reason": "receiver_restarted"})

    def test_v2_db_migration_keeps_checkpoint_and_history(self):
        self.receive(inventory(1, CAPTURED))
        with self.store.db:
            self.store.db.execute("DROP TABLE context_events")
            self.store.db.execute("PRAGMA user_version=2")
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (3,))
            self.assertEqual(upgraded.get_checkpoint()["party"][0]["pid"], CAPTURED["pid"])
            self.assertEqual(upgraded.db.execute("SELECT type FROM events").fetchall(),
                             [("INVENTORY_INITIALIZED",)])
            with self.assertRaises(ValueError):
                session, = upgraded.db.execute("SELECT id FROM sessions").fetchone()
                upgraded.record_context_event(session, 1, "inventory_invalid", {})
            self.assertEqual(upgraded.db.execute("SELECT COUNT(*) FROM context_events").fetchone(), (0,))

    def test_context_write_error_rolls_back_and_closes_session(self):
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_context BEFORE INSERT ON context_events
                WHEN NEW.type='encounter_result' BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE), inventory(2))
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")
        self.assertNotIn("encounter_result", [row[1] for row in self.context_rows()])
