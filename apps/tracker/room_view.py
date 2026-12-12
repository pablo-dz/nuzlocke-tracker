"""Project a bounded, historical view of a synchronized tracker run."""

import json

if __package__:
    from .catalog import SUPPORTED_GAMES, get_catalog
else:
    from catalog import SUPPORTED_GAMES, get_catalog


REVIEW_LIMIT = 16


def _review(storage):
    deaths, gaps, captures, levels = storage.read_rule_review(limit=REVIEW_LIMIT + 1)
    rows = {
        "permadeath": [dict(event_id=event, session_id=session, sequence=sequence,
                            occurred_at=seen, pokemon_id=identity) for event, session, sequence, seen, identity in deaths],
        "capture_gaps": [dict(zone_id=zone, session_id=session, sequence=sequence, pokemon_id=identity,
                              kind=kind, reason=data.get("reason") or data.get("battle", {}).get("outcome_status"))
                         for zone, session, sequence, identity, kind, data in gaps],
        "capture_decisions": captures,
        "level_caps": levels,
    }
    return {name: {"items": entries[:REVIEW_LIMIT], "has_more": len(entries) > REVIEW_LIMIT}
            for name, entries in rows.items()}


def read_room_view(storage, position, last_key):
    """Read a new view only when its durable evidence has been acknowledged."""
    with storage.db:
        storage.db.execute("BEGIN")
        latest, = storage.db.execute("SELECT COALESCE(MAX(position),0) FROM run_sync_log WHERE run_id=?",
                                     (storage.run_id,)).fetchone()
        if latest != position:
            return None
        checkpoint = storage.db.execute("SELECT session_id,sequence,updated_at,payload FROM checkpoints WHERE run_id=?",
                                        (storage.run_id,)).fetchone()
        key = (position, *checkpoint[:2]) if checkpoint else (position, None, 0)
        if key == last_key:
            return None
        inventory = None
        if checkpoint:
            session, sequence, observed_at, metadata = checkpoint
            catalog = get_catalog(storage.game_code) if storage.game_code in SUPPORTED_GAMES else None
            items = []
            unknown = 0
            for identity, species, kind, box, slot, raw in storage.db.execute("""
                SELECT pokemon_id,species,location_type,box_index,slot_index,
                       CASE WHEN location_type!='unknown' THEN current_data END
                FROM pokemon WHERE run_id=? ORDER BY location_type,box_index,slot_index,pokemon_id
            """, (storage.run_id,)):
                if kind == "unknown":
                    unknown += 1
                    continue
                pokemon = json.loads(raw)
                is_egg = pokemon.get("is_egg", False)
                level = pokemon.get("level")
                if kind == "box" and catalog is not None and not is_egg:
                    level = catalog.boxed_level(species, pokemon.get("experience"))
                items.append(dict(pokemon_id=identity, species=species, location=kind, box=box, slot=slot,
                                  level=level, is_egg=is_egg))
            inventory = dict(session_id=session, sequence=sequence, observed_at=observed_at,
                             box_observed=json.loads(metadata)["schema_version"] == 2, items=items, unknown_count=unknown)
        progress = storage.get_progress()
        if progress is not None:
            progress = {field: progress[field] for field in ("badge_mask", "league_cleared", "session_id", "sequence", "observed_at")}
        return key, {"version": 1, "position": position, "inventory": inventory,
                     "progress": progress, "review": _review(storage)}
