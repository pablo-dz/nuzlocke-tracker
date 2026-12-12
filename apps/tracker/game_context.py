"""Validate and project the sparse Emerald context protocol."""

if __package__:
    from .events import pokemon_id
    from .inventory_events import _integer
else:
    from events import pokemon_id
    from inventory_events import _integer


UINT32 = 0xFFFFFFFF
FRAME = 0x7FFFFFFFFFFFFFFF
STATUS = ("pending", "observed", "invalid_opponents", "unsupported")
OUTCOME_STATUS = ("observed", "initialization_unobserved", "changed_at_exit",
                  "cleared_before_exit", "not_observed")


def record(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a context object")
    return value


def choice(value, options):
    if value not in options:
        raise ValueError("Unrecognized context value")
    return value


def boolean(value):
    if type(value) is not bool:
        raise ValueError("Expected a context boolean")
    return value


def reason(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 80:
        raise ValueError("Invalid context reason")
    return value


def evidence(data, start, end):
    data = record(data)
    status = choice(data.get("status"), STATUS)
    result = {"status": status}
    if "flags" in data:
        result["flags"] = _integer(data, "flags", 0, UINT32)
    if status != "observed":
        return result

    battle_type = choice(data.get("battle_type"), ("wild", "trainer"))
    if result.get("flags") != (4 if battle_type == "wild" else 12):
        raise ValueError("Unexpected encounter flags")
    opponents = data.get("opponents")
    if not isinstance(opponents, list) or not 1 <= len(opponents) <= (1 if battle_type == "wild" else 6):
        raise ValueError("Invalid opponents")
    lineup = []
    last_slot = 0
    for opponent in opponents:
        p = record(opponent)
        slot = _integer(p, "slot", last_slot + 1, 1 if battle_type == "wild" else 6)
        last_slot = slot
        lineup.append({"slot": slot, "pid": _integer(p, "pid", 0, UINT32),
                       "ot_id": _integer(p, "ot_id", 0, UINT32),
                       "species": _integer(p, "species", 1, 411),
                       "level": _integer(p, "level", 1, 100)})

    opponents_frame = _integer(data, "opponents_frame", start, end)
    result.update(battle_type=battle_type, opponents=lineup, opponents_frame=opponents_frame)
    if "map_id" in data or "map_frame" in data:
        map_id = _integer(data, "map_id", 0, 0xFEFE)
        if map_id & 0xFF == 0xFF:
            raise ValueError("Undefined encounter map")
        result.update(map_id=map_id, map_frame=_integer(data, "map_frame", opponents_frame, end))
    return result


def battle_exit(data):
    data = record(data)
    choice(data.get("kind"), ("battle_exited",))
    frame = _integer(data, "frame", 1, FRAME)
    start = _integer(data, "first_frame", 0, frame - 1)
    status = choice(data.get("outcome_status"), OUTCOME_STATUS)
    battle = {"frame": frame, "first_frame": start, "partial": boolean(data.get("partial")),
              "flags": _integer(data, "flags", 0, UINT32), "outcome_status": status,
              "raw_outcome": _integer(data, "raw_outcome", 0, 255),
              "last_active_outcome": _integer(data, "last_active_outcome", 0, 255),
              "encounter": evidence(data.get("encounter"), start, frame - 1)}
    if "candidate_frame" in data or "candidate_outcome" in data:
        battle.update(candidate_frame=_integer(data, "candidate_frame", start, frame - 1),
                      candidate_outcome=_integer(data, "candidate_outcome", 1, 255))
    if status == "observed":
        outcome = _integer(data, "outcome", 1, 255)
        if any(battle.get(key) != outcome for key in ("candidate_outcome", "raw_outcome", "last_active_outcome")):
            raise ValueError("Inconsistent battle outcome")
        battle["outcome"] = outcome
    return battle


def capture_result(data, inventory):
    choice(data.get("kind"), ("encounter_result",))
    status = choice(data.get("capture_status"), ("confirmed", "unresolved", "not_capture"))
    battle = battle_exit(data.get("battle"))
    outcome = battle.get("outcome")
    result = {"capture_status": status, "battle": battle}
    if status == "unresolved":
        result["reason"] = reason(data.get("reason"))
        return result, None
    if status == "not_capture":
        if outcome not in (1, 2, 3, 4, 5, 6, 8, 9, 10, 0x81, 0x82, 0x83):
            raise ValueError("Invalid non-capture result")
        return result, None

    encounter = battle["encounter"]
    if outcome != 7 or encounter.get("battle_type") != "wild":
        raise ValueError("Expected a wild capture result")
    p = record(data.get("pokemon"))
    identity = pokemon_id({"pid": _integer(p, "pid", 0, UINT32), "ot_id": _integer(p, "ot_id", 0, UINT32)})
    rival = encounter["opponents"][0]
    species = _integer(p, "species", 1, 411)
    if p["pid"] != rival["pid"] or species != rival["species"]:
        raise ValueError("Capture does not match the encounter")
    current = (inventory or {}).get(identity)
    if current is None or current["pokemon"]["species"] != species:
        raise ValueError("Capture absent from validated inventory")
    container = choice(p.get("container"), ("party", "storage"))
    location = {"type": "party" if container == "party" else "box",
                "slot": _integer(p, "slot", 1, 6 if container == "party" else 30)}
    if container == "storage":
        location["box"] = _integer(p, "box", 1, 14)
    result.update(inventory_frame=_integer(data, "inventory_frame",
                  max(encounter["opponents_frame"], battle["candidate_frame"] - 120), battle["frame"] + 120),
                  location=location)
    return result, identity


def progress_event(previous, sample, frame):
    """Project a changed field observation without inferring how a badge was earned."""
    if sample is False:
        if previous is not None:
            return "progress_unavailable", {"frame": frame}
        return None
    if sample == previous:
        return None
    if previous is None:
        transition = "baseline"
    elif (previous["badge_mask"] & ~sample["badge_mask"]
          or previous["league_cleared"] and not sample["league_cleared"]):
        transition = "regressed"
    else:
        transition = "changed"
    return "progress_observed", dict(sample, frame=frame, transition=transition)


def release_evidence(data):
    frame = _integer(data, "frame", 1, FRAME)
    source = record(data.get("source"))
    kind = choice(source.get("type"), ("box", "cursor", "party"))
    location = {"type": kind}
    if kind != "cursor":
        location["slot"] = _integer(source, "slot", 1, 6 if kind == "party" else 30)
    if kind == "box":
        location["box"] = _integer(source, "box", 1, 14)
    if source != location:
        raise ValueError("Invalid release source fields")

    result = {
        "pid": _integer(data, "pid", 0, UINT32),
        "ot_id": _integer(data, "ot_id", 0, UINT32),
        "species": _integer(data, "species", 1, 411),
        "source": location,
        "prompt_frame": _integer(data, "prompt_frame", 0, frame - 1),
        "frame": frame,
    }
    return result, pokemon_id(result)


def validate_context(message, inventory):
    """Return the sequence, kind, compact data and optional Pokémon identity."""
    if (type(message.get("schema_version")) is not int or message["schema_version"] != 3
            or message.get("type") != "game_context" or message.get("game_code") != "BPEE"):
        raise ValueError("Unsupported context protocol")
    sequence = _integer(message, "sequence", 1, FRAME - 1)
    kind = choice(message.get("kind"),
                  ("context_state", "inventory_invalid", "observation_interrupted", "encounter_result",
                   "pokemon_released"))
    data = record(message.get("data"))
    identity = None
    if kind == "context_state":
        frame = _integer(data, "frame", 0, FRAME)
        active = boolean(data.get("active"))
        result = {"frame": frame, "active": active}
        if "progress" in data:
            if active:
                raise ValueError("Progress observations require a field sample")
            progress = data["progress"]
            if progress is False:
                result["progress"] = False
            else:
                progress = record(progress)
                result["progress"] = {
                    "badge_mask": _integer(progress, "badge_mask", 0, 255),
                    "league_cleared": boolean(progress.get("league_cleared")),
                }
        if active:
            start = _integer(data, "first_frame", 0, frame)
            result.update(first_frame=start, partial=boolean(data.get("partial")),
                          encounter=evidence(data.get("encounter"), start, frame))
    elif kind == "inventory_invalid":
        result = {"frame": _integer(data, "frame", 0, FRAME)}
        if "reason" in data:
            result["reason"] = reason(data["reason"])
    elif kind == "observation_interrupted":
        result = {"reason": reason(data.get("reason"))}
        for key in ("frame", "last_frame", "first_frame", "candidate_frame"):
            if key in data:
                result[key] = _integer(data, key, 0, FRAME)
        if "partial" in data:
            result["partial"] = boolean(data["partial"])
        if "candidate_outcome" in data:
            result["candidate_outcome"] = _integer(data, "candidate_outcome", 1, 255)
        if "encounter" in data:
            result["encounter"] = evidence(data["encounter"], result["first_frame"], result["last_frame"])
    elif kind == "encounter_result":
        result, identity = capture_result(data, inventory)
    else:
        result, identity = release_evidence(data)
    return sequence, kind, result, identity
