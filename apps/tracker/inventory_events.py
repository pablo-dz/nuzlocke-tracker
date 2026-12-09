"""Observe Emerald party and PC snapshots without inferring Nuzlocke rules."""

from copy import deepcopy

if __package__:
    from .events import pokemon_id
else:
    from events import pokemon_id


def _integer(record, field, minimum, maximum):
    value = record.get(field)
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Invalid {field}: {value!r}")
    return value


def _index_inventory(message):
    """Validate the fields used by the detector before changing its state."""
    if not isinstance(message, dict):
        raise ValueError("Invalid message")
    if type(message.get("schema_version")) is not int or message["schema_version"] != 2:
        raise ValueError("Unsupported schema version")
    if message.get("type") != "inventory_snapshot":
        raise ValueError("Unexpected message type")
    if message.get("game_code") != "BPEE":
        raise ValueError("Unexpected game code")

    sequence = message.get("sequence")
    if type(sequence) is not int or sequence < 1:
        raise ValueError("Invalid sequence")

    current = {}
    occupied = set()
    for field, capacity in (("party", 6), ("storage", 420)):
        container = message.get(field)
        if not isinstance(container, list) or len(container) > capacity:
            raise ValueError(f"Invalid {field}")
        for p in container:
            if not isinstance(p, dict):
                raise ValueError("Invalid Pokemon record")
            _integer(p, "pid", 0, 0xFFFFFFFF)
            _integer(p, "ot_id", 0, 0xFFFFFFFF)
            _integer(p, "species", 1, 0xFFFF)
            moves = p.get("moves")
            if (not isinstance(moves, list) or len(moves) != 4
                    or any(type(m) is not int or not 0 <= m <= 0xFFFF for m in moves)):
                raise ValueError("Invalid moves")

            if field == "party":
                slot = _integer(p, "slot", 1, 6)
                _integer(p, "level", 1, 100)
                max_hp = _integer(p, "max_hp", 1, 0xFFFF)
                _integer(p, "hp", 0, max_hp)
                position = ("party", slot)
                location = {"type": "party", "slot": slot}
            else:
                box = _integer(p, "box", 1, 14)
                slot = _integer(p, "slot", 1, 30)
                position = ("box", box, slot)
                location = {"type": "box", "box": box, "slot": slot}

            identity = pokemon_id(p)
            if identity in current:
                raise ValueError(f"Duplicate Pokemon identity: {identity}")
            if position in occupied:
                raise ValueError(f"Duplicate position: {position}")
            occupied.add(position)
            current[identity] = {"location": location, "pokemon": p}

    return sequence, current


class InventoryEventDetector:
    """Track observations and last-known locations for one TCP session."""

    def __init__(self, known_locations=None):
        self.previous = None
        self.known = {identity: {"location": deepcopy(loc)}
                      for identity, loc in (known_locations or {}).items()}
        self.last_sequence = None

    def observe(self, message):
        sequence, indexed = _index_inventory(message)
        # Keep only the fields compared by the detector, not full PvP data.
        current = {}
        for identity, entry in indexed.items():
            p = entry["pokemon"]
            fields = ("species", "moves", "hp", "level")
            current[identity] = {"location": entry["location"],
                                 "pokemon": {k: deepcopy(p[k]) for k in fields if k in p}}
        if self.last_sequence is not None and sequence <= self.last_sequence:
            return []

        events = []

        def emit(kind, identity=None, **data):
            event = {"type": kind, "sequence": sequence, "data": deepcopy(data)}
            if identity is not None:
                event["pokemon_id"] = identity
            events.append(event)

        previous = self.previous
        if previous is None:
            emit("INVENTORY_INITIALIZED", party=len(message["party"]),
                 storage=len(message["storage"]), total=len(current))
        elif sequence != self.last_sequence + 1:
            # Resynchronize; do not infer changes for the missing interval.
            emit("SNAPSHOT_GAP", expected=self.last_sequence + 1, received=sequence)
        else:
            for identity, entry in current.items():
                location = entry["location"]
                p = entry["pokemon"]
                last = self.known.get(identity)
                if last is None:
                    emit("POKEMON_FIRST_OBSERVED", identity, species=p["species"],
                         location=location)
                    continue

                if identity not in previous:
                    emit("POKEMON_OBSERVED_AGAIN", identity, location=location)

                if last["location"] != location:
                    emit("POKEMON_LOCATION_CHANGED", identity,
                         before=last["location"], after=location)

                # Attribute transitions require consecutive observations.
                # A return from the PC/cursor is not a combat revival.
                if identity not in previous:
                    continue
                old_entry = previous[identity]
                old = old_entry["pokemon"]
                both_party = (old_entry["location"]["type"] == "party"
                              and location["type"] == "party")
                fields = [("species", "POKEMON_SPECIES_CHANGED"),
                          ("moves", "POKEMON_MOVES_CHANGED")]
                if both_party:
                    fields = [("hp", "POKEMON_HP_CHANGED"),
                              ("level", "POKEMON_LEVEL_CHANGED")] + fields
                for field, kind in fields:
                    if old[field] != p[field]:
                        emit(kind, identity, before=old[field], after=p[field])
                if both_party:
                    if old["hp"] > 0 and p["hp"] == 0:
                        emit("POKEMON_FAINTED", identity)
                    elif old["hp"] == 0 and p["hp"] > 0:
                        emit("POKEMON_REVIVED", identity)

            for identity, entry in previous.items():
                if identity not in current:
                    emit("POKEMON_NO_LONGER_OBSERVED", identity,
                         last_location=entry["location"])

        # Never mutate maps shared by a shallow transactional candidate.
        changed = {identity: {"location": entry["location"]}
                   for identity, entry in current.items()
                   if self.known.get(identity, {}).get("location") != entry["location"]}
        if changed:
            self.known = {**self.known, **changed}
        self.previous = current
        self.last_sequence = sequence
        return events
