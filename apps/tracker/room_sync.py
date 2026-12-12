"""Reference-only journal for opt-in synchronization of durable tracker facts."""

import json
from uuid import uuid4


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS run_sync_sources (
        run_id TEXT PRIMARY KEY REFERENCES runs(id),
        source_id TEXT NOT NULL UNIQUE
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS run_sync_log (
        position INTEGER PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES run_sync_sources(run_id),
        session_id TEXT NOT NULL REFERENCES sessions(id),
        inventory_event_id INTEGER REFERENCES events(id),
        context_sequence INTEGER,
        CHECK ((inventory_event_id IS NULL) != (context_sequence IS NULL)),
        FOREIGN KEY (session_id, context_sequence) REFERENCES context_events(session_id, sequence)
    )""",
    """CREATE INDEX IF NOT EXISTS idx_run_sync_position ON run_sync_log(run_id, position)""",
    """CREATE TRIGGER IF NOT EXISTS sync_inventory_fact AFTER INSERT ON events BEGIN
        INSERT INTO run_sync_log(run_id,session_id,inventory_event_id)
        SELECT r.run_id,NEW.session_id,NEW.id FROM sessions s
        JOIN run_sync_sources r ON r.run_id=s.run_id WHERE s.id=NEW.session_id;
    END""",
    """CREATE TRIGGER IF NOT EXISTS sync_context_fact AFTER INSERT ON context_events BEGIN
        INSERT INTO run_sync_log(run_id,session_id,context_sequence)
        SELECT r.run_id,NEW.session_id,NEW.sequence FROM sessions s
        JOIN run_sync_sources r ON r.run_id=s.run_id WHERE s.id=NEW.session_id;
    END""",
)


def append_saved_releases(db):
    """Append previously local releases without repacking acknowledged positions."""
    db.execute("""INSERT INTO run_sync_log(run_id,session_id,context_sequence)
        SELECT r.run_id,e.session_id,e.sequence FROM context_events e
        JOIN sessions s ON s.id=e.session_id
        JOIN run_sync_sources r ON r.run_id=s.run_id
        LEFT JOIN run_sync_log l ON l.session_id=e.session_id AND l.context_sequence=e.sequence
        WHERE e.type='pokemon_released' AND l.position IS NULL
        ORDER BY s.rowid,e.sequence
    """)


def enroll_run(storage):
    """Give an existing writable tracker run a stable source ID and index its history."""
    with storage.db:
        storage.db.execute("BEGIN IMMEDIATE")
        row = storage.db.execute("SELECT source_id FROM run_sync_sources WHERE run_id=?",
                                 (storage.run_id,)).fetchone()
        if row is None:
            source_id = str(uuid4())
            storage.db.execute("INSERT INTO run_sync_sources VALUES (?,?)", (storage.run_id, source_id))
            storage.db.execute("""INSERT INTO run_sync_log(run_id,session_id,inventory_event_id,context_sequence)
                SELECT ?,session_id,inventory_id,context_seq FROM (
                    SELECT e.session_id,e.id AS inventory_id,NULL AS context_seq,e.occurred_at,s.rowid AS session_order
                    FROM sessions s JOIN events e ON e.session_id=s.id WHERE s.run_id=?
                    UNION ALL
                    SELECT e.session_id,NULL,e.sequence,e.occurred_at,s.rowid
                    FROM sessions s JOIN context_events e ON e.session_id=s.id
                    WHERE s.run_id=?
                ) ORDER BY session_order,occurred_at,inventory_id,context_seq
            """, (storage.run_id, storage.run_id, storage.run_id))
        else:
            source_id, = row
    return source_id


def read_batch(storage, after, limit=64):
    """Read a bounded batch after a previously acknowledged journal position."""
    if type(after) is not int or not 0 <= after <= 2**63 - 1:
        raise ValueError("Invalid synchronization cursor")
    if type(limit) is not int or not 1 <= limit <= 64:
        raise ValueError("Batch limit must be between 1 and 64")
    with storage.db:
        storage.db.execute("BEGIN")
        source = storage.db.execute("SELECT source_id FROM run_sync_sources WHERE run_id=?",
                                    (storage.run_id,)).fetchone()
        if source is None:
            raise ValueError("Run is not enrolled for synchronization")
        if after and storage.db.execute("SELECT 1 FROM run_sync_log WHERE run_id=? AND position=?",
                                        (storage.run_id, after)).fetchone() is None:
            raise ValueError("Unknown synchronization cursor for this run")
        rows = storage.db.execute("""
            WITH batch AS (
                SELECT position,session_id,inventory_event_id,context_sequence
                FROM run_sync_log WHERE run_id=? AND position>? ORDER BY position LIMIT ?
            )
            SELECT b.position,b.session_id,COALESCE(i.sequence,c.sequence),i.id,i.event_index,
                   COALESCE(i.type,c.type),COALESCE(i.pokemon_id,c.pokemon_id),
                   COALESCE(i.occurred_at,c.occurred_at),COALESCE(i.payload,c.payload)
            FROM batch b LEFT JOIN events i ON i.id=b.inventory_event_id
            LEFT JOIN context_events c ON c.session_id=b.session_id AND c.sequence=b.context_sequence
            ORDER BY b.position
        """, (storage.run_id, after, limit))
        facts = [dict(position=position, session_id=session, sequence=sequence, event_id=event_id,
                      event_index=index, kind=kind, pokemon_id=identity, occurred_at=timestamp,
                      payload=json.loads(payload))
                 for position, session, sequence, event_id, index, kind, identity, timestamp, payload in rows]
    return {"version": 1, "source_id": source[0], "game_code": storage.game_code, "after": after, "facts": facts}
