"""Nuzlocke Tracker - Local TCP receiver."""

import json
import socket
from datetime import datetime
from functools import lru_cache

from events import PartyEventDetector
from catalog import GameCatalog


HOST = "127.0.0.1"
PORT = 8765
MAX_MESSAGE_SIZE = 65536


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


def process_message(message, detector):
    """Process incoming game messages."""

    if message.get("schema_version") != 1:
        print("[WARNING] Unsupported schema version")
        return

    if message.get("type") != "party_snapshot":
        print("[WARNING] Unknown message type")
        return

    process_snapshot(message)

    events = detector.observe(message)

    for event in events:

        print(
            f"[EVENT] {event['type']} | "
            f"{json.dumps(event, sort_keys=True)}",
            flush=True
        )


def handle_connection(connection):
    """Read newline-delimited JSON from the TCP stream."""

    detector = PartyEventDetector()

    with connection.makefile("rb") as stream:

        while True:

            line = stream.readline(MAX_MESSAGE_SIZE + 1)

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
                process_message(message, detector)

            except (
                ValueError,
                KeyError,
                TypeError,
                AttributeError
            ) as error:

                print(f"[ERROR] Invalid message: {error}")


def main():
    """Start the local TCP receiver."""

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
        print(f"[INFO] Listening on {HOST}:{PORT}")
        print("[INFO] Waiting for mGBA...")

        while True:

            connection, address = server.accept()

            with connection:

                print(
                    f"[INFO] Emulator connected: {address}"
                )

                try:

                    handle_connection(connection)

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