import io
import json
import socket
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

from apps.tracker.main import (
    MAX_INVENTORY_MESSAGE_SIZE, handle_inventory_connection, read_messages,
    process_message, main,
)
from apps.tracker.events import PartyEventDetector


def snapshot(sequence, party=(), storage=()):
    return {"schema_version": 2, "type": "inventory_snapshot", "game_code": "BPEE",
            "sequence": sequence, "party": list(party), "storage": list(storage)}


def wire(message):
    return (json.dumps(message) + "\n").encode()


class InventoryReceiverTests(unittest.TestCase):
    def run_receiver(self, payload):
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()) as output:
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver)
            return output.getvalue()

    def test_tcp_diagnostic_and_reconnect(self):
        p = {"pid": 1, "ot_id": 100, "species": 280, "box": 1,
             "slot": 1, "moves": [10, 45, 116, 0]}
        payload = b"".join(wire(m) for m in (snapshot(1, storage=[p]),
            snapshot(2), snapshot(3, storage=[dict(p, box=3)]), snapshot(3)))
        output = self.run_receiver(payload)
        self.assertIn("INVENTORY_INITIALIZED", output)
        self.assertIn("POKEMON_NO_LONGER_OBSERVED", output)
        self.assertIn("POKEMON_LOCATION_CHANGED", output)
        self.assertIn("Duplicate or outdated snapshot", output)
        self.assertIn("Accepted: 3", output)
        self.assertIn("INVENTORY_INITIALIZED", self.run_receiver(wire(snapshot(1))))

    def test_invalid_json_and_message_recovery(self):
        output = self.run_receiver(b"not json\n[]\n" + wire(dict(snapshot(1), storage={}))
                                   + wire(snapshot(1)))
        self.assertIn("Invalid message", output)
        self.assertIn("Invalid inventory", output)
        self.assertIn("Accepted: 1", output)

    def test_incomplete_message(self):
        output = self.run_receiver(b'{"sequence":1}')
        self.assertIn("Incomplete message", output)
        self.assertIn("Accepted: 0", output)

    def test_bounded_message_reader(self):
        # Use an in-memory stream to avoid blocking on socket buffer capacity.
        connection = Mock()
        connection.makefile.return_value = io.BytesIO(b"x" * (MAX_INVENTORY_MESSAGE_SIZE + 1))
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(list(read_messages(connection, MAX_INVENTORY_MESSAGE_SIZE)), [])
        self.assertIn("Message too large", output.getvalue())

    def test_full_inventory_fits_new_message_limit(self):
        p = {"pid": 0, "ot_id": 100, "species": 280, "box": 1,
             "slot": 1, "moves": [10, 45, 116, 0], "pp": [35, 40, 30, 0],
             "ivs": dict.fromkeys(("hp", "attack", "defense", "speed", "sp_attack", "sp_defense"), 31),
             "evs": dict.fromkeys(("hp", "attack", "defense", "speed", "sp_attack", "sp_defense"), 0),
             "nature": "Gentle", "experience": 345, "friendship": 90,
             "held_item": 0, "met_location": 16, "met_level": 5,
             "is_egg": False, "ability_slot": 1}
        records = [dict(p, pid=b*30+s, box=b+1, slot=s+1)
                   for b in range(14) for s in range(30)]
        payload = wire(snapshot(1, storage=records))
        self.assertGreater(len(payload), 65536)
        self.assertLess(len(payload), MAX_INVENTORY_MESSAGE_SIZE)
        connection = Mock()
        connection.makefile.return_value = io.BytesIO(payload)
        with redirect_stdout(io.StringIO()) as output:
            handle_inventory_connection(connection)
        self.assertIn("PC: 420", output.getvalue())
        self.assertIn("Accepted: 1", output.getvalue())

    def test_inventory_mode_never_opens_database(self):
        with patch("sys.argv", ["main.py", "--mode", "inventory"]), \
             patch("apps.tracker.main.serve") as serve, \
             patch("apps.tracker.main.TrackerStorage") as storage, \
             redirect_stdout(io.StringIO()):
            main()
        storage.assert_not_called()
        serve.assert_called_once_with(8766, handle_inventory_connection)

    def test_v1_detector_commit_only_after_storage_success(self):
        detector = PartyEventDetector()
        storage = Mock(game_code="BPEE")
        message = {"schema_version": 1, "type": "party_snapshot", "game_code": "BPEE",
                   "sequence": 1, "party": []}
        storage.record.side_effect = ValueError("write failed")
        with self.assertRaises(ValueError):
            process_message(message, detector, storage, "session")
        self.assertIsNone(detector.last_sequence)
        storage.record.side_effect = None
        storage.record.return_value = 1
        with patch("apps.tracker.main.process_snapshot"), redirect_stdout(io.StringIO()):
            process_message(message, detector, storage, "session")
        self.assertEqual(detector.last_sequence, 1)


if __name__ == "__main__":
    unittest.main()
