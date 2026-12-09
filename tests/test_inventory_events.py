import unittest
from copy import deepcopy

from apps.tracker.inventory_events import InventoryEventDetector


def party_mon(pid=1, slot=1, hp=25, level=7):
    return {"pid": pid, "ot_id": 100, "slot": slot, "species": 280,
            "level": level, "hp": hp, "max_hp": 25, "moves": [10, 45, 116, 0]}


def boxed_mon(pid=1, box=1, slot=1):
    return {"pid": pid, "ot_id": 100, "box": box, "slot": slot,
            "species": 280, "moves": [10, 45, 116, 0]}


def snapshot(sequence, party=(), storage=()):
    return {"schema_version": 2, "type": "inventory_snapshot", "game_code": "BPEE",
            "sequence": sequence, "party": list(party), "storage": list(storage)}


def types(events):
    return [event["type"] for event in events]


class InventoryEventTests(unittest.TestCase):
    def setUp(self):
        self.detector = InventoryEventDetector()

    def observe(self, sequence, party=(), storage=()):
        return self.detector.observe(snapshot(sequence, party, storage))

    def test_empty_and_initialized(self):
        events = self.observe(1)
        self.assertEqual(types(events), ["INVENTORY_INITIALIZED"])
        self.assertEqual(events[0]["data"]["total"], 0)
        self.assertEqual(self.observe(2), [])

    def test_direct_deposit_and_withdrawal(self):
        self.observe(1, [party_mon(hp=0)])
        events = self.observe(2, storage=[boxed_mon(box=2, slot=4)])
        self.assertEqual(types(events), ["POKEMON_LOCATION_CHANGED"])
        self.assertEqual(events[0]["data"]["before"], {"type": "party", "slot": 1})
        self.assertEqual(events[0]["data"]["after"], {"type": "box", "box": 2, "slot": 4})
        self.assertEqual(types(self.observe(3, [party_mon()])), ["POKEMON_LOCATION_CHANGED"])
        self.assertEqual(len(self.detector.known), 1)

    def test_move_across_temporary_absence(self):
        self.observe(1, storage=[boxed_mon()])
        self.assertEqual(types(self.observe(2)), ["POKEMON_NO_LONGER_OBSERVED"])
        for sequence in range(3, 50):
            self.assertEqual(self.observe(sequence), [])
        events = self.observe(50, storage=[boxed_mon(box=3, slot=6)])
        self.assertEqual(types(events), ["POKEMON_OBSERVED_AGAIN", "POKEMON_LOCATION_CHANGED"])
        self.assertEqual(events[1]["data"]["before"], {"type": "box", "box": 1, "slot": 1})
        self.assertEqual(len(self.detector.known), 1)

    def test_return_to_same_slot(self):
        self.observe(1, storage=[boxed_mon()])
        self.observe(2)
        self.assertEqual(types(self.observe(3, storage=[boxed_mon()])), ["POKEMON_OBSERVED_AGAIN"])

    def test_first_observed_is_not_capture(self):
        self.observe(1)
        self.assertEqual(types(self.observe(2, storage=[boxed_mon()])), ["POKEMON_FIRST_OBSERVED"])

    def test_party_hp_level_faint_and_revive(self):
        self.observe(1, [party_mon()])
        self.assertEqual(types(self.observe(2, [party_mon(hp=0, level=8)])),
                         ["POKEMON_HP_CHANGED", "POKEMON_LEVEL_CHANGED", "POKEMON_FAINTED"])
        self.assertEqual(types(self.observe(3, [party_mon(level=8)])),
                         ["POKEMON_HP_CHANGED", "POKEMON_REVIVED"])

    def test_no_faint_inferred_across_absence(self):
        self.observe(1, [party_mon()])
        self.observe(2)
        self.assertEqual(types(self.observe(3, [party_mon(hp=0)])), ["POKEMON_OBSERVED_AGAIN"])

    def test_box_species_and_moves(self):
        self.observe(1, storage=[boxed_mon()])
        changed = dict(boxed_mon(), species=281, moves=[10, 45, 116, 52])
        self.assertEqual(types(self.observe(2, storage=[changed])),
                         ["POKEMON_SPECIES_CHANGED", "POKEMON_MOVES_CHANGED"])

    def test_gap_and_duplicate(self):
        self.observe(1, [party_mon()])
        self.assertEqual(self.observe(1, [party_mon(hp=0)]), [])
        self.assertEqual(types(self.observe(3, [party_mon(hp=0)])), ["SNAPSHOT_GAP"])
        self.assertEqual(self.observe(4, [party_mon(hp=0)]), [])

    def test_reject_duplicate_identity_and_position_without_mutation(self):
        self.observe(1, [party_mon()])
        before = deepcopy(vars(self.detector))
        for message in (snapshot(2, [party_mon()], [boxed_mon()]),
                        snapshot(2, storage=[boxed_mon(), boxed_mon(pid=2)])):
            with self.assertRaises(ValueError):
                self.detector.observe(message)
            self.assertEqual(vars(self.detector), before)

    def test_invalid_fields(self):
        bad = [snapshot(1, [party_mon(hp=26)]), snapshot(1, storage=[boxed_mon(box=15)]),
               snapshot(1, storage=[boxed_mon(slot=31)]), snapshot(True),
               dict(snapshot(1), storage={}), dict(snapshot(1), schema_version=1),
               snapshot(1, storage=[boxed_mon(pid=-1)])]
        for message in bad:
            with self.subTest(message=message), self.assertRaises(ValueError):
                self.detector.observe(message)
        self.assertIsNone(self.detector.last_sequence)

    def test_snapshot_and_event_data_are_independent(self):
        message = snapshot(1, storage=[boxed_mon()])
        self.detector.observe(message)
        message["storage"][0]["slot"] = 9
        events = self.observe(2, storage=[boxed_mon(slot=2)])
        self.assertEqual(events[0]["data"]["before"]["slot"], 1)
        events[0]["data"]["after"]["slot"] = 9
        self.assertEqual(self.observe(3, storage=[boxed_mon(slot=2)]), [])

    def test_full_storage(self):
        storage = [boxed_mon(pid=b*30+s, box=b+1, slot=s+1)
                   for b in range(14) for s in range(30)]
        events = self.observe(1, storage=storage)
        self.assertEqual(events[0]["data"]["total"], 420)


if __name__ == "__main__":
    unittest.main()
