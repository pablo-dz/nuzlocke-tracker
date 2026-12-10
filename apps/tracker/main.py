"""Nuzlocke Tracker - Persistent party and inventory TCP receiver."""

import argparse
import json
import socket

from contextlib import closing
from copy import copy, deepcopy
import sqlite3
from datetime import datetime
from functools import lru_cache
from pathlib import Path

if __package__:
    from .events import PartyEventDetector
    from .game_context import validate_context
    from .inventory_events import InventoryEventDetector
    from .storage import TrackerStorage
else:
    from events import PartyEventDetector
    from game_context import validate_context
    from inventory_events import InventoryEventDetector
    from storage import TrackerStorage

HOST = "127.0.0.1"
PORT = 8765
INVENTORY_PORT = 8766
MAX_MESSAGE_SIZE = 65536
MAX_INVENTORY_MESSAGE_SIZE = 512 * 1024
MAX_CONTEXT_MESSAGE_SIZE = 4096

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / ".local" / "tracker.sqlite3"


@lru_cache(maxsize=None)
def get_catalog(game_code):
    """Load and cache a game-specific catalog."""
    if __package__:
        from .catalog import GameCatalog
    else:
        from catalog import GameCatalog
    return GameCatalog(game_code)


def process_snapshot(message):
    """Display the current Pokemon party (protocol v1)."""
    catalog = get_catalog(message["game_code"])
    timestamp = datetime.now().strftime("%H:%M:%S")
    sequence = message["sequence"]
    party = message["party"]

    print()
    print(f"[{timestamp}] Snapshot #{sequence}")
    print(f"Game: {catalog.metadata['game']}")
    print(f"Party size: {len(party)}")
    print("-" * 60)

    for pokemon in party:
        species = catalog.species_name(pokemon["species"])
        ability = catalog.pokemon_ability(pokemon["species"], pokemon["ability_slot"])
        item = catalog.item_name(pokemon["held_item"])
        location = catalog.location_name(pokemon["met_location"])
        moves = [catalog.move_name(move) for move in pokemon["moves"] if move != 0]
        print(
            f"Slot {pokemon['slot']} | {species} | "
            f"Lv. {pokemon['level']} | HP: {pokemon['hp']}/{pokemon['max_hp']}"
        )
        print(f"  Nature: {pokemon['nature']}")
        print(f"  Ability: {ability}")
        print(f"  Item: {item}")
        print(f"  Met location: {location}")
        print(f"  PID: {pokemon['pid']:08X}")
        print(f"  Moves: {', '.join(moves)}")
        print()

    print("-" * 60, flush=True)


def process_message(message, detector, storage, session_id):
    """Process protocol v1 and selectively persist events."""
    if message.get("schema_version") != 1:
        print("[WARNING] Unsupported schema version")
        return
    if message.get("type") != "party_snapshot":
        print("[WARNING] Unknown message type")
        return
    if message.get("game_code") != storage.game_code:
        print("[WARNING] Unexpected game code")
        return

    sequence = message["sequence"]
    if type(sequence) is not int or sequence < 1:
        raise ValueError("Invalid sequence")
    if detector.last_sequence is not None and sequence <= detector.last_sequence:
        print("[WARNING] Duplicate or outdated snapshot")
        return

    candidate = deepcopy(detector)
    events = candidate.observe(message)
    saved_events = storage.record(session_id, message, events)
    # Commit detector state only after the database transaction succeeds.
    detector.previous = candidate.previous
    detector.last_sequence = candidate.last_sequence

    process_snapshot(message)
    for event in events:
        print(f"[EVENT] {event['type']} | {json.dumps(event, sort_keys=True)}", flush=True)
    print(f"[DB] State updated | Detected: {len(events)} | Persisted: {saved_events}", flush=True)


def read_messages(connection, limit):
    """Read newline-delimited JSON, bounded by the selected protocol limit."""
    with connection.makefile("rb") as stream:
        while True:
            line = stream.readline(limit + 1)
            if not line:
                break
            if len(line) > limit:
                print("[ERROR] Message too large", flush=True)
                break
            if not line.endswith(b"\n"):
                print("[WARNING] Incomplete message", flush=True)
                break
            try:
                message = json.loads(line)
                if not isinstance(message, dict):
                    raise ValueError("Message must be a JSON object")
            except (ValueError, UnicodeError, RecursionError) as error:
                print(f"[ERROR] Invalid message: {error}", flush=True)
                continue
            yield message, len(line)


def handle_connection(connection, storage):
    """Process one persistent protocol v1 emulator session."""
    detector = PartyEventDetector()
    session_id = storage.start_session()
    print(f"[SESSION] Started: {session_id}")
    try:
        for message, _ in read_messages(connection, MAX_MESSAGE_SIZE):
            try:
                process_message(message, detector, storage, session_id)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                print(f"[ERROR] Invalid message: {error}", flush=True)
    finally:
        storage.end_session(session_id)
        print(f"[SESSION] Ended: {session_id}")


def handle_inventory_connection(connection, storage=None):
    """Process inventory v2 and optional context v3 on one connection."""
    detector = InventoryEventDetector(storage.get_known_locations() if storage else None)
    session_id = storage.start_session() if storage else None
    total_bytes = 0
    received = 0
    accepted = 0
    context_sequence = 0
    context_count = 0
    context_bytes = 0
    context_seen = False
    current_context = None
    end_reason = "transport_closed"
    end_details = {}
    if storage:
        print(f"[INVENTORY] Persistent session started: {session_id}", flush=True)
    else:
        print("[INVENTORY] Diagnostic session started (no persistence)", flush=True)
    try:
        for message, size in read_messages(connection, MAX_INVENTORY_MESSAGE_SIZE):
            received += 1
            total_bytes += size
            if message.get("type") == "game_context":
                context_seen = True
                context_count += 1
                context_bytes += size
                try:
                    if size > MAX_CONTEXT_MESSAGE_SIZE:
                        raise ValueError("Context message too large")
                    sequence, kind, data, identity = validate_context(message, detector.previous)
                    if sequence != context_sequence + 1:
                        end_reason = "context_sequence_gap"
                        end_details["received"] = sequence
                        raise ValueError(f"Expected context sequence {context_sequence + 1}, got {sequence}")
                    if context_sequence == 0 and storage:
                        storage.record_context_event(session_id, 0, "context_started", {})
                    if kind == "context_state":
                        current_context = data
                    else:
                        if storage:
                            storage.record_context_event(session_id, sequence, kind, data, identity)
                        if kind in ("observation_interrupted", "inventory_invalid"):
                            detector.previous = None
                        if kind == "observation_interrupted":
                            current_context = None
                    context_sequence = sequence
                    print(f"[CONTEXT] {kind} | {json.dumps(data, sort_keys=True)}", flush=True)
                except (ValueError, KeyError, TypeError) as error:
                    if end_reason == "transport_closed":
                        end_reason = "invalid_context"
                    print(f"[ERROR] Invalid context: {error}", flush=True)
                    break
                except sqlite3.Error as error:
                    end_reason = "database_error"
                    print(f"[ERROR] Database write failed: {error}", flush=True)
                    break
                continue

            old_sequence = detector.last_sequence
            candidate = copy(detector)
            try:
                events = candidate.observe(message)
                if candidate.last_sequence == old_sequence:
                    print("[WARNING] Duplicate or outdated snapshot", flush=True)
                    continue
                saved = storage.record(session_id, message, events) if storage else None
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                print(f"[ERROR] Invalid inventory: {error}", flush=True)
                if context_seen:
                    end_reason = "invalid_inventory_message"
                    break
                continue
            except sqlite3.Error as error:
                end_reason = "database_error"
                # Fail closed on I/O errors; do not silently lose critical events.
                print(f"[ERROR] Database write failed: {error}", flush=True)
                break
            detector = candidate
            accepted += 1
            party_count = len(message["party"])
            pc_count = len(message["storage"])
            print(f"[INVENTORY] Snapshot #{detector.last_sequence} | "
                  f"Party: {party_count} | PC: {pc_count} | "
                  f"Observed: {party_count + pc_count} | Known: {len(detector.known)} | "
                  f"Bytes: {size} | Total JSON bytes: {total_bytes}", flush=True)
            for event in events:
                print(f"[EVENT] {event['type']} | {json.dumps(event, sort_keys=True)}", flush=True)
            if storage:
                print(f"[DB] State updated | Detected: {len(events)} | Persisted: {saved}", flush=True)
    finally:
        context_end = None
        if context_seen:
            if current_context:
                end_details["last_context_frame"] = current_context["frame"]
                if current_context["active"]:
                    end_details["first_frame"] = current_context["first_frame"]
            context_end = (context_sequence + 1, dict(end_details, reason=end_reason))
            print(f"[CONTEXT] observation_interrupted | {end_reason}", flush=True)
            print(f"[CONTEXT] JSON messages: {context_count} | JSON bytes: {context_bytes}", flush=True)
        if storage:
            try:
                storage.end_session(session_id, context_end)
            except sqlite3.Error as error:
                print(f"[ERROR] Could not close database session: {error}", flush=True)
        print(f"[INVENTORY] Session ended | JSON messages: {received} | "
              f"Accepted: {accepted} | JSON bytes: {total_bytes}", flush=True)


def serve(port, handler):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((HOST, port))
        server.listen(1)
        print(f"[INFO] Listening on {HOST}:{port}", flush=True)
        print("[INFO] Waiting for mGBA...", flush=True)
        while True:
            connection, address = server.accept()
            with connection:
                print(f"[INFO] Emulator connected: {address}", flush=True)
                try:
                    handler(connection)
                except OSError as error:
                    print(f"[ERROR] Connection error: {error}", flush=True)
            print("[INFO] Emulator disconnected", flush=True)
            print("[INFO] Waiting for mGBA...", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Nuzlocke Tracker")
    parser.add_argument("--mode", choices=("party", "inventory"), default="party")
    parser.add_argument("--run", help="Local run identifier (required for party mode; enables inventory persistence)")
    args = parser.parse_args()

    if args.mode == "inventory":
        if args.run is None:
            print("[INFO] Nuzlocke Tracker - inventory diagnostic mode", flush=True)
            serve(INVENTORY_PORT, handle_inventory_connection)
            return
        if not args.run.strip():
            parser.error("--run must not be empty")
        with closing(TrackerStorage(DATABASE_PATH, args.run, "BPEE")) as storage:
            print("[INFO] Nuzlocke Tracker - persistent inventory mode", flush=True)
            print(f"[INFO] Run: {storage.run_id}", flush=True)
            print(f"[INFO] Database: {DATABASE_PATH}", flush=True)
            serve(INVENTORY_PORT, lambda connection: handle_inventory_connection(connection, storage))
        return

    if not args.run:
        parser.error("--run is required in party mode")
    storage = TrackerStorage(DATABASE_PATH, run_id=args.run, game_code="BPEE")
    with closing(storage):
        print("[INFO] Nuzlocke Tracker started")
        print(f"[INFO] Run: {storage.run_id}")
        print(f"[INFO] Database: {DATABASE_PATH}")
        serve(PORT, lambda connection: handle_connection(connection, storage))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[INFO] Tracker stopped")
