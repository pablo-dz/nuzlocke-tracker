"""Nuzlocke Tracker - Persistent local TCP receiver."""

import argparse
import json
import socket

from contextlib import closing
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from catalog import GameCatalog
from events import PartyEventDetector
from storage import TrackerStorage


HOST = "127.0.0.1"
PORT = 8765
MAX_MESSAGE_SIZE = 65536

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / ".local" / "tracker.sqlite3"


@lru_cache(maxsize=None)
def get_catalog(game_code):
    """Load and cache a game-specific catalog."""

    return GameCatalog(game_code)


def process_snapshot(message):
    """Display the current Pokemon party."""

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

        species = catalog.species_name(
            pokemon["species"]
        )

        ability = catalog.pokemon_ability(
            pokemon["species"],
            pokemon["ability_slot"]
        )

        item = catalog.item_name(
            pokemon["held_item"]
        )

        location = catalog.location_name(
            pokemon["met_location"]
        )

        moves = [
            catalog.move_name(move)
            for move in pokemon["moves"]
            if move != 0
        ]

        print(
            f"Slot {pokemon['slot']} | "
            f"{species} | "
            f"Lv. {pokemon['level']} | "
            f"HP: {pokemon['hp']}/{pokemon['max_hp']}"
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
    """Process snapshots and selectively persist events."""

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

    if (
        detector.last_sequence is not None
        and sequence <= detector.last_sequence
    ):
        print("[WARNING] Duplicate or outdated snapshot")
        return

    # Evaluate events without changing the live detector.

    candidate = deepcopy(detector)

    events = candidate.observe(message)

    # Persist current state and selected events.

    saved_events = storage.record(
        session_id,
        message,
        events
    )

    # Update detector only after successful persistence.

    detector.previous = candidate.previous
    detector.last_sequence = candidate.last_sequence

    process_snapshot(message)

    for event in events:

        print(
            f"[EVENT] {event['type']} | "
            f"{json.dumps(event, sort_keys=True)}",
            flush=True
        )

    print(
        f"[DB] State updated | "
        f"Detected: {len(events)} | "
        f"Persisted: {saved_events}",
        flush=True
    )


def handle_connection(connection, storage):
    """Process an individual emulator session."""

    detector = PartyEventDetector()
    session_id = storage.start_session()

    print(f"[SESSION] Started: {session_id}")

    try:

        with connection.makefile("rb") as stream:

            while True:

                line = stream.readline(
                    MAX_MESSAGE_SIZE + 1
                )

                if not line:
                    break

                if len(line) > MAX_MESSAGE_SIZE:
                    print("[ERROR] Message too large")
                    break

                if not line.endswith(b"\n"):
                    print("[WARNING] Incomplete message")
                    break

                try:

                    message = json.loads(line)

                    process_message(
                        message,
                        detector,
                        storage,
                        session_id
                    )

                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    AttributeError
                ) as error:

                    print(
                        f"[ERROR] Invalid message: {error}"
                    )

    finally:

        storage.end_session(session_id)

        print(f"[SESSION] Ended: {session_id}")


def main():
    """Start the persistent local tracker."""

    parser = argparse.ArgumentParser(
        description="Nuzlocke Tracker"
    )

    parser.add_argument(
        "--run",
        required=True,
        help="Local run identifier"
    )

    args = parser.parse_args()

    storage = TrackerStorage(
        DATABASE_PATH,
        run_id=args.run,
        game_code="BPEE"
    )

    with closing(storage):

        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        ) as server:

            server.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1
            )

            server.bind((HOST, PORT))
            server.listen(1)

            print("[INFO] Nuzlocke Tracker started")
            print(f"[INFO] Run: {storage.run_id}")
            print(f"[INFO] Database: {DATABASE_PATH}")
            print(f"[INFO] Listening on {HOST}:{PORT}")
            print("[INFO] Waiting for mGBA...")

            while True:

                connection, address = server.accept()

                with connection:

                    print(
                        f"[INFO] Emulator connected: {address}"
                    )

                    try:

                        handle_connection(
                            connection,
                            storage
                        )

                    except OSError as error:

                        print(
                            f"[ERROR] Connection error: {error}"
                        )

                print("[INFO] Emulator disconnected")
                print("[INFO] Waiting for mGBA...")


if __name__ == "__main__":

    try:
        main()

    except KeyboardInterrupt:
        print("\n[INFO] Tracker stopped")