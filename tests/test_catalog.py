import unittest

from apps.tracker.catalog import GameCatalog


class CatalogTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.catalog = GameCatalog("BPEE")

    def test_metadata(self):

        self.assertEqual(
            self.catalog.metadata["generation"],
            3
        )

    def test_species(self):

        self.assertEqual(
            self.catalog.species_name(280),
            "Torchic"
        )

        self.assertEqual(
            self.catalog.species_name(286),
            "Poochyena"
        )

        self.assertEqual(
            self.catalog.species_name(290),
            "Wurmple"
        )

    def test_internal_species_ids(self):

        self.assertEqual(
            self.catalog.species_name(392),
            "Ralts"
        )

    def test_moves(self):

        self.assertEqual(
            self.catalog.move_name(10),
            "Scratch"
        )

        self.assertEqual(
            self.catalog.move_name(116),
            "Focus Energy"
        )

    def test_abilities(self):

        self.assertEqual(
            self.catalog.pokemon_ability(280, 1),
            "Blaze"
        )

        self.assertEqual(
            self.catalog.pokemon_ability(290, 1),
            "Shield Dust"
        )

        self.assertEqual(
            self.catalog.pokemon_ability(286, 1),
            "Run Away"
        )

    def test_items(self):

        self.assertEqual(
            self.catalog.item_name(13),
            "Potion"
        )

    def test_locations(self):

        self.assertEqual(
            self.catalog.location_name(16),
            "Route 101"
        )

    def test_unknown_identifier(self):

        self.assertEqual(
            self.catalog.species_name(99999),
            "Unknown (99999)"
        )

    def test_boxed_levels_match_emerald_growth_thresholds(self):
        # Include the formula changes in the erratic and fluctuating curves.
        thresholds = (
            (10, 16, 4096), (1, 16, 2535), (35, 16, 3276), (58, 16, 5120),
            (301, 50, 125000), (301, 51, 131324), (301, 68, 257834),
            (301, 69, 267406), (301, 98, 583539), (301, 99, 591882),
            (306, 15, 1957), (306, 16, 2457), (306, 36, 46656), (306, 37, 50653),
        )
        for species, level, experience in thresholds:
            with self.subTest(species=species, level=level):
                self.assertEqual(self.catalog.boxed_level(species, experience - 1), level - 1)
                self.assertEqual(self.catalog.boxed_level(species, experience), level)
        for species, maximum in ((10, 1000000), (1, 1059860), (35, 800000),
                                 (58, 1250000), (301, 600000), (306, 1640000)):
            with self.subTest(species=species, level=100):
                self.assertEqual(self.catalog.boxed_level(species, 1), 1)
                self.assertEqual(self.catalog.boxed_level(species, maximum - 1), 99)
                self.assertEqual(self.catalog.boxed_level(species, maximum), 100)
                self.assertEqual(self.catalog.boxed_level(species, maximum + 1), 100)

    def test_boxed_levels_require_a_known_species_and_valid_experience(self):
        self.assertIsNone(self.catalog.boxed_level(412, 345))
        self.assertIsNone(self.catalog.boxed_level(999, 345))
        for experience in (None, True, "345", 0, -1, 0x1_0000_0000):
            self.assertIsNone(self.catalog.boxed_level(280, experience))

    def test_unsupported_game(self):

        with self.assertRaises(ValueError):

            GameCatalog("XXXX")


if __name__ == "__main__":
    unittest.main()
