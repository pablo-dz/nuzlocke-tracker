"""Validation for the latest player view stored alongside durable room facts."""

import json

from .sync import cursor


REVIEW_GROUPS = {"permadeath", "capture_gaps", "capture_decisions", "level_caps"}


class ViewConflict(ValueError):
    pass


def _fields(value, expected):
    if not isinstance(value, dict) or value.keys() != expected:
        raise ValueError("Invalid room view fields")


def _text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.isprintable():
        raise ValueError("Invalid room view text")


def _bounded_int(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Invalid room view number")


def _observation(data):
    _text(data["session_id"])
    _text(data["observed_at"])
    return cursor(data["sequence"])


def _inventory(data):
    _fields(data, {"session_id", "sequence", "observed_at", "box_observed", "items", "unknown_count"})
    sequence = _observation(data)
    cursor(data["unknown_count"])
    if type(data["box_observed"]) is not bool or not isinstance(data["items"], list) or len(data["items"]) > 426:
        raise ValueError("Invalid room inventory")
    occupied, known = set(), set()
    for item in data["items"]:
        _fields(item, {"pokemon_id", "species", "location", "box", "slot", "level", "is_egg"})
        _text(item["pokemon_id"])
        _bounded_int(item["species"], 1, 65535)
        if item["location"] == "party" and item["box"] is None:
            _bounded_int(item["slot"], 1, 6)
        elif item["location"] == "box" and data["box_observed"]:
            _bounded_int(item["box"], 1, 14)
            _bounded_int(item["slot"], 1, 30)
        else:
            raise ValueError("Invalid room inventory location")
        if item["level"] is not None:
            _bounded_int(item["level"], 1, 100)
        slot = (item["location"], item["box"], item["slot"])
        if type(item["is_egg"]) is not bool or slot in occupied or item["pokemon_id"] in known:
            raise ValueError("Invalid or repeated room inventory item")
        occupied.add(slot)
        known.add(item["pokemon_id"])
    return sequence


def view_record(view):
    _fields(view, {"version", "source_id", "position", "inventory", "progress", "review"})
    _bounded_int(view["version"], 1, 1)
    position = cursor(view["position"])
    sequence = _inventory(view["inventory"]) if view["inventory"] is not None else 0
    progress = view["progress"]
    if progress is not None:
        _fields(progress, {"session_id", "sequence", "observed_at", "badge_mask", "league_cleared"})
        _observation(progress)
        _bounded_int(progress["badge_mask"], 0, 255)
        if type(progress["league_cleared"]) is not bool:
            raise ValueError("Invalid room progress")
    _fields(view["review"], REVIEW_GROUPS)
    for name, group in view["review"].items():
        _fields(group, {"items", "has_more"})
        if type(group["has_more"]) is not bool or not isinstance(group["items"], list) or len(group["items"]) > 16:
            raise ValueError("Invalid room review group")
        for item in group["items"]:
            if not isinstance(item, dict):
                raise ValueError("Invalid room decision")
            _text(item.get("session_id"))
            cursor(item.get("progress_sequence" if name == "level_caps" else "sequence"))
            if name == "level_caps":
                cursor(item.get("inventory_sequence"))
    body = json.dumps({key: view[key] for key in ("version", "position", "inventory", "progress", "review")},
                      sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(body) > 256 * 1024:
        raise ValueError("Room view exceeds the size limit")
    return position, sequence, body


def merge_box_levels(previous_body, incoming_body):
    """Allow only missing PC levels to be filled at an existing observation revision."""
    previous, incoming = json.loads(previous_body), json.loads(incoming_body)
    before = (previous["inventory"] or {}).get("items", ())
    after = (incoming["inventory"] or {}).get("items", ())
    if len(before) != len(after):
        raise ViewConflict("View does not advance the observation revision")
    for old, new in zip(before, after):
        if old["location"] == new["location"] == "box" and not old["is_egg"] and not new["is_egg"]:
            known, proposed = old["level"], new["level"]
            if known is None:
                old["level"] = proposed
            elif proposed is None:
                new["level"] = known
    if previous != incoming:
        raise ViewConflict("View does not advance the observation revision")
    return json.dumps(incoming, sort_keys=True, separators=(",", ":"), allow_nan=False)
