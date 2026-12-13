"""Verify the room synchronization contract across independent SQLite files."""

from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from apps.rooms.storage import RoomStore
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.storage import TrackerStorage
from test_inventory_storage import snapshot


class RoomSyncTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.local = self.directory / "tracker.sqlite3"
        self.remote = self.directory / "rooms.sqlite3"
        self.room_id, self.owner_id, self.guest_id = (str(uuid4()) for _ in range(3))
        self.tracker = self.enterContext(closing(TrackerStorage(self.local, "emerald", "BPEE")))
        self.rooms = self.enterContext(closing(RoomStore(self.remote)))
        self.rooms.create_room(self.room_id, "Oldale", self.owner_id, "May")
        self.rooms.join_room(self.room_id, self.guest_id, "Brendan")

    def bind_owner(self):
        return self.rooms.bind_run(self.room_id, self.owner_id, enroll_run(self.tracker), "BPEE")

    def first_session(self):
        session = self.tracker.start_session()
        self.tracker.record_context_event(session, 0, "context_started", {})
        self.tracker.record(session, snapshot(1), [{"sequence": 1, "type": "INVENTORY_INITIALIZED", "data": {}}])
        return session

    def test_backfill_and_reconnect_preserve_evidence_with_bounded_batches(self):
        first = self.first_session()
        self.assertEqual(self.tracker.db.execute("SELECT COUNT(*) FROM run_sync_log").fetchone()[0], 0)
        binding = self.bind_owner()
        self.assertEqual(enroll_run(self.tracker), binding.source_id)
        self.tracker.end_session(first, (9, {"reason": "transport_closed"}))
        second = self.tracker.start_session()
        self.tracker.record_context_event(second, 0, "context_started", {})
        self.tracker.end_session(second)
        sent = read_batch(self.tracker, 0, limit=1)
        acknowledged = self.rooms.apply_batch(self.room_id, self.owner_id, sent)
        more = read_batch(self.tracker, acknowledged)
        with closing(RoomStore(self.remote)) as reopened:
            self.assertEqual(reopened.get_run(self.room_id, self.owner_id).last_position, acknowledged)
            self.assertEqual(reopened.apply_batch(self.room_id, self.owner_id, sent), acknowledged)
            last = reopened.apply_batch(self.room_id, self.owner_id, more)
            self.assertEqual(reopened.apply_batch(self.room_id, self.owner_id, sent), last)
            rows = reopened.read_facts(self.room_id, self.owner_id)
        self.assertEqual(rows, sent["facts"] + more["facts"])
        self.assertEqual(len(rows), 4)
        self.assertEqual([(row["session_id"], row["sequence"]) for row in rows if row["event_id"] is None],
                         [(first, 0), (first, 9), (second, 0)])
        inventory, = [row for row in rows if row["event_id"] is not None]
        self.assertEqual((inventory["session_id"], inventory["sequence"], inventory["event_index"]), (first, 1, 0))
        self.assertEqual(read_batch(self.tracker, last)["facts"], [])
        self.assertNotIn("emerald", sent.values())
        with closing(TrackerStorage(self.local, "emerald", "BPEE", run_mode="inspect")) as readonly:
            self.assertEqual(read_batch(readonly, 0)["facts"], rows)

    def test_rejects_unbound_sources_and_keeps_players_separate(self):
        owner = self.bind_owner()
        self.assertEqual(self.bind_owner(), owner)
        with self.assertRaisesRegex(ValueError, "different player"):
            self.rooms.bind_run(self.room_id, self.guest_id, owner.source_id, "BPEE")
        with closing(TrackerStorage(self.directory / "guest.sqlite3", "emerald", "BPEE")) as guest:
            source = enroll_run(guest)
            self.assertNotEqual(source, owner.source_id)
            self.rooms.bind_run(self.room_id, self.guest_id, source, "BPEE")
            with self.assertRaisesRegex(ValueError, "different run"):
                self.rooms.bind_run(self.room_id, self.owner_id, source, "BPEE")
            self.first_session()
            with self.assertRaisesRegex(ValueError, "does not match"):
                self.rooms.apply_batch(self.room_id, self.guest_id, read_batch(self.tracker, 0))
            self.rooms.apply_batch(self.room_id, self.owner_id, read_batch(self.tracker, 0))
            self.assertEqual(self.rooms.read_facts(self.room_id, self.guest_id), [])

    def test_conflicting_replay_and_partial_write_leave_cursor_unchanged(self):
        self.bind_owner()
        first = self.first_session()
        batch = read_batch(self.tracker, 0)
        last = self.rooms.apply_batch(self.room_id, self.owner_id, batch)
        altered = deepcopy(batch)
        altered["facts"][0]["payload"]["extra"] = True
        with self.assertRaisesRegex(ValueError, "acknowledged history"):
            self.rooms.apply_batch(self.room_id, self.owner_id, altered)
        self.tracker.record_context_event(first, 5, "observation_interrupted", {"reason": "frame_gap"})
        next_batch = read_batch(self.tracker, last)
        with self.assertRaisesRegex(ValueError, "acknowledged history"):
            self.rooms.apply_batch(self.room_id, self.owner_id, dict(next_batch, after=last + 10, facts=[]))
        duplicate = dict(batch["facts"][0], position=next_batch["facts"][0]["position"] + 1)
        with self.assertRaisesRegex(ValueError, "repeats a fact"):
            self.rooms.apply_batch(self.room_id, self.owner_id, dict(next_batch, facts=[*next_batch["facts"], duplicate]))
        self.assertEqual(self.rooms.get_run(self.room_id, self.owner_id).last_position, last)
        self.assertEqual(self.rooms.read_facts(self.room_id, self.owner_id), batch["facts"])
        self.assertGreater(self.rooms.apply_batch(self.room_id, self.owner_id, next_batch), last)

    def test_export_handles_sparse_positions_from_other_runs_in_same_database(self):
        self.bind_owner()
        session = self.tracker.start_session()
        self.tracker.record_context_event(session, 0, "context_started", {})
        with closing(TrackerStorage(self.local, "another", "BPEE")) as other:
            enroll_run(other)
            other_session = other.start_session()
            other.record_context_event(other_session, 0, "context_started", {})
            foreign_position = read_batch(other, 0)["facts"][0]["position"]
        self.tracker.record_context_event(session, 8, "observation_interrupted", {"reason": "frame_gap"})
        batch = read_batch(self.tracker, 0)
        first, last = batch["facts"]
        self.assertLess(first["position"], foreign_position)
        self.assertLess(foreign_position, last["position"])
        with self.assertRaisesRegex(ValueError, "Unknown synchronization cursor"):
            read_batch(self.tracker, foreign_position)
        self.assertEqual(self.rooms.apply_batch(self.room_id, self.owner_id, batch), last["position"])
        self.assertEqual(self.rooms.read_facts(self.room_id, self.owner_id), batch["facts"])

    def test_tracker_and_room_schema_upgrades_preserve_existing_data(self):
        session = self.first_session()
        with self.tracker.db:
            for trigger in ("sync_inventory_fact", "sync_context_fact"):
                self.tracker.db.execute(f"DROP TRIGGER {trigger}")
            self.tracker.db.execute("DROP TABLE run_sync_log")
            self.tracker.db.execute("DROP TABLE run_sync_sources")
            self.tracker.db.execute("PRAGMA user_version=8")
        with self.rooms.db:
            self.rooms.db.execute("DROP TABLE room_invitations")
            self.rooms.db.execute("DROP TABLE room_views")
            self.rooms.db.execute("DROP TABLE room_credentials")
            self.rooms.db.execute("DROP TABLE room_facts")
            self.rooms.db.execute("DROP TABLE room_runs")
            self.rooms.db.execute("PRAGMA user_version=1")
        with closing(TrackerStorage(self.local, "emerald", "BPEE", run_mode="resume")) as tracker:
            source = enroll_run(tracker)
            facts = read_batch(tracker, 0)["facts"]
        self.assertEqual({fact["session_id"] for fact in facts}, {session})
        self.assertEqual({fact["kind"] for fact in facts}, {"context_started", "INVENTORY_INITIALIZED"})
        with closing(RoomStore(self.remote)) as rooms:
            self.assertEqual(len(rooms.list_members(self.room_id)), 2)
            self.assertEqual(rooms.bind_run(self.room_id, self.owner_id, source, "BPEE").source_id, source)

    def test_release_backfill_appends_to_acknowledged_history_after_v10_upgrade(self):
        self.bind_owner()
        session = self.first_session()
        release = {"species": 280, "source": {"type": "cursor"}, "prompt_frame": 10, "frame": 20}
        with self.tracker.db:
            self.tracker.db.execute("DROP TRIGGER sync_context_fact")
            self.tracker.db.execute("""CREATE TRIGGER sync_context_fact AFTER INSERT ON context_events
                WHEN NEW.type <> 'pokemon_released' BEGIN
                INSERT INTO run_sync_log(run_id,session_id,context_sequence)
                SELECT r.run_id,NEW.session_id,NEW.sequence FROM sessions s
                JOIN run_sync_sources r ON r.run_id=s.run_id WHERE s.id=NEW.session_id;
            END""")
            self.tracker.db.execute("PRAGMA user_version=10")
        self.tracker.record_context_event(session, 4, "pokemon_released", release, "00000064:00000001")
        self.tracker.record_context_event(session, 5, "observation_interrupted", {"reason": "frame_gap"})
        before = read_batch(self.tracker, 0)
        acknowledged = self.rooms.apply_batch(self.room_id, self.owner_id, before)
        self.assertNotIn("pokemon_released", [fact["kind"] for fact in before["facts"]])
        with closing(TrackerStorage(self.local, "emerald", "BPEE", run_mode="resume")) as tracker:
            backfill = read_batch(tracker, acknowledged)
            fact, = backfill["facts"]
            self.assertEqual((fact["session_id"], fact["sequence"], fact["payload"]), (session, 4, release))
            last = self.rooms.apply_batch(self.room_id, self.owner_id, backfill)
            self.assertGreater(last, acknowledged)
            self.assertEqual(self.rooms.apply_batch(self.room_id, self.owner_id, before), last)
            tracker.record_context_event(session, 6, "pokemon_released", release, "00000064:00000001")
            live, = read_batch(tracker, last)["facts"]
            self.assertEqual((live["kind"], live["sequence"]), ("pokemon_released", 6))
        with closing(TrackerStorage(self.local, "emerald", "BPEE", run_mode="resume")) as tracker:
            self.assertEqual(read_batch(tracker, acknowledged)["facts"], [fact, live])
        with closing(TrackerStorage(self.local, "other-run", "BPEE")) as tracker:
            new_session = tracker.start_session()
            tracker.record_context_event(new_session, 0, "context_started", {})
            tracker.record_context_event(new_session, 1, "pokemon_released", release, "00000064:00000001")
            enroll_run(tracker)
            self.assertEqual([fact["kind"] for fact in read_batch(tracker, 0)["facts"]],
                             ["context_started", "pokemon_released"])
            local, = tracker.get_recent_releases()
            self.assertEqual(local["session_id"], new_session)
