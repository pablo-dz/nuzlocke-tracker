"""Check coherent player views, bounded review history, and stale updates."""

from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from apps.rooms.storage import RoomStore
from apps.rooms.view import ViewConflict
from apps.tracker.inventory_events import InventoryEventDetector
from apps.tracker.level_caps import LevelCapFinding
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.room_view import REVIEW_LIMIT, read_room_view
from apps.tracker.storage import TrackerStorage
from test_inventory_storage import mon, snapshot


class RoomViewTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.tracker = self.enterContext(closing(TrackerStorage(folder / "tracker.sqlite3", "save", "BPEE")))
        self.rooms_file = folder / "rooms.sqlite3"
        self.rooms = self.enterContext(closing(RoomStore(self.rooms_file)))
        self.source = enroll_run(self.tracker)
        self.room, self.player = str(uuid4()), str(uuid4())
        self.rooms.create_room(self.room, "Oldale", self.player, "May")
        self.rooms.bind_run(self.room, self.player, self.source, "BPEE")
        self.session = self.tracker.start_session()

    def view(self, position):
        key, view = read_room_view(self.tracker, position, None)
        return key, dict(view, source_id=self.source)

    def test_view_can_advance_without_a_new_durable_fact_and_rejects_older_data(self):
        self.tracker.record_context_event(self.session, 1, "progress_observed", {"badge_mask": 1, "league_cleared": False})
        self.tracker.record(self.session, snapshot(1, [mon()], [mon(pid=2, box=1)]), [])
        self.assertIsNone(read_room_view(self.tracker, 0, None))
        batch = read_batch(self.tracker, 0)
        position = batch["facts"][-1]["position"]
        key, first = self.view(position)
        with self.assertRaises(ViewConflict):
            self.rooms.publish_view(self.room, self.player, first)
        self.rooms.apply_batch(self.room, self.player, batch)
        received = self.rooms.publish_view(self.room, self.player, first)
        self.assertEqual(self.rooms.publish_view(self.room, self.player, first), received)
        self.assertIsNone(read_room_view(self.tracker, position, key))
        self.assertEqual({item["location"] for item in first["inventory"]["items"]}, {"party", "box"})
        self.assertEqual(first["progress"]["badge_mask"], 1)
        self.assertNotIn("current", first["progress"])

        self.tracker.record(self.session, snapshot(2, [], [mon(pid=2, box=1)]), [])
        _, second = self.view(position)
        self.assertEqual(second["inventory"]["unknown_count"], 1)
        self.assertEqual([item["location"] for item in second["inventory"]["items"]], ["box"])
        self.rooms.publish_view(self.room, self.player, second)
        with self.assertRaises(ViewConflict):
            self.rooms.publish_view(self.room, self.player, first)
        with closing(RoomStore(self.rooms_file)) as reopened:
            self.assertEqual(reopened.get_view(self.room, self.player)["observation"]["inventory"]["sequence"], 2)

    def test_recent_releases_use_the_published_cursor_and_preserve_the_legacy_view(self):
        payload = {"species": 280, "source": {"type": "box", "box": 1, "slot": 2}, "prompt_frame": 40, "frame": 80}
        self.tracker.record_context_event(self.session, 1, "pokemon_released", payload, "00000064:00000001")
        first = self.rooms.apply_batch(self.room, self.player, read_batch(self.tracker, 0))
        self.rooms.publish_view(self.room, self.player, self.view(first)[1])
        for sequence in range(2, 24):
            self.tracker.record_context_event(self.session, sequence, "pokemon_released",
                                              payload, "00000064:00000001")
        batch = read_batch(self.tracker, first)
        invalid = deepcopy(batch)
        invalid["facts"][0]["payload"]["source"]["slot"] = 31
        with self.assertRaisesRegex(ValueError, "Invalid release source"):
            self.rooms.apply_batch(self.room, self.player, invalid)
        cursor = self.rooms.apply_batch(self.room, self.player, batch)
        legacy = self.rooms.get_view(self.room, self.player)
        self.assertNotIn("releases", legacy)
        prior = self.rooms.get_view(self.room, self.player, include_releases=True)
        self.assertEqual([fact["sequence"] for fact in prior["releases"]["items"]], [1])
        self.rooms.publish_view(self.room, self.player, self.view(cursor)[1])
        with self.rooms.db:
            self.rooms.db.execute("DROP TABLE room_invitations")
            self.rooms.db.execute("DROP INDEX idx_room_releases")
            self.rooms.db.execute("PRAGMA user_version=4")
        with closing(RoomStore(self.rooms_file)) as reopened:
            current = reopened.get_view(self.room, self.player, include_releases=True)
        self.assertTrue(current["releases"]["has_more"])
        self.assertEqual([fact["sequence"] for fact in current["releases"]["items"]], list(range(23, 3, -1)))
        self.assertEqual(current["observation"]["position"], cursor)

    def test_box_move_updates_the_shared_slot_at_the_same_journal_position(self):
        detector = InventoryEventDetector()
        for sample in (snapshot(1, [mon()]), snapshot(2, storage=[mon(box=1)])):
            self.tracker.record(self.session, sample, detector.observe(sample))
        position = self.rooms.apply_batch(self.room, self.player, read_batch(self.tracker, 0))
        _, before = self.view(position)
        first, = before["inventory"]["items"]
        self.assertEqual((first["location"], first["box"], first["slot"], first["level"]), ("box", 1, 1, 8))
        self.rooms.publish_view(self.room, self.player, before)

        held = snapshot(3)
        self.tracker.record(self.session, held, detector.observe(held))
        _, intermediate = self.view(position)
        self.assertEqual(intermediate["inventory"]["items"], [])
        self.assertEqual(intermediate["inventory"]["unknown_count"], 1)
        self.rooms.publish_view(self.room, self.player, intermediate)

        placed = snapshot(4, storage=[mon(box=2, slot=3)])
        self.tracker.record(self.session, placed, detector.observe(placed))
        self.assertEqual(read_batch(self.tracker, position)["facts"], [])
        _, after = self.view(position)
        self.rooms.publish_view(self.room, self.player, after)
        received = self.rooms.get_view(self.room, self.player)["observation"]
        self.assertEqual((received["position"], received["inventory"]["sequence"]), (position, 4))
        self.assertEqual(received["inventory"]["unknown_count"], 0)
        self.assertEqual(received["inventory"]["items"], [dict(first, box=2, slot=3)])
        with self.assertRaises(ViewConflict):
            self.rooms.publish_view(self.room, self.player, intermediate)

    def test_review_keeps_bounded_recent_evidence_without_truncating_local_history(self):
        self.tracker.record_context_event(self.session, 1, "progress_observed", {"badge_mask": 0, "league_cleared": False})
        identity = "00000064:00000001"
        for sequence in range(1, REVIEW_LIMIT + 3):
            finding = LevelCapFinding("review", identity, 8, 7, 1, sequence)
            self.tracker.record(self.session, snapshot(sequence, [mon()]), [], level_findings=[finding])
        position = self.rooms.apply_batch(self.room, self.player, read_batch(self.tracker, 0))
        _, view = self.view(position)
        latest = view["review"]["level_caps"]
        self.assertTrue(latest["has_more"])
        self.assertEqual(len(latest["items"]), REVIEW_LIMIT)
        self.assertEqual(latest["items"][0]["inventory_sequence"], REVIEW_LIMIT + 2)
        self.assertEqual(latest["items"][0]["progress_sequence"], 1)
        self.assertEqual(len(self.tracker.get_rule_review()[-1]), REVIEW_LIMIT + 2)
        self.rooms.publish_view(self.room, self.player, view)

    def test_box_levels_enrich_a_persisted_view_without_changing_its_observation_revision(self):
        missing_exp = mon(pid=4, box=1, slot=3)
        del missing_exp["experience"]
        self.tracker.record(self.session, snapshot(1, [mon(level=9)], [
            mon(pid=2, box=1), mon(pid=3, box=1, slot=2, is_egg=True), missing_exp,
        ]), [])
        position = self.rooms.apply_batch(self.room, self.player, read_batch(self.tracker, 0))
        _, current = self.view(position)
        current_items = current["inventory"]["items"]
        self.assertEqual({item["slot"]: item["level"] for item in current_items if item["location"] == "box"},
                         {1: 8, 2: None, 3: None})
        self.assertEqual(next(item["level"] for item in current_items if item["location"] == "party"), 9)
        self.assertNotIn("level", self.tracker.get_checkpoint()["storage"][0])

        old = deepcopy(current)
        next(item for item in old["inventory"]["items"] if item["level"] == 8)["level"] = None
        received_at = self.rooms.publish_view(self.room, self.player, old)
        self.assertEqual(self.rooms.publish_view(self.room, self.player, current), received_at)
        self.assertEqual(self.rooms.publish_view(self.room, self.player, old), received_at)
        self.assertEqual(self.rooms.get_view(self.room, self.player)["observation"]["inventory"], current["inventory"])

        for location in ("box", "party"):
            changed = deepcopy(current)
            next(item for item in changed["inventory"]["items"] if item["location"] == location)["level"] = 10
            with self.assertRaises(ViewConflict):
                self.rooms.publish_view(self.room, self.player, changed)

    def test_inventory_validation_preserves_shared_view_and_source_binding(self):
        self.tracker.record(self.session, snapshot(1, [mon()]), [])
        _, current = self.view(0)
        wrong = deepcopy(current)
        wrong["inventory"]["items"] *= 2
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.rooms.publish_view(self.room, self.player, wrong)
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.rooms.publish_view(self.room, self.player, dict(current, source_id=str(uuid4())))
        self.assertIsNone(self.rooms.get_view(self.room, self.player))
        self.rooms.publish_view(self.room, self.player, current)
