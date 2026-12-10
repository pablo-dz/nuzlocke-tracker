"""Selective persistent storage for the Nuzlocke Tracker."""

import json
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

if __package__:
    from .inventory_events import _index_inventory
else:
    from inventory_events import _index_inventory


# Events that deserve a permanent historical record.

PERSISTENT_EVENTS = frozenset({
    "PARTY_INITIALIZED",
    "INVENTORY_INITIALIZED",
    "POKEMON_FIRST_OBSERVED",
    "POKEMON_JOINED_PARTY",
    "POKEMON_LEFT_PARTY",
    "POKEMON_FAINTED",
    "POKEMON_REVIVED",
    "POKEMON_LEVEL_CHANGED",
    "POKEMON_SPECIES_CHANGED",
    "POKEMON_MOVES_CHANGED",
    "SNAPSHOT_GAP",
})


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    game_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id),
    started_at TEXT NOT NULL,
    ended_at TEXT
);

CREATE TABLE IF NOT EXISTS pokemon (
    run_id TEXT NOT NULL REFERENCES runs(id),
    pokemon_id TEXT NOT NULL,
    species INTEGER NOT NULL,
    in_party INTEGER NOT NULL CHECK (in_party IN (0, 1)),
    current_data TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,

    PRIMARY KEY (run_id, pokemon_id)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    sequence INTEGER NOT NULL,
    event_index INTEGER NOT NULL,
    type TEXT NOT NULL,
    pokemon_id TEXT,
    occurred_at TEXT NOT NULL,
    payload TEXT NOT NULL,

    UNIQUE (session_id, sequence, event_index)
);

CREATE TABLE IF NOT EXISTS checkpoints (
    run_id TEXT PRIMARY KEY REFERENCES runs(id),
    session_id TEXT NOT NULL REFERENCES sessions(id),
    sequence INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_session
ON events(session_id);

CREATE INDEX IF NOT EXISTS idx_events_pokemon
ON events(pokemon_id);

CREATE INDEX IF NOT EXISTS idx_sessions_run
ON sessions(run_id);
"""


def utc_now():
    return datetime.now(timezone.utc).isoformat(
        timespec="milliseconds"
    )


def encode(data):
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":")
    )


def pokemon_identity(pokemon):
    return f"{pokemon['ot_id']:08X}:{pokemon['pid']:08X}"


SCHEMA_VERSION = 3

# JSON stores only useful attributes; identity, species and location are columns.
COMMON_FIELDS = (
    "moves", "experience", "friendship", "nature", "ability_slot",
    "held_item", "ivs", "evs", "met_location", "met_level", "is_egg",
)
PARTY_FIELDS = ("level", "hp", "max_hp", "status")
STATS = ("hp", "attack", "defense", "speed", "sp_attack", "sp_defense")


def compact_data(pokemon, location_type):
    fields = COMMON_FIELDS + (PARTY_FIELDS if location_type == "party" else ())
    result = {key: pokemon[key] for key in fields if key in pokemon}
    # Reject malformed optional fields rather than storing arbitrary JSON.
    for key, maximum in (("experience", 0xFFFFFFFF), ("friendship", 255),
                         ("ability_slot", 2), ("held_item", 65535),
                         ("met_location", 255), ("met_level", 127),
                         ("status", 0xFFFFFFFF)):
        if key in result:
            value = result[key]
            if type(value) is not int or not (1 if key == "ability_slot" else 0) <= value <= maximum:
                raise ValueError(f"Invalid {key}")
    for key, maximum in (("ivs", 31), ("evs", 255)):
        if key in result:
            value = result[key]
            if (not isinstance(value, dict) or set(value) != set(STATS)
                    or any(type(v) is not int or not 0 <= v <= maximum for v in value.values())):
                raise ValueError(f"Invalid {key}")
    if "is_egg" in result and type(result["is_egg"]) is not bool:
        raise ValueError("Invalid is_egg")
    if "nature" in result and (not isinstance(result["nature"], str)
                                or not 1 <= len(result["nature"]) <= 16):
        raise ValueError("Invalid nature")
    return result


def location(kind, box, slot):
    if kind == "unknown":
        return {"type": "unknown"}
    result = {"type": kind, "slot": slot}
    if kind == "box":
        result["box"] = box
    return result


def persist_event(event):
    if event["type"] == "POKEMON_LOCATION_CHANGED":
        before = event["data"]["before"]["type"]
        after = event["data"]["after"]["type"]
        return {before, after} == {"party", "box"}
    return event["type"] in PERSISTENT_EVENTS


class TrackerStorage:
    def __init__(self, path, run_id, game_code):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self.game_code = game_code
        self.db = sqlite3.connect(str(path))
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            self.db.execute("PRAGMA journal_mode = WAL")
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone():
                raise ValueError("Legacy database detected. Migration required.")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, SCHEMA_VERSION):
                raise ValueError(f"Unsupported database version: {version}")
            self.db.executescript(SCHEMA)
            self._migrate()
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO runs VALUES (?, ?, ?)",
                                (run_id, game_code, utc_now()))
                row = self.db.execute("SELECT game_code FROM runs WHERE id=?", (run_id,)).fetchone()
                if row[0] != game_code:
                    raise ValueError("Run belongs to a different game")
        except Exception:
            self.db.close()
            raise

    def _migrate(self):
        """Upgrade old party-only rows without deleting identities or events."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == SCHEMA_VERSION:
                return
            if version in (0, 1):
                # The original schema used user_version=0.
                self.db.execute("ALTER TABLE pokemon ADD COLUMN location_type TEXT NOT NULL DEFAULT 'unknown' CHECK(location_type IN ('party','box','unknown'))")
                self.db.execute("ALTER TABLE pokemon ADD COLUMN last_known_type TEXT NOT NULL DEFAULT 'party' CHECK(last_known_type IN ('party','box'))")
                self.db.execute("ALTER TABLE pokemon ADD COLUMN box_index INTEGER CHECK(box_index BETWEEN 1 AND 14)")
                self.db.execute("ALTER TABLE pokemon ADD COLUMN slot_index INTEGER CHECK(slot_index BETWEEN 1 AND 30)")
                rows = self.db.execute("SELECT run_id,pokemon_id,in_party,current_data FROM pokemon").fetchall()
                for run_id, identity, in_party, raw in rows:
                    p = json.loads(raw)
                    self.db.execute("""UPDATE pokemon SET location_type=?, slot_index=?, current_data=?
                        WHERE run_id=? AND pokemon_id=?""",
                        ("party" if in_party else "unknown", p["slot"],
                         encode(compact_data(p, "party")), run_id, identity))
                for run_id, raw in self.db.execute("SELECT run_id,payload FROM checkpoints").fetchall():
                    message = json.loads(raw)
                    metadata = {k: message[k] for k in ("schema_version", "type", "game_code", "sequence")}
                    self.db.execute("UPDATE checkpoints SET payload=? WHERE run_id=?", (encode(metadata), run_id))
            self.db.execute("""CREATE TABLE context_events (
                session_id TEXT NOT NULL REFERENCES sessions(id),
                sequence INTEGER NOT NULL,
                type TEXT NOT NULL,
                pokemon_id TEXT,
                occurred_at TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (session_id, sequence)
            ) WITHOUT ROWID""")
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def start_session(self):
        session_id = str(uuid4())
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            timestamp = utc_now()
            # One writer per run. A new connection supersedes stale/crashed sessions.
            for stale_session, sequence in self.db.execute("""
                SELECT s.id, MAX(e.sequence) FROM sessions s
                JOIN context_events e ON e.session_id=s.id
                WHERE s.run_id=? AND s.ended_at IS NULL GROUP BY s.id
            """, (self.run_id,)).fetchall():
                self._insert_context_event(stale_session, sequence + 1, "observation_interrupted",
                                           {"reason": "receiver_restarted"}, None, timestamp)
            self.db.execute("UPDATE sessions SET ended_at=? WHERE run_id=? AND ended_at IS NULL",
                            (timestamp, self.run_id))
            self.db.execute("INSERT INTO sessions(id,run_id,started_at) VALUES (?,?,?)",
                            (session_id, self.run_id, timestamp))
        return session_id

    def _insert_context_event(self, session_id, sequence, kind, data, pokemon_id, timestamp):
        self.db.execute("INSERT INTO context_events VALUES (?,?,?,?,?,?)",
                        (session_id, sequence, kind, pokemon_id, timestamp, encode(data)))

    def record_context_event(self, session_id, sequence, kind, data, pokemon_id=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM sessions WHERE id=? AND run_id=? AND ended_at IS NULL",
                               (session_id, self.run_id)).fetchone() is None:
                raise ValueError("Invalid or closed session")
            self._insert_context_event(session_id, sequence, kind, data, pokemon_id, utc_now())

    def end_session(self, session_id, context_end=None):
        with self.db:
            timestamp = utc_now()
            ended = self.db.execute("UPDATE sessions SET ended_at=? WHERE id=? AND run_id=? AND ended_at IS NULL",
                                    (timestamp, session_id, self.run_id))
            if ended.rowcount and context_end is not None:
                sequence, data = context_end
                self._insert_context_event(session_id, sequence, "observation_interrupted", data, None, timestamp)

    def record(self, session_id, message, events):
        if message["game_code"] != self.game_code:
            raise ValueError("Snapshot game mismatch")
        version = message.get("schema_version")
        if type(version) is not int:
            raise ValueError("Invalid schema version")
        if version == 1 and message.get("type") == "party_snapshot":
            indexed = dict(message, schema_version=2, type="inventory_snapshot", storage=[])
        elif version == 2 and message.get("type") == "inventory_snapshot":
            indexed = message
        else:
            raise ValueError("Unsupported protocol")
        sequence, current = _index_inventory(indexed)
        timestamp = utc_now()
        saved_events = 0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            session = self.db.execute("SELECT 1 FROM sessions WHERE id=? AND run_id=? AND ended_at IS NULL",
                                      (session_id, self.run_id)).fetchone()
            if session is None:
                raise ValueError("Invalid or closed session")
            checkpoint = self.db.execute("SELECT session_id,sequence,updated_at FROM checkpoints WHERE run_id=?",
                                         (self.run_id,)).fetchone()
            if checkpoint and checkpoint[0] == session_id and sequence <= checkpoint[1]:
                raise ValueError("Outdated snapshot")
            if checkpoint and checkpoint[0] != session_id:
                # Do not allow two live receiver sessions to overwrite the same run.
                active = self.db.execute("SELECT 1 FROM sessions WHERE id=? AND ended_at IS NULL", (checkpoint[0],)).fetchone()
                if active:
                    raise ValueError("Another session is active for this run")
            # Only previously observed identities can become unknown. A v1 snapshot
            # does not observe the PC, so it also marks prior box locations unknown.
            observed = {row[0] for row in self.db.execute(
                "SELECT pokemon_id FROM pokemon WHERE run_id=? AND location_type!='unknown'", (self.run_id,))}
            for identity in observed - current.keys():
                self.db.execute("""UPDATE pokemon SET in_party=0,location_type='unknown',last_seen_at=?
                    WHERE run_id=? AND pokemon_id=?""",
                    (checkpoint[2] if checkpoint else timestamp, self.run_id, identity))
            for identity, entry in current.items():
                p, loc = entry["pokemon"], entry["location"]
                kind = loc["type"]
                self.db.execute("""INSERT INTO pokemon
                    (run_id,pokemon_id,species,in_party,current_data,first_seen_at,last_seen_at,
                     location_type,last_known_type,box_index,slot_index)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(run_id,pokemon_id) DO UPDATE SET
                        species=excluded.species,in_party=excluded.in_party,
                        current_data=excluded.current_data,last_seen_at=excluded.last_seen_at,
                        location_type=excluded.location_type,last_known_type=excluded.last_known_type,
                        box_index=excluded.box_index,slot_index=excluded.slot_index
                    WHERE pokemon.species IS NOT excluded.species
                       OR pokemon.current_data IS NOT excluded.current_data
                       OR pokemon.location_type IS NOT excluded.location_type
                       OR pokemon.box_index IS NOT excluded.box_index
                       OR pokemon.slot_index IS NOT excluded.slot_index""",
                    (self.run_id, identity, p["species"], int(kind == "party"),
                     encode(compact_data(p, kind)), timestamp, timestamp,
                     kind, kind, loc.get("box"), loc["slot"]))
            for index, event in enumerate(events):
                if event["sequence"] != sequence:
                    raise ValueError("Event sequence mismatch")
                if not persist_event(event):
                    continue
                self.db.execute("""INSERT INTO events
                    (session_id,sequence,event_index,type,pokemon_id,occurred_at,payload)
                    VALUES (?,?,?,?,?,?,?)""",
                    (session_id, sequence, index, event["type"], event.get("pokemon_id"), timestamp, encode(event)))
                saved_events += 1
            metadata = {k: message[k] for k in ("schema_version", "type", "game_code", "sequence")}
            self.db.execute("""INSERT INTO checkpoints(run_id,session_id,sequence,updated_at,payload)
                VALUES (?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET
                session_id=excluded.session_id, sequence=excluded.sequence,
                updated_at=excluded.updated_at,payload=excluded.payload""",
                (self.run_id, session_id, sequence, timestamp, encode(metadata)))
        return saved_events

    def get_known_locations(self):
        return {identity: location(kind, box, slot) for identity, kind, box, slot in
                self.db.execute("SELECT pokemon_id,last_known_type,box_index,slot_index FROM pokemon WHERE run_id=?", (self.run_id,))}

    def get_inventory(self):
        """Last recorded inventory, including unknown locations; not a live reading."""
        rows = self.db.execute("""SELECT p.pokemon_id,p.species,p.current_data,p.location_type,
                p.last_known_type,p.box_index,p.slot_index,p.first_seen_at,
                CASE WHEN p.location_type!='unknown' THEN COALESCE(c.updated_at,p.last_seen_at)
                     ELSE p.last_seen_at END
            FROM pokemon p LEFT JOIN checkpoints c ON c.run_id=p.run_id WHERE p.run_id=?
            ORDER BY p.pokemon_id""", (self.run_id,))
        result = []
        for identity, species, raw, kind, last_kind, box, slot, first, last in rows:
            ot_id, pid = (int(part, 16) for part in identity.split(":"))
            p = dict(json.loads(raw), pid=pid, ot_id=ot_id, species=species)
            result.append({"pokemon_id": identity, "location": location(kind, box, slot),
                           "last_known_location": location(last_kind, box, slot),
                           "pokemon": p, "first_seen_at": first, "last_seen_at": last})
        return result

    def get_checkpoint(self):
        row = self.db.execute("SELECT payload FROM checkpoints WHERE run_id=?", (self.run_id,)).fetchone()
        if row is None:
            return None
        message = json.loads(row[0])
        party, storage = [], []
        for entry in self.get_inventory():
            loc = entry["location"]
            if loc["type"] == "party":
                party.append(dict(entry["pokemon"], slot=loc["slot"]))
            elif loc["type"] == "box":
                storage.append(dict(entry["pokemon"], box=loc["box"], slot=loc["slot"]))
        message["party"] = sorted(party, key=lambda p: p["slot"])
        if message["schema_version"] == 2:
            message["storage"] = sorted(storage, key=lambda p: (p["box"], p["slot"]))
        return message

    def close(self):
        self.db.close()
