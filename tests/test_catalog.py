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

    def test_unsupported_game(self):

        with self.assertRaises(ValueError):

            GameCatalog("XXXX")


if __name__ == "__main__":
    unittest.main()