"""Selective persistent storage for the Nuzlocke Tracker."""

import json
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

if __package__:
    from .capture_zones import (
        capture_opportunity, is_shiny_encounter, later_capture_decision, opening_opponent, species_families,
    )
    from .inventory_events import _index_inventory
    from .room_sync import SCHEMA as ROOM_SYNC_SCHEMA
    from .room_sync import append_saved_releases
else:
    from capture_zones import (
        capture_opportunity, is_shiny_encounter, later_capture_decision, opening_opponent, species_families,
    )
    from inventory_events import _index_inventory
    from room_sync import SCHEMA as ROOM_SYNC_SCHEMA
    from room_sync import append_saved_releases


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


SCHEMA_VERSION = 11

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
    def __init__(self, path, run_id, game_code, *, run_mode="open_or_create", initial_rules=None):
        path = Path(path)
        if run_mode not in ("open_or_create", "start", "resume", "inspect"):
            raise ValueError("Unsupported run mode")
        if initial_rules is not None and run_mode != "start":
            raise ValueError("Initial rules require a new run")
        self.run_id = run_id
        self.game_code = game_code
        if run_mode in ("resume", "inspect"):
            if not path.is_file():
                raise ValueError(f"No saved runs at {path}")
            mode = "ro" if run_mode == "inspect" else "rw"
            self.db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(path))
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone():
                raise ValueError("Legacy database detected. Migration required.")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= SCHEMA_VERSION:
                raise ValueError(f"Unsupported database version: {version}")
            if run_mode != "open_or_create":
                has_runs = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'").fetchone()
                self._check_run_mode(run_mode, self._find_run() if has_runs else None)
            if run_mode == "inspect":
                self.schema_version = version
                return
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.executescript(SCHEMA)
            self._migrate()
            self.schema_version = SCHEMA_VERSION
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                row = self._find_run()
                self._check_run_mode(run_mode, row)
                if row is None:
                    self.db.execute("INSERT INTO runs VALUES (?, ?, ?)", (run_id, game_code, utc_now()))
                    if initial_rules is not None:
                        self._apply_rules(**initial_rules)
        except Exception:
            self.db.close()
            raise

    def _find_run(self):
        return self.db.execute("SELECT game_code FROM runs WHERE id=?", (self.run_id,)).fetchone()

    def _check_run_mode(self, mode, row):
        if mode == "start" and row is not None:
            raise ValueError(f"Run already exists: {self.run_id}. Use --resume to continue it.")
        if mode in ("resume", "inspect") and row is None:
            raise ValueError(f"Unknown run: {self.run_id}. Use --list-runs to see saved runs.")
        if row is not None and row[0] != self.game_code:
            raise ValueError("Run belongs to a different game")

    @staticmethod
    def list_runs(path):
        """Read saved run metadata without creating or migrating a database."""
        path = Path(path)
        if not path.exists():
            return []
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            rows = db.execute("""SELECT r.id,r.game_code,r.created_at,c.updated_at,c.sequence
                FROM runs r LEFT JOIN checkpoints c ON c.run_id=r.id
                ORDER BY COALESCE(c.updated_at,r.created_at) DESC,r.id""")
            return [{"run_id": identity, "game_code": game, "created_at": created,
                     "last_snapshot_at": last_snapshot, "last_sequence": sequence}
                    for identity, game, created, last_snapshot, sequence in rows]
        finally:
            db.close()

    def get_run_summary(self):
        """Return stored run settings and the latest snapshot metadata."""
        row = self.db.execute("""SELECT r.created_at,c.updated_at,c.sequence,
            EXISTS(SELECT 1 FROM permadeath_runs WHERE run_id=r.id),
            (SELECT COUNT(DISTINCT zone_id) FROM capture_zone_maps WHERE run_id=r.id),
            COALESCE((SELECT shiny_bonus FROM capture_zone_options WHERE run_id=r.id),0),
            EXISTS(SELECT 1 FROM duplicate_clause_runs WHERE run_id=r.id),
            (SELECT COUNT(*) FROM level_cap_stages WHERE run_id=r.id)
            FROM runs r LEFT JOIN checkpoints c ON c.run_id=r.id WHERE r.id=?""", (self.run_id,)).fetchone()
        created, last_snapshot, sequence, permadeath, zones, shiny, dupes, caps = row
        return {"run_id": self.run_id, "game_code": self.game_code, "created_at": created,
                "last_snapshot_at": last_snapshot, "last_sequence": sequence,
                "permadeath": bool(permadeath), "capture_zones": zones, "shiny_bonus": bool(shiny),
                "dupes_clause": bool(dupes), "level_cap_stages": caps}

    def _migrate(self):
        """Upgrade persisted observations and rules without changing historical evidence."""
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
            if version < 3:
                self.db.execute("""CREATE TABLE context_events (
                    session_id TEXT NOT NULL REFERENCES sessions(id),
                    sequence INTEGER NOT NULL,
                    type TEXT NOT NULL,
                    pokemon_id TEXT,
                    occurred_at TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (session_id, sequence)
                ) WITHOUT ROWID""")
            if version < 4:
                self.db.execute("""CREATE TABLE permadeath_runs (
                    run_id TEXT PRIMARY KEY REFERENCES runs(id),
                    enabled_at TEXT NOT NULL
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE permadeath_deaths (
                    run_id TEXT NOT NULL REFERENCES permadeath_runs(run_id),
                    pokemon_id TEXT NOT NULL,
                    event_id INTEGER NOT NULL UNIQUE REFERENCES events(id),
                    PRIMARY KEY (run_id, pokemon_id),
                    FOREIGN KEY (run_id, pokemon_id) REFERENCES pokemon(run_id, pokemon_id)
                ) WITHOUT ROWID""")
            if version < 5:
                self.db.execute("""CREATE TABLE capture_zone_maps (
                    run_id TEXT NOT NULL REFERENCES runs(id),
                    map_id INTEGER NOT NULL,
                    zone_id TEXT NOT NULL,
                    PRIMARY KEY (run_id, map_id)
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE capture_opportunities (
                    run_id TEXT NOT NULL REFERENCES runs(id),
                    zone_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('captured','failed','indeterminate')),
                    session_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    PRIMARY KEY (run_id, zone_id),
                    FOREIGN KEY (session_id, sequence) REFERENCES context_events(session_id, sequence)
                ) WITHOUT ROWID""")
            if version < 6:
                self.db.execute("""CREATE TABLE capture_zone_options (
                    run_id TEXT PRIMARY KEY REFERENCES runs(id),
                    shiny_bonus INTEGER NOT NULL CHECK(shiny_bonus IN (0,1))
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE capture_decisions (
                    run_id TEXT NOT NULL REFERENCES runs(id),
                    zone_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('violation','indeterminate','reobserved','exempt')),
                    reason TEXT NOT NULL,
                    PRIMARY KEY (session_id, sequence),
                    FOREIGN KEY (session_id, sequence) REFERENCES context_events(session_id, sequence)
                ) WITHOUT ROWID""")
                self.db.execute("CREATE INDEX idx_capture_decisions_run ON capture_decisions(run_id,zone_id)")
                self.db.execute("""CREATE INDEX idx_context_continuity
                    ON context_events(session_id,sequence)
                    WHERE type='observation_interrupted'""")
            if version < 7:
                self.db.execute("""CREATE TABLE level_cap_stages (
                    run_id TEXT NOT NULL REFERENCES runs(id),
                    badge_mask INTEGER NOT NULL CHECK(badge_mask BETWEEN 0 AND 255),
                    league_cleared INTEGER NOT NULL CHECK(league_cleared IN (0,1)),
                    cap INTEGER NOT NULL CHECK(cap BETWEEN 1 AND 100),
                    PRIMARY KEY (run_id,badge_mask,league_cleared)
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE level_cap_findings (
                    run_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    progress_sequence INTEGER NOT NULL,
                    inventory_sequence INTEGER NOT NULL,
                    pokemon_id TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('violation','review')),
                    observed_level INTEGER NOT NULL CHECK(observed_level BETWEEN 1 AND 100),
                    cap INTEGER NOT NULL CHECK(cap BETWEEN 1 AND 100),
                    level_event_id INTEGER REFERENCES events(id),
                    CHECK(observed_level > cap AND (status='violation')=(level_event_id IS NOT NULL)),
                    PRIMARY KEY (session_id,progress_sequence,inventory_sequence,pokemon_id),
                    FOREIGN KEY (session_id,progress_sequence) REFERENCES context_events(session_id,sequence),
                    FOREIGN KEY (run_id,pokemon_id) REFERENCES pokemon(run_id,pokemon_id)
                ) WITHOUT ROWID""")
                self.db.execute("CREATE INDEX idx_level_cap_findings_run ON level_cap_findings(run_id)")
            if version < 8:
                self.db.execute("""CREATE TABLE duplicate_clause_runs (
                    run_id TEXT PRIMARY KEY REFERENCES runs(id)
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE capture_family_claims (
                    run_id TEXT NOT NULL REFERENCES duplicate_clause_runs(run_id),
                    family_id INTEGER NOT NULL,
                    session_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    PRIMARY KEY (run_id, family_id),
                    FOREIGN KEY (session_id, sequence) REFERENCES context_events(session_id, sequence)
                ) WITHOUT ROWID""")
                self.db.execute("""CREATE TABLE capture_duplicate_evidence (
                    session_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    run_id TEXT NOT NULL,
                    family_id INTEGER NOT NULL,
                    PRIMARY KEY (session_id, sequence),
                    FOREIGN KEY (session_id, sequence) REFERENCES capture_decisions(session_id, sequence),
                    FOREIGN KEY (run_id, family_id) REFERENCES capture_family_claims(run_id, family_id)
                ) WITHOUT ROWID""")
            if version >= 9:
                self.db.execute("DROP TRIGGER IF EXISTS sync_context_fact")
            self.db.execute("""CREATE INDEX IF NOT EXISTS idx_context_releases
                ON context_events(session_id, sequence) WHERE type='pokemon_released'""")
            for statement in ROOM_SYNC_SCHEMA:
                self.db.execute(statement)
            append_saved_releases(self.db)
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def configure_rules(self, *, capture_zones=None, permadeath=False, level_caps=None):
        """Apply the requested rule options together, or leave the run's policy intact."""
        if capture_zones is None and not permadeath and level_caps is None:
            return
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._apply_rules(capture_zones=capture_zones, permadeath=permadeath, level_caps=level_caps)

    def _apply_rules(self, *, capture_zones=None, permadeath=False, level_caps=None):
        if capture_zones is not None:
            assignments, shiny_bonus, dupes_clause = capture_zones
            self._configure_capture_zones(assignments, shiny_bonus=shiny_bonus, dupes_clause=dupes_clause)
        if permadeath:
            self.db.execute("""INSERT INTO permadeath_runs(run_id,enabled_at) VALUES (?,?)
                ON CONFLICT(run_id) DO NOTHING""", (self.run_id, utc_now()))
        if level_caps is not None:
            self._configure_level_caps(level_caps)

    def enable_permadeath(self):
        """Activate permadeath prospectively and keep it enabled for this run."""
        self.configure_rules(permadeath=True)

    def _permadeath_evidence(self, pokemon_id=None, *, limit=None):
        query = """
            SELECT e.id,e.session_id,e.sequence,e.occurred_at,d.pokemon_id
            FROM permadeath_deaths d JOIN events e ON e.id=d.event_id
            WHERE d.run_id=?
        """
        if pokemon_id is None:
            order = " ORDER BY e.id" if limit is None else " ORDER BY e.id DESC LIMIT ?"
            params = (self.run_id,) if limit is None else (self.run_id, limit)
            return self.db.execute(query + order, params)
        return self.db.execute(query + " AND d.pokemon_id=?", (self.run_id, pokemon_id))

    def get_permadeath(self, pokemon_id):
        """Return the permanent exclusion and its evidence, if recorded."""
        if pokemon_id is None:
            return None
        row = self._permadeath_evidence(pokemon_id).fetchone()
        if row is None:
            return None
        event_id, session_id, sequence, occurred_at, _ = row
        return {"event_id": event_id, "session_id": session_id, "sequence": sequence,
                "occurred_at": occurred_at}

    def configure_capture_zones(self, assignments, *, shiny_bonus=False, dupes_clause=False):
        self.configure_rules(capture_zones=(assignments, shiny_bonus, dupes_clause))

    def _configure_capture_zones(self, assignments, *, shiny_bonus=False, dupes_clause=False):
        """Apply a validated map policy prospectively and keep it fixed for this run."""
        if type(shiny_bonus) is not bool:
            raise ValueError("shiny_bonus must be a boolean")
        if type(dupes_clause) is not bool:
            raise ValueError("dupes_clause must be a boolean")
        if not assignments:
            raise ValueError("At least one capture zone is required")
        if dupes_clause:
            species_families(self.game_code)
        existing = dict(self.db.execute(
            "SELECT map_id,zone_id FROM capture_zone_maps WHERE run_id=?", (self.run_id,)))
        if existing:
            options = self.db.execute("SELECT shiny_bonus FROM capture_zone_options WHERE run_id=?",
                                      (self.run_id,)).fetchone()
            existing_dupes = self.db.execute("SELECT 1 FROM duplicate_clause_runs WHERE run_id=?",
                                             (self.run_id,)).fetchone() is not None
            if (existing != assignments or bool(options and options[0]) != shiny_bonus
                    or existing_dupes != dupes_clause):
                raise ValueError("Capture zones are already configured differently for this run")
            return
        self.db.executemany("INSERT INTO capture_zone_maps VALUES (?,?,?)",
                            ((self.run_id, map_id, zone) for map_id, zone in assignments.items()))
        self.db.execute("INSERT INTO capture_zone_options VALUES (?,?)", (self.run_id, int(shiny_bonus)))
        if dupes_clause:
            self.db.execute("INSERT INTO duplicate_clause_runs VALUES (?)", (self.run_id,))

    def get_capture_opportunities(self):
        """List configured zones with their first attributable result or observation gap."""
        rows = self.db.execute("""
            SELECT DISTINCT m.zone_id,COALESCE(o.status,'unobserved'),o.session_id,o.sequence,e.pokemon_id
            FROM capture_zone_maps m
            LEFT JOIN capture_opportunities o ON o.run_id=m.run_id AND o.zone_id=m.zone_id
            LEFT JOIN context_events e ON e.session_id=o.session_id AND e.sequence=o.sequence
            WHERE m.run_id=? ORDER BY m.zone_id
        """, (self.run_id,))
        return {zone: {"status": status, "session_id": session, "sequence": sequence, "pokemon_id": identity}
                for zone, status, session, sequence, identity in rows}

    def get_capture_decisions(self, *, limit=None):
        """Return capture rule decisions and their durable evidence references."""
        family_columns = "NULL,NULL,NULL"
        family_joins = ""
        zone_evidence = ""
        if self.schema_version >= 8:
            family_columns = "x.family_id,f.session_id,f.sequence"
            family_joins = """
                LEFT JOIN capture_duplicate_evidence x ON x.session_id=d.session_id AND x.sequence=d.sequence
                LEFT JOIN capture_family_claims f ON f.run_id=x.run_id AND f.family_id=x.family_id
            """
            zone_evidence = "AND x.family_id IS NULL"
        order = "ASC" if limit is None else "DESC"
        rows = self.db.execute(f"""
            SELECT d.zone_id,d.session_id,d.sequence,e.pokemon_id,d.status,d.reason,
                   o.session_id,o.sequence,{family_columns}
            FROM capture_decisions d
            JOIN context_events e ON e.session_id=d.session_id AND e.sequence=d.sequence
            JOIN sessions s ON s.id=d.session_id
            {family_joins}
            LEFT JOIN capture_opportunities o ON o.run_id=d.run_id AND o.zone_id=d.zone_id
                                                AND d.status!='exempt' {zone_evidence}
            WHERE d.run_id=? ORDER BY s.rowid {order},d.sequence {order} LIMIT ?
        """, (self.run_id, -1 if limit is None else limit))
        decisions = []
        for row in rows:
            zone, session, sequence, identity, status, reason, first_session, first_sequence, family, source, source_seq = row
            decision = {"zone_id": zone, "session_id": session, "sequence": sequence, "pokemon_id": identity,
                        "status": status, "reason": reason, "first_session_id": first_session,
                        "first_sequence": first_sequence}
            if family is not None:
                decision.update(family_id=family, family_capture_session_id=source, family_capture_sequence=source_seq)
            decisions.append(decision)
        return decisions

    def get_level_cap_stages(self):
        rows = self.db.execute(
            "SELECT badge_mask,league_cleared,cap FROM level_cap_stages WHERE run_id=?", (self.run_id,))
        return {(mask, bool(cleared)): cap for mask, cleared, cap in rows}

    def configure_level_caps(self, stages):
        self.configure_rules(level_caps=stages)

    def _configure_level_caps(self, stages):
        """Apply validated stage caps prospectively and keep them fixed for the run."""
        if not stages:
            raise ValueError("At least one level cap stage is required")
        existing = self.get_level_cap_stages()
        if existing:
            if existing != stages:
                raise ValueError("Level caps are already configured differently for this run")
            return
        self.db.executemany("INSERT INTO level_cap_stages VALUES (?,?,?,?)",
                            ((self.run_id, mask, cleared, cap) for (mask, cleared), cap in stages.items()))

    def get_level_cap_findings(self, *, include_evidence=False, limit=None):
        """Return rule decisions and their inventory and progress evidence references."""
        columns = ""
        evidence_joins = ""
        if include_evidence:
            columns = ", p.payload, e.payload"
            evidence_joins = """
                JOIN context_events p ON p.session_id=f.session_id AND p.sequence=f.progress_sequence
                LEFT JOIN events e ON e.id=f.level_event_id
            """
        order = "ASC" if limit is None else "DESC"
        rows = self.db.execute(f"""
            SELECT f.status,f.pokemon_id,f.observed_level,f.cap,f.session_id,f.progress_sequence,
                   f.inventory_sequence,f.level_event_id{columns}
            FROM level_cap_findings f JOIN sessions s ON s.id=f.session_id
            {evidence_joins}
            WHERE f.run_id=? ORDER BY s.rowid {order},f.progress_sequence {order},
                f.inventory_sequence {order},f.pokemon_id LIMIT ?
        """, (self.run_id, -1 if limit is None else limit))
        fields = ("status", "pokemon_id", "level", "cap", "session_id", "progress_sequence",
                  "inventory_sequence", "level_event_id")
        findings = []
        for row in rows:
            finding = dict(zip(fields, row))
            if include_evidence:
                progress, level_event = row[-2:]
                finding["progress"] = json.loads(progress)
                finding["level_change"] = json.loads(level_event)["data"] if level_event is not None else None
            findings.append(finding)
        return findings

    def get_rule_review(self):
        """Read persisted rule outcomes and their evidence in a single SQLite view."""
        with self.db:
            self.db.execute("BEGIN")
            self.schema_version = self.db.execute("PRAGMA user_version").fetchone()[0]
            return self.read_rule_review()

    def read_rule_review(self, limit=None):
        """Read rule evidence inside an existing transaction."""
        version = self.schema_version
        deaths = list(self._permadeath_evidence(limit=limit)) if version >= 4 else []
        gaps = []
        if version >= 5:
            order = "o.zone_id" if limit is None else "s.rowid DESC,o.sequence DESC"
            gaps = [(zone, session, sequence, identity, kind, json.loads(raw))
                    for zone, session, sequence, identity, kind, raw in self.db.execute(f"""
                        SELECT o.zone_id,o.session_id,o.sequence,e.pokemon_id,e.type,e.payload
                        FROM capture_opportunities o JOIN context_events e
                            ON e.session_id=o.session_id AND e.sequence=o.sequence
                        JOIN sessions s ON s.id=o.session_id
                        WHERE o.run_id=? AND o.status='indeterminate' ORDER BY {order} LIMIT ?
                    """, (self.run_id, -1 if limit is None else limit))]
        captures = self.get_capture_decisions(limit=limit) if version >= 6 else []
        levels = self.get_level_cap_findings(include_evidence=True, limit=limit) if version >= 7 else []
        return deaths, gaps, captures, levels

    def _insert_level_cap_findings(self, session_id, findings, level_event_ids):
        self.db.executemany("""INSERT INTO level_cap_findings (
                run_id,session_id,progress_sequence,inventory_sequence,pokemon_id,status,
                observed_level,cap,level_event_id) VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(session_id,progress_sequence,inventory_sequence,pokemon_id) DO NOTHING""",
            ((self.run_id, session_id, finding.progress_sequence, finding.inventory_sequence,
              finding.pokemon_id, finding.status, finding.level, finding.cap,
              level_event_ids[finding.pokemon_id] if finding.status == "violation" else None)
             for finding in findings))

    def get_progress(self):
        """Return the latest durable progress and whether its observation is still valid."""
        if self.schema_version < 3:
            return None
        row = self.db.execute("""
            SELECT e.session_id,e.sequence,e.payload,e.occurred_at,s.ended_at IS NULL AND NOT EXISTS (
                SELECT 1 FROM context_events loss WHERE loss.session_id=e.session_id
                AND loss.sequence>e.sequence AND loss.type IN ('observation_interrupted','progress_unavailable')
            )
            FROM context_events e JOIN sessions s ON s.id=e.session_id
            WHERE s.run_id=? AND e.type='progress_observed'
            ORDER BY s.rowid DESC,e.sequence DESC LIMIT 1
        """, (self.run_id,)).fetchone()
        if row is None:
            return None
        session, sequence, raw, observed_at, current = row
        return dict(json.loads(raw), session_id=session, sequence=sequence,
                    observed_at=observed_at, current=bool(current))

    def get_recent_releases(self):
        """Return the 20 most recent local release observations in receipt order."""
        if self.schema_version < 3:
            return []
        rows = self.db.execute("""
            SELECT e.session_id,e.sequence,e.pokemon_id,e.occurred_at,e.payload
            FROM sessions s JOIN context_events e ON e.session_id=s.id
            WHERE s.run_id=? AND e.type='pokemon_released'
            ORDER BY s.rowid DESC,e.sequence DESC LIMIT 20
        """, (self.run_id,))
        return [dict(json.loads(raw), session_id=session, sequence=sequence,
                     pokemon_id=identity, observed_at=timestamp)
                for session, sequence, identity, timestamp, raw in rows]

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
        if kind == "pokemon_released":
            if pokemon_id is None:
                raise ValueError("A confirmed release requires a Pokemon identity")
            data = {key: value for key, value in data.items() if key not in ("pid", "ot_id")}
        self.db.execute("INSERT INTO context_events VALUES (?,?,?,?,?,?)",
                        (session_id, sequence, kind, pokemon_id, timestamp, encode(data)))

        observation = capture_opportunity(kind, data)
        if observation is None:
            return None
        map_id, status = observation
        if status == "captured" and pokemon_id is None:
            raise ValueError("A confirmed capture requires a Pokemon identity")
        row = self.db.execute("""
            SELECT m.zone_id,COALESCE(c.shiny_bonus,0),d.run_id IS NOT NULL
            FROM capture_zone_maps m
            LEFT JOIN capture_zone_options c ON c.run_id=m.run_id
            LEFT JOIN duplicate_clause_runs d ON d.run_id=m.run_id
            WHERE m.run_id=? AND m.map_id=?
        """, (self.run_id, map_id)).fetchone()
        if row is None:
            return None
        zone, shiny_bonus, dupes_clause = row
        family = None
        if dupes_clause:
            species = opening_opponent(kind, data)["species"]
            family = species_families(self.game_code).get(str(species))
        if shiny_bonus and is_shiny_encounter(kind, data):
            if status == "captured":
                self._claim_capture_family(family, session_id, sequence)
                return self._record_capture_decision(session_id, sequence, zone, "exempt", "shiny_bonus")
            return None
        if dupes_clause:
            if family is None:
                status = "indeterminate"
            else:
                claimant = self.db.execute("""
                    SELECT e.pokemon_id FROM capture_family_claims f JOIN context_events e
                    ON e.session_id=f.session_id AND e.sequence=f.sequence
                    WHERE f.run_id=? AND f.family_id=?
                """, (self.run_id, family)).fetchone()
                if claimant:
                    return self._assess_duplicate(
                        session_id, sequence, zone, family, status, pokemon_id, claimant[0])

        result = self.db.execute("""INSERT INTO capture_opportunities
            (run_id,zone_id,status,session_id,sequence) VALUES (?,?,?,?,?)
            ON CONFLICT(run_id,zone_id) DO NOTHING""",
            (self.run_id, zone, status, session_id, sequence))
        if result.rowcount:
            if status == "captured":
                self._claim_capture_family(family, session_id, sequence)
            return "opportunity", zone, status
        if status == "captured":
            return self._assess_later_capture(session_id, sequence, zone, data["battle"], pokemon_id)

    def _claim_capture_family(self, family, session_id, sequence):
        if family is not None:
            self.db.execute("""INSERT INTO capture_family_claims VALUES (?,?,?,?)
                ON CONFLICT(run_id,family_id) DO NOTHING""",
                (self.run_id, family, session_id, sequence))

    def _assess_duplicate(self, session_id, sequence, zone, family, status, pokemon_id, prior_identity):
        decision, reason = "exempt", "duplicate_encounter"
        if status == "captured":
            reobserved = pokemon_id == prior_identity or self.db.execute("""
                SELECT 1 FROM capture_decisions d
                JOIN context_events e ON e.session_id=d.session_id AND e.sequence=d.sequence
                WHERE d.run_id=? AND d.reason='duplicate_capture' AND e.pokemon_id=? LIMIT 1
            """, (self.run_id, pokemon_id)).fetchone() is not None
            if reobserved:
                decision, reason = "reobserved", "duplicate_reobserved"
            else:
                decision, reason = "violation", "duplicate_capture"
        self._record_capture_decision(session_id, sequence, zone, decision, reason)
        self.db.execute("INSERT INTO capture_duplicate_evidence VALUES (?,?,?,?)",
                        (session_id, sequence, self.run_id, family))
        return "duplicate", zone, decision

    def _record_capture_decision(self, session_id, sequence, zone, status, reason):
        self.db.execute("""INSERT INTO capture_decisions
            (run_id,zone_id,session_id,sequence,status,reason) VALUES (?,?,?,?,?,?)""",
            (self.run_id, zone, session_id, sequence, status, reason))
        return "decision", zone, status

    def _assess_later_capture(self, session_id, sequence, zone, battle, pokemon_id):
        first_status, first_session, first_sequence, first_identity, raw = self.db.execute("""
            SELECT o.status,o.session_id,o.sequence,e.pokemon_id,e.payload
            FROM capture_opportunities o
            JOIN context_events e ON e.session_id=o.session_id AND e.sequence=o.sequence
            WHERE o.run_id=? AND o.zone_id=?
        """, (self.run_id, zone)).fetchone()
        identity_reobserved = first_identity == pokemon_id or self.db.execute("""
            SELECT 1 FROM capture_decisions d
            JOIN context_events e ON e.session_id=d.session_id AND e.sequence=d.sequence
            WHERE d.run_id=? AND d.zone_id=? AND e.pokemon_id=? LIMIT 1
        """, (self.run_id, zone, pokemon_id)).fetchone() is not None
        continuous = False
        if (not identity_reobserved and first_status != "indeterminate"
                and first_session == session_id and not battle["partial"]):
            first_battle = json.loads(raw)["battle"]
            continuous = battle["first_frame"] > first_battle["frame"] and self.db.execute("""
                SELECT 1 FROM context_events WHERE session_id=? AND sequence>? AND sequence<?
                AND type='observation_interrupted' LIMIT 1
            """, (session_id, first_sequence, sequence)).fetchone() is None
        status, reason = later_capture_decision(first_status, identity_reobserved, continuous)
        return self._record_capture_decision(session_id, sequence, zone, status, reason)

    def record_context_event(self, session_id, sequence, kind, data, pokemon_id=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM sessions WHERE id=? AND run_id=? AND ended_at IS NULL",
                               (session_id, self.run_id)).fetchone() is None:
                raise ValueError("Invalid or closed session")
            return self._insert_context_event(session_id, sequence, kind, data, pokemon_id, utc_now())

    def end_session(self, session_id, context_end=None):
        with self.db:
            timestamp = utc_now()
            ended = self.db.execute("UPDATE sessions SET ended_at=? WHERE id=? AND run_id=? AND ended_at IS NULL",
                                    (timestamp, session_id, self.run_id))
            if ended.rowcount and context_end is not None:
                sequence, data = context_end
                return self._insert_context_event(session_id, sequence, "observation_interrupted", data, None, timestamp)

    def record(self, session_id, message, events, *, level_findings=()):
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
            level_event_ids = {}
            for index, event in enumerate(events):
                if event["sequence"] != sequence:
                    raise ValueError("Event sequence mismatch")
                if not persist_event(event):
                    continue
                cursor = self.db.execute("""INSERT INTO events
                    (session_id,sequence,event_index,type,pokemon_id,occurred_at,payload)
                    VALUES (?,?,?,?,?,?,?)""",
                    (session_id, sequence, index, event["type"], event.get("pokemon_id"), timestamp, encode(event)))
                if level_findings and event["type"] == "POKEMON_LEVEL_CHANGED":
                    level_event_ids[event["pokemon_id"]] = cursor.lastrowid
                # Only the paired context stream signals frame and inventory discontinuities.
                if version == 2 and event["type"] == "POKEMON_FAINTED":
                    identity = event["pokemon_id"]
                    entry = current.get(identity)
                    if (entry is None or entry["location"]["type"] != "party"
                            or entry["pokemon"]["hp"] != 0):
                        raise ValueError("Faint evidence must refer to an observed party Pokemon with zero HP")
                    self.db.execute("""INSERT INTO permadeath_deaths (run_id,pokemon_id,event_id)
                        SELECT run_id,?,? FROM permadeath_runs WHERE run_id=?
                        AND EXISTS (SELECT 1 FROM context_events
                                    WHERE session_id=? AND sequence=0 AND type='context_started')
                        ON CONFLICT(run_id,pokemon_id) DO NOTHING""",
                        (identity, cursor.lastrowid, self.run_id, session_id))
                saved_events += 1
            if level_findings:
                self._insert_level_cap_findings(session_id, level_findings, level_event_ids)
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
        if self.schema_version < 2:
            rows = self.db.execute("""SELECT p.pokemon_id,p.species,p.current_data,
                CASE WHEN p.in_party=1 THEN 'party' ELSE 'unknown' END,'party',NULL,NULL,p.first_seen_at,
                CASE WHEN p.in_party=1 THEN COALESCE(c.updated_at,p.last_seen_at) ELSE p.last_seen_at END
                FROM pokemon p LEFT JOIN checkpoints c ON c.run_id=p.run_id WHERE p.run_id=?
                ORDER BY p.pokemon_id""", (self.run_id,))
        else:
            rows = self.db.execute("""SELECT p.pokemon_id,p.species,p.current_data,p.location_type,
                p.last_known_type,p.box_index,p.slot_index,p.first_seen_at,
                CASE WHEN p.location_type!='unknown' THEN COALESCE(c.updated_at,p.last_seen_at)
                     ELSE p.last_seen_at END
                FROM pokemon p LEFT JOIN checkpoints c ON c.run_id=p.run_id WHERE p.run_id=?
                ORDER BY p.pokemon_id""", (self.run_id,))
        result = []
        for identity, species, raw, kind, last_kind, box, slot, first, last in rows:
            ot_id, pid = (int(part, 16) for part in identity.split(":"))
            stored = json.loads(raw)
            if self.schema_version < 2:
                slot = stored["slot"]
                stored = compact_data(stored, "party")
            p = dict(stored, pid=pid, ot_id=ot_id, species=species)
            result.append({"pokemon_id": identity, "location": location(kind, box, slot),
                           "last_known_location": location(last_kind, box, slot),
                           "pokemon": p, "first_seen_at": first, "last_seen_at": last})
        return result

    def get_saved_observations(self):
        """Read inventory and progress at the same SQLite snapshot."""
        with self.db:
            self.db.execute("BEGIN")
            self.schema_version = self.db.execute("PRAGMA user_version").fetchone()[0]
            row = self.db.execute("SELECT sequence,updated_at,payload FROM checkpoints WHERE run_id=?",
                                  (self.run_id,)).fetchone()
            checkpoint = None
            if row is not None:
                sequence, observed_at, raw = row
                checkpoint = {"sequence": sequence, "observed_at": observed_at,
                              "protocol": json.loads(raw)["schema_version"]}
            return checkpoint, self.get_inventory(), self.get_progress()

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
