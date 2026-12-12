"""Game-specific data catalog."""

from bisect import bisect_right
from functools import lru_cache
import json
from pathlib import Path


DATA_ROOT = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "games"
)

SUPPORTED_GAMES = {
    "BPEE": "emerald"
}


class GameCatalog:

    def __init__(self, game_code):

        if game_code not in SUPPORTED_GAMES:

            raise ValueError(
                f"Unsupported game: {game_code}"
            )

        game = SUPPORTED_GAMES[game_code]

        path = DATA_ROOT / game / "catalog.json"

        with path.open(encoding="utf-8") as file:
            self.data = json.load(file)

        self.metadata = self.data["metadata"]

        if self.metadata["game_code"] != game_code:
            raise ValueError("Catalog game mismatch")

        if self.metadata["schema_version"] != 1:
            raise ValueError("Unsupported catalog version")

    def lookup(self, category, identifier):

        return self.data[category].get(
            str(identifier),
            f"Unknown ({identifier})"
        )

    def species_name(self, identifier):

        return self.lookup("species", identifier)

    def move_name(self, identifier):

        return self.lookup("moves", identifier)

    def item_name(self, identifier):

        return self.lookup("items", identifier)

    def location_name(self, identifier):

        return self.lookup("locations", identifier)

    def ability_name(self, identifier):

        return self.lookup("abilities", identifier)

    def boxed_level(self, species, experience):
        """Derive the level of a known species from its stored experience."""
        if type(experience) is not int or not 1 <= experience <= 0xFFFFFFFF:
            return None
        curve = self.data["species_growth_rates"].get(str(species))
        if curve is None:
            return None
        return bisect_right(self.data["experience_thresholds"][curve], experience)

    def pokemon_ability(self, species, slot):

        abilities = self.data["species_abilities"].get(
            str(species)
        )

        if not abilities or slot not in (1, 2):
            return "Unknown"

        identifier = abilities[slot - 1]

        return self.ability_name(identifier)


@lru_cache(maxsize=None)
def get_catalog(game_code):
    """Load and cache a game-specific catalog."""
    return GameCatalog(game_code)
