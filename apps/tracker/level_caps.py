"""Configurable level caps and assessments supported by current progress evidence."""

import json
from dataclasses import dataclass
from pathlib import Path


def load_level_caps(path, game_code):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_level_caps(data, game_code)


def parse_level_caps(data, game_code):
    """Return level limits keyed by an exact badge mask and Hall of Fame flag."""
    if (not isinstance(data, dict) or set(data) != {"schema_version", "game_code", "stages"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or data["game_code"] != game_code or not isinstance(data["stages"], list)
            or not data["stages"]):
        raise ValueError("Expected a version 1 level cap configuration for this game")
    stages = {}
    for stage in data["stages"]:
        if not isinstance(stage, dict) or set(stage) != {"badge_mask", "league_cleared", "cap"}:
            raise ValueError("Each level cap stage requires badge_mask, league_cleared and cap")
        mask, cleared, cap = stage["badge_mask"], stage["league_cleared"], stage["cap"]
        if (type(mask) is not int or not 0 <= mask <= 255 or type(cleared) is not bool
                or type(cap) is not int or not 1 <= cap <= 100):
            raise ValueError("Invalid badge mask, Hall of Fame flag or level cap")
        key = mask, cleared
        if key in stages:
            raise ValueError(f"Duplicate level cap stage: {key}")
        stages[key] = cap
    return stages


@dataclass(frozen=True)
class LevelCapFinding:
    status: str
    pokemon_id: str
    level: int
    cap: int
    progress_sequence: int
    inventory_sequence: int


class LevelCapObserver:
    """Tie both ends of a level increase to the same valid progress observation."""

    def __init__(self, stages):
        self.stages = stages
        self.set_progress(None, None)

    def set_progress(self, progress, sequence):
        self.cap = self.stages.get((progress["badge_mask"], progress["league_cleared"])) if progress else None
        self.progress_sequence = sequence
        self.above = set()
        self.discard_inventory()

    def discard_inventory(self):
        self.previous_inventory_stage = None

    def assess(self, inventory, sequence, events):
        if self.cap is None or inventory is None:
            return []

        if any(event["type"] == "SNAPSHOT_GAP" for event in events):
            self.discard_inventory()
        crossings = set()
        if self.previous_inventory_stage == self.progress_sequence:
            crossings = {
                event["pokemon_id"] for event in events
                if event["type"] == "POKEMON_LEVEL_CHANGED"
                and event["data"]["before"] <= self.cap < event["data"]["after"]
            }
        levels = {identity: entry["pokemon"]["level"] for identity, entry in inventory.items()
                  if entry["location"]["type"] == "party" and entry["pokemon"]["level"] > self.cap}
        findings = [
            LevelCapFinding("violation" if identity in crossings else "review", identity, level,
                            self.cap, self.progress_sequence, sequence)
            for identity, level in levels.items() if identity in crossings or identity not in self.above
        ]
        self.above = set(levels)
        self.previous_inventory_stage = self.progress_sequence
        return findings
