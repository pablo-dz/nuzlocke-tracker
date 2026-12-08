"""Selective persistent storage for the Nuzlocke Tracker."""

import json
import sqlite3

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


# Events that deserve a permanent historical record.

PERSISTENT_EVENTS = frozenset({
    "PARTY_INITIALIZED",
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

            # Prevent accidentally opening the old schema.
            legacy = self.db.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table'
                  AND name = 'snapshots'
                """
            ).fetchone()

            if legacy:
                raise ValueError(
                    "Legacy database detected. "
                    "Migration required."
                )

            self.db.executescript(SCHEMA)

            with self.db:

                self.db.execute(
                    """
                    INSERT OR IGNORE INTO runs
                    (id, game_code, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (run_id, game_code, utc_now())
                )

                row = self.db.execute(
                    "SELECT game_code FROM runs WHERE id = ?",
                    (run_id,)
                ).fetchone()

                if row[0] != game_code:
                    raise ValueError(
                        "Run belongs to a different game"
                    )

        except Exception:

            self.db.close()
            raise

    def start_session(self):

        session_id = str(uuid4())

        with self.db:

            self.db.execute(
                """
                INSERT INTO sessions
                (id, run_id, started_at)
                VALUES (?, ?, ?)
                """,
                (session_id, self.run_id, utc_now())
            )

        return session_id

    def end_session(self, session_id):

        with self.db:

            self.db.execute(
                """
                UPDATE sessions
                SET ended_at = ?
                WHERE id = ?
                  AND run_id = ?
                  AND ended_at IS NULL
                """,
                (utc_now(), session_id, self.run_id)
            )

    def record(self, session_id, message, events):

        if message["game_code"] != self.game_code:
            raise ValueError("Snapshot game mismatch")

        sequence = message["sequence"]
        party = message["party"]

        if type(sequence) is not int or sequence < 1:
            raise ValueError("Invalid sequence")

        timestamp = utc_now()

        saved_events = 0

        with self.db:

            session = self.db.execute(
                """
                SELECT 1 FROM sessions
                WHERE id = ?
                  AND run_id = ?
                  AND ended_at IS NULL
                """,
                (session_id, self.run_id)
            ).fetchone()

            if session is None:
                raise ValueError("Invalid or closed session")

            checkpoint = self.db.execute(
                """
                SELECT session_id, sequence
                FROM checkpoints
                WHERE run_id = ?
                """,
                (self.run_id,)
            ).fetchone()

            if (
                checkpoint
                and checkpoint[0] == session_id
                and sequence <= checkpoint[1]
            ):
                raise ValueError("Outdated snapshot")

            # Update the currently observed party.

            self.db.execute(
                """
                UPDATE pokemon
                SET in_party = 0
                WHERE run_id = ?
                  AND in_party = 1
                """,
                (self.run_id,)
            )

            for pokemon in party:

                identity = pokemon_identity(pokemon)

                self.db.execute(
                    """
                    INSERT INTO pokemon (
                        run_id,
                        pokemon_id,
                        species,
                        in_party,
                        current_data,
                        first_seen_at,
                        last_seen_at
                    )
                    VALUES (?, ?, ?, 1, ?, ?, ?)

                    ON CONFLICT(run_id, pokemon_id)
                    DO UPDATE SET
                        species = excluded.species,
                        in_party = 1,
                        current_data = excluded.current_data,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (
                        self.run_id,
                        identity,
                        pokemon["species"],
                        encode(pokemon),
                        timestamp,
                        timestamp
                    )
                )

            # Persist only selected events.

            for index, event in enumerate(events):

                if event["sequence"] != sequence:
                    raise ValueError("Event sequence mismatch")

                if event["type"] not in PERSISTENT_EVENTS:
                    continue

                self.db.execute(
                    """
                    INSERT INTO events (
                        session_id,
                        sequence,
                        event_index,
                        type,
                        pokemon_id,
                        occurred_at,
                        payload
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        sequence,
                        index,
                        event["type"],
                        event.get("pokemon_id"),
                        timestamp,
                        encode(event)
                    )
                )

                saved_events += 1

            # Replace the previous checkpoint.

            self.db.execute(
                """
                INSERT INTO checkpoints (
                    run_id,
                    session_id,
                    sequence,
                    updated_at,
                    payload
                )
                VALUES (?, ?, ?, ?, ?)

                ON CONFLICT(run_id)
                DO UPDATE SET
                    session_id = excluded.session_id,
                    sequence = excluded.sequence,
                    updated_at = excluded.updated_at,
                    payload = excluded.payload
                """,
                (
                    self.run_id,
                    session_id,
                    sequence,
                    timestamp,
                    encode(message)
                )
            )

        return saved_events

    def get_checkpoint(self):

        row = self.db.execute(
            """
            SELECT payload FROM checkpoints
            WHERE run_id = ?
            """,
            (self.run_id,)
        ).fetchone()

        return json.loads(row[0]) if row else None

    def close(self):

        self.db.close()