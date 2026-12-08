import unittest

from apps.tracker.events import PartyEventDetector


def pokemon(pid=1, slot=1, hp=25, level=7):

    return {
        "pid": pid,
        "ot_id": 100,
        "slot": slot,
        "species": 280,
        "level": level,
        "hp": hp,
        "moves": [10, 45, 116, 0]
    }


class EventTests(unittest.TestCase):

    def setUp(self):
        self.detector = PartyEventDetector()

    def types(self, sequence, *party):

        events = self.detector.observe({
            "sequence": sequence,
            "party": list(party)
        })

        return [e["type"] for e in events]

    def test_initial_and_duplicate(self):

        self.assertEqual(
            self.types(1, pokemon()),
            ["PARTY_INITIALIZED"]
        )

        self.assertEqual(
            self.types(1, pokemon(hp=0)),
            []
        )

        self.assertEqual(
            self.types(2, pokemon()),
            []
        )

    def test_hp_faint_and_revive(self):

        self.types(1, pokemon())

        self.assertEqual(
            self.types(2, pokemon(hp=12)),
            ["POKEMON_HP_CHANGED"]
        )

        self.assertEqual(
            self.types(3, pokemon(hp=0)),
            ["POKEMON_HP_CHANGED", "POKEMON_FAINTED"]
        )

        self.assertEqual(
            self.types(4, pokemon(hp=0)),
            []
        )

        self.assertEqual(
            self.types(5, pokemon()),
            ["POKEMON_HP_CHANGED", "POKEMON_REVIVED"]
        )

    def test_join_leave_and_reorder(self):

        self.types(1, pokemon())

        self.assertEqual(
            self.types(2, pokemon(), pokemon(2, 2)),
            ["POKEMON_JOINED_PARTY"]
        )

        self.assertEqual(
            self.types(3, pokemon(2, 1), pokemon(1, 2)),
            ["PARTY_REORDERED"]
        )

        self.assertEqual(
            self.types(4, pokemon()),
            ["POKEMON_LEFT_PARTY"]
        )

    def test_level_species_and_moves(self):

        self.types(1, pokemon())

        evolved = dict(
            pokemon(level=8),
            species=281,
            moves=[10, 45, 116, 52]
        )

        self.assertEqual(
            self.types(2, evolved),
            [
                "POKEMON_LEVEL_CHANGED",
                "POKEMON_SPECIES_CHANGED",
                "POKEMON_MOVES_CHANGED"
            ]
        )

    def test_gap(self):

        self.types(1, pokemon())

        self.assertEqual(
            self.types(3, pokemon(hp=0)),
            ["SNAPSHOT_GAP"]
        )

        self.assertEqual(
            self.types(4, pokemon(hp=0)),
            []
        )

    def test_new_connection(self):

        self.types(1, pokemon())

        self.detector = PartyEventDetector()

        self.assertEqual(
            self.types(1, pokemon(hp=0)),
            ["PARTY_INITIALIZED"]
        )


if __name__ == "__main__":
    unittest.main()