"""Persist room identity and the single run slot assigned to each participant."""

from dataclasses import dataclass
from datetime import datetime, timezone
from time import time
from hashlib import sha256
import json
import re
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
from uuid import UUID, uuid4

from .sync import batch_records, cursor, decode_record
from .view import ViewConflict, merge_box_levels, view_record


SCHEMA_VERSION = 6
APPLICATION_ID = 0x4E5A524D  # NZRM
SCHEMA = (
    """CREATE TABLE rooms (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (id, owner_id) REFERENCES room_members(room_id, player_id)
        DEFERRABLE INITIALLY DEFERRED
) WITHOUT ROWID""",

    """CREATE TABLE room_members (
    room_id TEXT NOT NULL REFERENCES rooms(id),
    player_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    joined_at TEXT NOT NULL,
    PRIMARY KEY (room_id, player_id)
) WITHOUT ROWID""",
)
SYNC_SCHEMA = (
    """CREATE TABLE room_runs (
        room_id TEXT NOT NULL,
        player_id TEXT NOT NULL,
        source_id TEXT NOT NULL,
        game_code TEXT NOT NULL,
        last_position INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (room_id, player_id),
        UNIQUE (room_id, source_id),
        FOREIGN KEY (room_id, player_id) REFERENCES room_members(room_id, player_id)
    ) WITHOUT ROWID""",
    """CREATE TABLE room_facts (
        room_id TEXT NOT NULL,
        player_id TEXT NOT NULL,
        position INTEGER NOT NULL,
        session_id TEXT NOT NULL,
        sequence INTEGER NOT NULL,
        event_index INTEGER NOT NULL,
        body TEXT NOT NULL,
        PRIMARY KEY (room_id, player_id, position),
        UNIQUE (room_id, player_id, session_id, sequence, event_index),
        FOREIGN KEY (room_id, player_id) REFERENCES room_runs(room_id, player_id)
    ) WITHOUT ROWID""",
)
ACCESS_SCHEMA = """CREATE TABLE room_credentials (
    player_id TEXT PRIMARY KEY NOT NULL,
    token_digest BLOB NOT NULL UNIQUE
) WITHOUT ROWID"""
INVITATION_SCHEMA = """CREATE TABLE room_invitations (
    room_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    code_digest BLOB NOT NULL UNIQUE,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (room_id, player_id),
    FOREIGN KEY (room_id, player_id) REFERENCES room_members(room_id, player_id)
) WITHOUT ROWID"""
INVITATION_TTL = 24 * 60 * 60
VIEW_SCHEMA = """CREATE TABLE room_views (
    room_id TEXT NOT NULL,
    player_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    snapshot_sequence INTEGER NOT NULL,
    received_at TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (room_id, player_id),
    FOREIGN KEY (room_id, player_id) REFERENCES room_runs(room_id, player_id)
) WITHOUT ROWID"""
RELEASE_KIND = "json_extract(body, '$.kind') = 'pokemon_released'"
RELEASE_INDEX = f"""CREATE INDEX IF NOT EXISTS idx_room_releases
    ON room_facts(room_id, player_id, position) WHERE {RELEASE_KIND}"""


@dataclass(frozen=True)
class Room:
    id: str
    name: str
    owner_id: str
    created_at: str


@dataclass(frozen=True)
class RoomMember:
    room_id: str
    player_id: str
    display_name: str
    joined_at: str


@dataclass(frozen=True)
class RoomRun:
    room_id: str
    player_id: str
    source_id: str
    game_code: str
    last_position: int


def _identifier(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a UUID string")
    try:
        return str(UUID(value))
    except ValueError as error:
        raise ValueError(f"{field} must be a UUID string") from error


def _name(value, field):
    name = value.strip() if isinstance(value, str) else ""
    if not 1 <= len(name) <= 64 or not name.isprintable():
        raise ValueError(f"{field} must contain 1 to 64 printable characters")
    return name


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class RoomStore:
    """Storage for the room service, with one connection per caller."""

    def __init__(self, path):
        self.db = sqlite3.connect(Path(path))
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                version, = self.db.execute("PRAGMA user_version").fetchone()
                application, = self.db.execute("PRAGMA application_id").fetchone()
                if version == 0 and application == 0:
                    if self.db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' LIMIT 1").fetchone():
                        raise ValueError("Expected a separate room database")
                    for statement in SCHEMA:
                        self.db.execute(statement)
                    self.db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                elif application != APPLICATION_ID:
                    raise ValueError("Expected a separate room database")
                elif not 1 <= version <= SCHEMA_VERSION:
                    raise ValueError(f"Unsupported room database version: {version}")
                if version < 2:
                    for statement in SYNC_SCHEMA:
                        self.db.execute(statement)
                if version < 3:
                    self.db.execute(ACCESS_SCHEMA)
                if version < 4:
                    self.db.execute(VIEW_SCHEMA)
                if version < 5:
                    self.db.execute(RELEASE_INDEX)
                if version < 6:
                    self.db.execute(INVITATION_SCHEMA)
                    self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except Exception:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def provision_player(self, player_id):
        """Issue a new credential and invalidate the player's previous token."""
        player_id = _identifier(player_id, "Player ID")
        token = token_urlsafe(32)
        digest = sha256(token.encode("ascii")).digest()
        with self.db:
            self.db.execute("DELETE FROM room_invitations WHERE player_id=?", (player_id,))
            self.db.execute("""INSERT INTO room_credentials VALUES (?,?)
                               ON CONFLICT(player_id) DO UPDATE SET token_digest=excluded.token_digest""",
                            (player_id, digest))
        return token

    def authenticate(self, token):
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            return None
        digest = sha256(token.encode("ascii")).digest()
        row = self.db.execute("SELECT player_id FROM room_credentials WHERE token_digest=?", (digest,)).fetchone()
        return row[0] if row is not None else None

    def has_player(self, player_id):
        return self.db.execute("SELECT 1 FROM room_credentials WHERE player_id=?",
                               (_identifier(player_id, "Player ID"),)).fetchone() is not None

    def create_room(self, room_id, name, owner_id, owner_name):
        """Create a room and its owner together, or return the original room on retry."""
        room_id = _identifier(room_id, "Room ID")
        owner_id = _identifier(owner_id, "Owner ID")
        name = _name(name, "Room name")
        owner_name = _name(owner_name, "Owner name")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            room = self.get_room(room_id)
            if room is None:
                timestamp = _utc_now()
                room = Room(room_id, name, owner_id, timestamp)
                self.db.execute("INSERT INTO rooms VALUES (?,?,?,?)", (room_id, name, owner_id, timestamp))
                self.db.execute("INSERT INTO room_members VALUES (?,?,?,?)", (room_id, owner_id, owner_name, timestamp))
            elif (room.name, room.owner_id, self._get_member(room_id, room.owner_id).display_name) != (
                    name, owner_id, owner_name):
                raise ValueError("Room ID is already in use with different details")
            return room

    def join_room(self, room_id, player_id, display_name):
        """Assign the player one run slot in the room, including across retries."""
        room_id = _identifier(room_id, "Room ID")
        player_id = _identifier(player_id, "Player ID")
        display_name = _name(display_name, "Display name")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.get_room(room_id) is None:
                raise ValueError("Room does not exist")
            member = self._get_member(room_id, player_id)
            if member is None:
                member = RoomMember(room_id, player_id, display_name, _utc_now())
                self.db.execute("INSERT INTO room_members VALUES (?,?,?,?)",
                                (room_id, player_id, display_name, member.joined_at))
            elif member.display_name != display_name:
                raise ValueError("Player already joined with a different display name")
            return member

    def _new_player(self):
        """Insert a fresh identity inside the caller's transaction; never rotate one."""
        player_id = str(uuid4())
        token = token_urlsafe(32)
        self.db.execute("INSERT INTO room_credentials VALUES (?,?)",
                        (player_id, sha256(token.encode("ascii")).digest()))
        return player_id, token

    def create_room_with_owner(self, name, display_name):
        """Local operator only: atomically create a room, owner and credential."""
        name = _name(name, "Room name")
        display_name = _name(display_name, "Owner name")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            player_id, token = self._new_player()
            room = Room(str(uuid4()), name, player_id, _utc_now())
            self.db.execute("INSERT INTO rooms VALUES (?,?,?,?)",
                            (room.id, room.name, room.owner_id, room.created_at))
            self.db.execute("INSERT INTO room_members VALUES (?,?,?,?)",
                            (room.id, player_id, display_name, room.created_at))
        return room, token

    def invite_new_player(self, room_id, display_name):
        """Local operator only: create a distinct member and credential atomically."""
        room_id = _identifier(room_id, "Room ID")
        display_name = _name(display_name, "Display name")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.get_room(room_id) is None:
                raise ValueError("Room does not exist")
            player_id, token = self._new_player()
            member = RoomMember(room_id, player_id, display_name, _utc_now())
            self.db.execute("INSERT INTO room_members VALUES (?,?,?,?)",
                            (room_id, player_id, display_name, member.joined_at))
        return member, token

    def _issue_invitation(self, room_id, player_id):
        code = token_urlsafe(32)
        self.db.execute("""INSERT INTO room_invitations VALUES (?,?,?,?)
            ON CONFLICT(room_id,player_id) DO UPDATE SET
            code_digest=excluded.code_digest, expires_at=excluded.expires_at""",
            (room_id, player_id, sha256(code.encode("ascii")).digest(), int(time()) + INVITATION_TTL))
        return code

    def invite_guest(self, room_id, display_name):
        """Local operator: reserve one named slot and issue a private invitation."""
        room_id = _identifier(room_id, "Room ID")
        display_name = _name(display_name, "Display name")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.get_room(room_id) is None:
                raise ValueError("Room does not exist")
            member = RoomMember(room_id, str(uuid4()), display_name, _utc_now())
            self.db.execute("INSERT INTO room_members VALUES (?,?,?,?)",
                            (room_id, member.player_id, display_name, member.joined_at))
            return member, self._issue_invitation(room_id, member.player_id)

    def renew_invitation(self, room_id, player_id):
        """Replace a pending invitation without changing the member or active credential."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            member = self.get_member(room_id, player_id)
            if member is None:
                raise ValueError("Player is not a room member")
            return self._issue_invitation(member.room_id, member.player_id)

    def redeem_invitation(self, room_id, code, token):
        """Consume a room-specific code and install the new credential atomically."""
        room_id = _identifier(room_id, "Room ID")
        if (not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code)
                or not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
                or token == code):
            raise ValueError("Invalid invitation")
        digest = sha256(code.encode("ascii")).digest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("""SELECT player_id FROM room_invitations
                WHERE room_id=? AND code_digest=? AND expires_at>?""",
                (room_id, digest, int(time()))).fetchone()
            if row is None:
                raise ValueError("Invitation expired, invalid or already used")
            player_id = row[0]
            self.db.execute("""INSERT INTO room_credentials VALUES (?,?)
                ON CONFLICT(player_id) DO UPDATE SET token_digest=excluded.token_digest""",
                (player_id, sha256(token.encode("ascii")).digest()))
            self.db.execute("DELETE FROM room_invitations WHERE player_id=?", (player_id,))
            return self._get_member(room_id, player_id)

    def list_rooms(self):
        """List rooms for the local operator, not for unauthenticated HTTP clients."""
        return [Room(*row) for row in self.db.execute(
            "SELECT id,name,owner_id,created_at FROM rooms ORDER BY created_at,id")]

    def get_room(self, room_id):
        row = self.db.execute("SELECT id,name,owner_id,created_at FROM rooms WHERE id=?",
                              (_identifier(room_id, "Room ID"),)).fetchone()
        return Room(*row) if row is not None else None

    def _get_member(self, room_id, player_id):
        row = self.db.execute("""SELECT room_id,player_id,display_name,joined_at FROM room_members
                               WHERE room_id=? AND player_id=?""", (room_id, player_id)).fetchone()
        return RoomMember(*row) if row is not None else None

    def get_member(self, room_id, player_id):
        return self._get_member(_identifier(room_id, "Room ID"), _identifier(player_id, "Player ID"))

    def list_members(self, room_id):
        return [RoomMember(*row) for row in self.db.execute("""
            SELECT room_id,player_id,display_name,joined_at FROM room_members
            WHERE room_id=? ORDER BY player_id
        """, (_identifier(room_id, "Room ID"),))]

    def bind_run(self, room_id, player_id, source_id, game_code):
        """Assign one enrolled local run to an existing room member."""
        room_id = _identifier(room_id, "Room ID")
        player_id = _identifier(player_id, "Player ID")
        source_id = _identifier(source_id, "Source ID")
        if game_code != "BPEE":
            raise ValueError("Unsupported synchronization game")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self._get_member(room_id, player_id) is None:
                raise ValueError("Player is not a room member")
            self.db.execute("""INSERT INTO room_runs(room_id,player_id,source_id,game_code)
                               VALUES (?,?,?,?) ON CONFLICT DO NOTHING""", (room_id, player_id, source_id, game_code))
            binding = self.get_run(room_id, player_id)
            if binding is None:
                raise ValueError("Source run is already linked to a different player in this room")
            if binding.source_id != source_id:
                raise ValueError("Player already has a different run in this room")
            return binding

    def get_run(self, room_id, player_id):
        row = self.db.execute("""SELECT room_id,player_id,source_id,game_code,last_position FROM room_runs
                               WHERE room_id=? AND player_id=?""",
                              (_identifier(room_id, "Room ID"), _identifier(player_id, "Player ID"))).fetchone()
        return RoomRun(*row) if row is not None else None

    def _fact_rows(self, binding, after, limit):
        return self.db.execute("""SELECT position,session_id,sequence,event_index,body FROM room_facts
                                  WHERE room_id=? AND player_id=? AND position>? ORDER BY position LIMIT ?""",
                               (binding.room_id, binding.player_id, after, limit))

    def apply_batch(self, room_id, player_id, batch):
        """Acknowledge an ordered batch after its facts commit, including exact retries."""
        records = batch_records(batch)
        source_id = _identifier(batch["source_id"], "Source ID")
        after = batch["after"]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            binding = self.get_run(room_id, player_id)
            if binding is None or (binding.source_id, binding.game_code) != (source_id, batch["game_code"]):
                raise ValueError("Batch does not match the room run")
            if after != binding.last_position:
                known = after == 0 or self.db.execute("""SELECT 1 FROM room_facts
                    WHERE room_id=? AND player_id=? AND position=?""",
                    (binding.room_id, binding.player_id, after)).fetchone() is not None
                if not known or self._fact_rows(binding, after, len(records)).fetchall() != records:
                    raise ValueError("Batch does not continue or match acknowledged history")
                return binding.last_position
            if not records:
                return after
            try:
                self.db.executemany("INSERT INTO room_facts VALUES (?,?,?,?,?,?,?)",
                                    ((binding.room_id, binding.player_id, *record) for record in records))
            except sqlite3.IntegrityError as error:
                raise ValueError("Batch repeats a fact under another cursor") from error
            position = records[-1][0]
            self.db.execute("UPDATE room_runs SET last_position=? WHERE room_id=? AND player_id=?",
                            (position, binding.room_id, binding.player_id))
            return position

    def read_facts(self, room_id, player_id, after=0, limit=64):
        after = cursor(after)
        if type(limit) is not int or not 1 <= limit <= 64:
            raise ValueError("Batch limit must be between 1 and 64")
        binding = self.get_run(room_id, player_id)
        if binding is None:
            raise ValueError("Room member has no linked run")
        return [decode_record(row) for row in self._fact_rows(binding, after, limit)]

    def publish_view(self, room_id, player_id, view):
        """Replace a player's view once its supporting event cursor is committed."""
        position, sequence, body = view_record(view)
        source_id = _identifier(view["source_id"], "Source ID")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            binding = self.get_run(room_id, player_id)
            if binding is None or binding.source_id != source_id:
                raise ValueError("View does not match the room run")
            if position != binding.last_position:
                raise ViewConflict("View does not match the acknowledged cursor")
            key = (binding.room_id, binding.player_id)
            previous = self.db.execute("SELECT position,snapshot_sequence,received_at,body FROM room_views "
                                       "WHERE room_id=? AND player_id=?", key).fetchone()
            if previous is not None:
                if (position, sequence) == previous[:2]:
                    if body != previous[3]:
                        body = merge_box_levels(previous[3], body)
                        if body != previous[3]:
                            self.db.execute("UPDATE room_views SET body=? WHERE room_id=? AND player_id=?",
                                            (body, *key))
                    return previous[2]
                if (position, sequence) < previous[:2]:
                    raise ViewConflict("View does not advance the observation revision")
            received_at = _utc_now()
            self.db.execute("""INSERT INTO room_views VALUES (?,?,?,?,?,?)
                               ON CONFLICT(room_id,player_id) DO UPDATE SET position=excluded.position,
                               snapshot_sequence=excluded.snapshot_sequence,received_at=excluded.received_at,
                               body=excluded.body""", (*key, position, sequence, received_at, body))
            return received_at

    def get_view(self, room_id, player_id, *, include_releases=False):
        room_id = _identifier(room_id, "Room ID")
        player_id = _identifier(player_id, "Player ID")
        row = self.db.execute("SELECT received_at,body FROM room_views WHERE room_id=? AND player_id=?",
                              (room_id, player_id)).fetchone()
        if row is None:
            return None
        observation = json.loads(row[1])
        result = {"received_at": row[0], "observation": observation}
        if include_releases:
            rows = self.db.execute(f"""SELECT position,session_id,sequence,event_index,body
                FROM room_facts INDEXED BY idx_room_releases
                WHERE room_id=? AND player_id=? AND position<=? AND {RELEASE_KIND}
                ORDER BY position DESC LIMIT 21
            """, (room_id, player_id, observation["position"])).fetchall()
            result["releases"] = {"items": [decode_record(row) for row in rows[:20]], "has_more": len(rows) > 20}
        return result
