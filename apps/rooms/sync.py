"""Validate the versioned batches accepted by the room persistence layer."""

import json
import re


FACT_FIELDS = {"position", "session_id", "sequence", "event_id", "event_index",
               "kind", "pokemon_id", "occurred_at", "payload"}
KEY_FIELDS = ("position", "session_id", "sequence", "event_index")


def cursor(value):
    if type(value) is not int or not 0 <= value <= 2**63 - 1:
        raise ValueError("Invalid synchronization cursor")
    return value


def _validate_release(fact, event_index):
    identity = fact["pokemon_id"]
    if (event_index != -1 or fact["sequence"] == 0 or identity is None
            or not re.fullmatch(r"[0-9A-F]{8}:[0-9A-F]{8}", identity)):
        raise ValueError("Invalid release evidence reference")
    payload = fact["payload"]
    if (payload.keys() != {"species", "source", "prompt_frame", "frame"}
            or not 1 <= cursor(payload["species"]) <= 411
            or cursor(payload["prompt_frame"]) >= cursor(payload["frame"])):
        raise ValueError("Invalid release evidence")

    source = payload["source"]
    if not isinstance(source, dict):
        raise ValueError("Invalid release source")
    kind = source.get("type")
    if kind == "cursor" and source.keys() == {"type"}:
        return
    if kind == "party" and source.keys() == {"type", "slot"} and 1 <= cursor(source["slot"]) <= 6:
        return
    if (kind == "box" and source.keys() == {"type", "slot", "box"}
            and 1 <= cursor(source["slot"]) <= 30 and 1 <= cursor(source["box"]) <= 14):
        return
    raise ValueError("Invalid release source")


def batch_records(batch):
    """Convert a bounded batch to canonical rows with independent evidence keys."""
    if (not isinstance(batch, dict) or batch.keys() != {"version", "source_id", "game_code", "after", "facts"}
            or type(batch["version"]) is not int or batch["version"] != 1 or batch["game_code"] != "BPEE"
            or not isinstance(batch["facts"], list) or len(batch["facts"]) > 64):
        raise ValueError("Invalid version 1 synchronization batch")
    previous = cursor(batch["after"])
    records = []
    for fact in batch["facts"]:
        if not isinstance(fact, dict) or fact.keys() != FACT_FIELDS:
            raise ValueError("Invalid synchronization fact")
        position = cursor(fact["position"])
        sequence = cursor(fact["sequence"])
        event_id, index = fact["event_id"], fact["event_index"]
        if event_id is None and index is None:
            index = -1  # Context has one fact per session and sequence.
        else:
            if cursor(event_id) == 0:
                raise ValueError("Invalid inventory evidence reference")
            index = cursor(index)
        if position <= previous:
            raise ValueError("Facts must be ordered after the batch cursor")
        for field in ("session_id", "kind", "occurred_at"):
            value = fact[field]
            if not isinstance(value, str) or not 1 <= len(value) <= 128 or not value.isprintable():
                raise ValueError(f"Invalid synchronization fact {field}")
        identity = fact["pokemon_id"]
        if identity is not None and (not isinstance(identity, str) or not 1 <= len(identity) <= 128):
            raise ValueError("Invalid Pokémon identity")
        if not isinstance(fact["payload"], dict):
            raise ValueError("Invalid synchronization fact payload")
        if fact["kind"] == "pokemon_released":
            _validate_release(fact, index)
        body = json.dumps({key: value for key, value in fact.items() if key not in KEY_FIELDS},
                          sort_keys=True, separators=(",", ":"), allow_nan=False)
        if len(body) > 16384:
            raise ValueError("Synchronization fact exceeds the size limit")
        records.append((position, fact["session_id"], sequence, index, body))
        previous = position
    return records


def decode_record(row):
    position, session, sequence, index, body = row
    return dict(json.loads(body), position=position, session_id=session, sequence=sequence,
                event_index=index if index >= 0 else None)
