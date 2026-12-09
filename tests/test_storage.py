import json
import tempfile
import unittest

from pathlib import Path

from apps.tracker.storage import TrackerStorage


def pokemon(hp=25, level=7):

    return {
        "pid": 1,
        "ot_id": 100,
        "species": 280,
        "slot": 1,
        "level": level,
        "hp": hp,
        "max_hp": 25,
        "moves": [10, 45, 116, 0]
    }


def snapshot(sequence, party):

    return {
        "schema_version": 1,
        "type": "party_snapshot",
        "game_code": "BPEE",
        "sequence": sequence,
        "party": party
    }


def event(kind, sequence):

    return {
        "type": kind,
        "sequence": sequence,
        "pokemon_id": "00000064:00000001",
        "data": {}
    }


class StorageTests(unittest.TestCase):

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.path = (
            Path(self.tmp.name) / "tracker.sqlite3"
        )

        self.storage = TrackerStorage(
            self.path,
            "test-run",
            "BPEE"
        )

        self.addCleanup(self.storage.close)

        self.session = self.storage.start_session()

    def count(self, table):

        return self.storage.db.execute(
            f"SELECT COUNT(*) FROM {table}"
        ).fetchone()[0]

    def test_latest_state_only(self):

        for sequence in range(1, 101):

            self.storage.record(
                self.session,
                snapshot(
                    sequence,
                    [pokemon(hp=sequence % 25 + 1)]
                ),
                []
            )

        self.assertEqual(self.count("pokemon"), 1)
        self.assertEqual(self.count("checkpoints"), 1)
        self.assertEqual(self.count("events"), 0)

        checkpoint = self.storage.get_checkpoint()

        self.assertEqual(checkpoint["sequence"], 100)

        self.assertEqual(
            checkpoint["party"][0]["hp"],
            1
        )

    def test_event_filtering(self):

        self.storage.record(
            self.session,
            snapshot(1, [pokemon(hp=0)]),
            [
                event("POKEMON_HP_CHANGED", 1),
                event("POKEMON_FAINTED", 1),
                event("PARTY_REORDERED", 1)
            ]
        )

        rows = self.storage.db.execute(
            "SELECT type FROM events"
        ).fetchall()

        self.assertEqual(
            rows,
            [("POKEMON_FAINTED",)]
        )

    def test_leave_and_return(self):

        self.storage.record(
            self.session,
            snapshot(1, [pokemon()]),
            []
        )

        self.storage.record(
            self.session,
            snapshot(2, []),
            [event("POKEMON_LEFT_PARTY", 2)]
        )

        self.assertEqual(self.count("pokemon"), 1)

        in_party = self.storage.db.execute(
            "SELECT in_party FROM pokemon"
        ).fetchone()[0]

        self.assertEqual(in_party, 0)

        self.storage.record(
            self.session,
            snapshot(3, [pokemon()]),
            [event("POKEMON_JOINED_PARTY", 3)]
        )

        self.assertEqual(self.count("pokemon"), 1)

        in_party = self.storage.db.execute(
            "SELECT in_party FROM pokemon"
        ).fetchone()[0]

        self.assertEqual(in_party, 1)

    def test_reconnect(self):

        self.storage.record(
            self.session,
            snapshot(1, [pokemon()]),
            [event("PARTY_INITIALIZED", 1)]
        )

        self.storage.end_session(self.session)

        other = TrackerStorage(
            self.path,
            "test-run",
            "BPEE"
        )

        try:

            self.assertEqual(
                other.get_checkpoint()["sequence"],
                1
            )

            new_session = other.start_session()

            other.record(
                new_session,
                snapshot(1, [pokemon(hp=10)]),
                [event("PARTY_INITIALIZED", 1)]
            )

            self.assertEqual(self.count("runs"), 1)
            self.assertEqual(self.count("sessions"), 2)
            self.assertEqual(self.count("checkpoints"), 1)
            self.assertEqual(self.count("pokemon"), 1)
            self.assertEqual(self.count("events"), 2)

        finally:

            other.close()

    def test_atomic_rollback(self):

        self.storage.record(
            self.session,
            snapshot(1, [pokemon()]),
            []
        )

        with self.assertRaises(ValueError):

            self.storage.record(
                self.session,
                snapshot(2, [pokemon(hp=0)]),
                [
                    event("POKEMON_FAINTED", 2),
                    event("POKEMON_REVIVED", 3)
                ]
            )

        self.assertEqual(self.count("events"), 0)

        checkpoint = self.storage.get_checkpoint()

        self.assertEqual(checkpoint["sequence"], 1)

        data = self.storage.db.execute(
            "SELECT current_data FROM pokemon"
        ).fetchone()[0]

        self.assertEqual(json.loads(data)["hp"], 25)

    def test_duplicate_snapshot(self):

        message = snapshot(1, [pokemon()])

        self.storage.record(
            self.session,
            message,
            []
        )

        with self.assertRaises(ValueError):

            self.storage.record(
                self.session,
                message,
                []
            )

        self.assertEqual(self.count("checkpoints"), 1)


if __name__ == "__main__":
    unittest.main()