"""Test the persistent room and participant contract with temporary databases."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from uuid import uuid4

from apps.rooms.storage import RoomStore
from apps.tracker.storage import TrackerStorage


class RoomStoreTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "rooms.sqlite3"
        self.room_id, self.owner_id, self.guest_id = (str(uuid4()) for _ in range(3))

    def test_room_and_members_survive_reopen_and_retries(self):
        with closing(RoomStore(self.path)) as store:
            room = store.create_room(self.room_id, "Route 101", self.owner_id, "May")
            guest = store.join_room(self.room_id, self.guest_id, "Brendan")
        with closing(RoomStore(self.path)) as store:
            self.assertEqual(store.get_room(self.room_id), room)
            self.assertEqual(store.create_room(self.room_id, room.name, self.owner_id, "May"), room)
            self.assertEqual(store.join_room(self.room_id, self.guest_id.upper(), " Brendan "), guest)
            members = {member.player_id: member for member in store.list_members(self.room_id)}
            self.assertEqual(set(members), {self.owner_id, self.guest_id})
            self.assertEqual(members[room.owner_id].joined_at, room.created_at)

    def test_one_slot_per_player_in_each_room_even_with_shared_names(self):
        other_room = str(uuid4())
        with closing(RoomStore(self.path)) as store:
            store.create_room(self.room_id, "Oldale", self.owner_id, "May")
            store.create_room(other_room, "Oldale", self.owner_id, "May")
            first = store.join_room(self.room_id, self.guest_id, "May")
            second = store.join_room(other_room, self.guest_id, "Brendan")
            self.assertIn(first, store.list_members(self.room_id))
            self.assertNotIn(second, store.list_members(self.room_id))
            self.assertIn(second, store.list_members(other_room))
            with self.assertRaisesRegex(ValueError, "different display name"):
                store.join_room(self.room_id, self.guest_id, "Brendan")
            self.assertEqual(store.join_room(self.room_id, self.guest_id, "May"), first)

    def test_invalid_or_conflicting_requests_leave_rooms_unchanged(self):
        with closing(RoomStore(self.path)) as store:
            self.assertIsNone(store.get_room(self.room_id))
            with self.assertRaisesRegex(ValueError, "Room does not exist"):
                store.join_room(self.room_id, self.guest_id, "Brendan")
            with self.assertRaisesRegex(ValueError, "printable"):
                store.create_room(self.room_id, "Oldale", self.owner_id, "May\nOak")
            with self.assertRaisesRegex(ValueError, "UUID"):
                store.create_room("Route 101", "Oldale", self.owner_id, "May")
            self.assertIsNone(store.get_room(self.room_id))
            room = store.create_room(self.room_id, "Oldale", self.owner_id, "May")
            with self.assertRaisesRegex(ValueError, "already in use"):
                store.create_room(self.room_id, "Oldale", self.guest_id, "Brendan")
            self.assertEqual(store.get_room(self.room_id), room)
            self.assertEqual([member.player_id for member in store.list_members(self.room_id)], [self.owner_id])

    def test_failed_owner_insert_rolls_back_room(self):
        with closing(RoomStore(self.path)) as store:
            with store.db:
                store.db.execute("""CREATE TRIGGER reject_member BEFORE INSERT ON room_members
                                    BEGIN SELECT RAISE(ABORT, 'fixture rejected owner'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                store.create_room(self.room_id, "Oldale", self.owner_id, "May")
            self.assertIsNone(store.get_room(self.room_id))

    def test_parallel_retries_create_one_room_and_one_slot_per_player(self):
        start = Barrier(4, timeout=5)

        def retry():
            start.wait()
            with closing(RoomStore(self.path)) as store:
                room = store.create_room(self.room_id, "Oldale", self.owner_id, "May")
                guest = store.join_room(self.room_id, self.guest_id, "Brendan")
                return room, guest

        with ThreadPoolExecutor(max_workers=4) as executor:
            outcomes = list(executor.map(lambda _: retry(), range(4)))
        self.assertEqual(outcomes, [outcomes[0]] * 4)
        with closing(RoomStore(self.path)) as store:
            self.assertEqual(len(store.list_members(self.room_id)), 2)

    def test_room_store_rejects_tracker_database_without_changes(self):
        with closing(TrackerStorage(self.path, "playthrough", "BPEE")):
            pass
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "separate room database"):
            RoomStore(self.path)
        self.assertEqual(self.path.read_bytes(), before)
