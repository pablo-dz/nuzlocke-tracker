"""Validate configured map groups and classify the supported encounter evidence."""

import json
import re
from functools import lru_cache
from pathlib import Path

if __package__:
    from .catalog import GameCatalog
    from .map_catalog import MapCatalog
else:
    from catalog import GameCatalog
    from map_catalog import MapCatalog


def load_capture_zones(path, game_code):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return (parse_capture_zones(data, game_code), data.get("shiny_bonus", False),
            data.get("dupes_clause", False))


def parse_capture_zones(data, game_code):
    """Return one validated zone identifier per explicitly assigned map."""
    required = {"schema_version", "game_code", "zones"}
    options = {"shiny_bonus", "dupes_clause"}
    if (not isinstance(data, dict) or not required <= data.keys() <= required | options
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["game_code"] != game_code or any(type(data.get(key, False)) is not bool for key in options)
            or not isinstance(data["zones"], list)
            or not data["zones"]):
        raise ValueError("Expected a version 1 capture zone configuration for this game")

    catalog = MapCatalog(game_code)
    zones = set()
    assignments = {}
    for zone in data["zones"]:
        if not isinstance(zone, dict) or set(zone) != {"id", "maps"}:
            raise ValueError("Each capture zone must specify id and maps")
        identifier, maps = zone["id"], zone["maps"]
        if (not isinstance(identifier, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", identifier)
                or identifier in zones or not isinstance(maps, list) or not maps):
            raise ValueError("Capture zones need unique identifiers and at least one map")
        zones.add(identifier)
        for map_id in maps:
            if catalog.get_map(map_id) is None:
                raise ValueError(f"Unknown capture zone map: {map_id!r}")
            if map_id in assignments:
                raise ValueError(f"Duplicate capture zone map: {map_id:#06x}")
            assignments[map_id] = identifier
    return assignments


def capture_opportunity(kind, data):
    """Project validated context to a map and a first-opportunity status."""
    if kind == "encounter_result":
        battle = data["battle"]
        if battle["flags"] != 4:
            return None
        encounter = battle["encounter"]
    elif kind == "observation_interrupted":
        encounter = data.get("encounter", {})
    else:
        return None

    if (encounter.get("status") != "observed" or encounter.get("battle_type") != "wild"
            or "map_id" not in encounter):
        return None

    status = "indeterminate"
    if kind == "encounter_result" and battle["outcome_status"] == "observed":
        outcome = battle.get("outcome")
        if outcome == 7 and data["capture_status"] == "confirmed":
            status = "captured"
        elif outcome in (1, 2, 4) and data["capture_status"] == "not_capture":
            status = "failed"
    return encounter["map_id"], status


def opening_opponent(kind, data):
    encounter = data["battle"]["encounter"] if kind == "encounter_result" else data["encounter"]
    opponent, = encounter["opponents"]
    return opponent


@lru_cache(maxsize=1)
def species_families(game_code):
    """Load the static Gen III family index for enabled runs."""
    return GameCatalog(game_code).data["species_families"]


def is_shiny_encounter(kind, data):
    """Check the Gen III shiny threshold using the opponent's opening identity."""
    opponent = opening_opponent(kind, data)
    value = opponent["pid"] ^ opponent["ot_id"]
    return ((value ^ (value >> 16)) & 0xFFFF) < 8


def later_capture_decision(first_status, identity_reobserved, distinct_and_continuous):
    """Apply the zone limit only when a separate encounter can be established."""
    if identity_reobserved:
        return "reobserved", "same_provisional_identity"
    if first_status == "indeterminate":
        return "indeterminate", "first_opportunity_unresolved"
    if not distinct_and_continuous:
        return "indeterminate", "continuity_unverified"
    return "violation", "opportunity_spent"
