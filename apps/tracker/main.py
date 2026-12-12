"""Nuzlocke Tracker - Persistent party and inventory TCP receiver."""

import argparse
import json
import os
import socket

from contextlib import closing, nullcontext
from copy import copy, deepcopy
import sqlite3
from datetime import datetime
from pathlib import Path

if __package__:
    from .catalog import get_catalog
    from .capture_zones import load_capture_zones
    from .events import PartyEventDetector
    from .game_context import progress_event, validate_context
    from .inventory_events import InventoryEventDetector
    from .level_caps import LevelCapObserver, load_level_caps
    from .room_client import DEFAULT_ROOM_URL, RoomClient, background_sync
    from .room_sync import enroll_run
    from .rule_review import report_rule_review
    from .storage import TrackerStorage
else:
    from catalog import get_catalog
    from capture_zones import load_capture_zones
    from events import PartyEventDetector
    from game_context import progress_event, validate_context
    from inventory_events import InventoryEventDetector
    from level_caps import LevelCapObserver, load_level_caps
    from room_client import DEFAULT_ROOM_URL, RoomClient, background_sync
    from room_sync import enroll_run
    from rule_review import report_rule_review
    from storage import TrackerStorage

HOST = "127.0.0.1"
PORT = 8765
INVENTORY_PORT = 8766
MAX_MESSAGE_SIZE = 65536
MAX_INVENTORY_MESSAGE_SIZE = 512 * 1024
MAX_CONTEXT_MESSAGE_SIZE = 4096

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATABASE_PATH = PROJECT_ROOT / ".local" / "tracker.sqlite3"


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
    cap_stages = storage.get_level_cap_stages() if storage else {}
    level_caps = LevelCapObserver(cap_stages) if cap_stages else None
    total_bytes = 0
    received = 0
    accepted = 0
    context_sequence = 0
    context_count = 0
    context_bytes = 0
    context_seen = False
    current_context = None
    unfinished_encounter = None
    previous_progress = None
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
                        if data["active"]:
                            unfinished_encounter = data
                        if "progress" in data:
                            progress = data["progress"]
                            observation = progress_event(previous_progress, progress, data["frame"])
                            if storage and observation:
                                if level_caps:
                                    level_caps.set_progress(progress, sequence)
                                storage.record_context_event(session_id, sequence, *observation)
                            previous_progress = None if progress is False else progress
                    else:
                        if storage:
                            report_capture_opportunity(storage.record_context_event(
                                session_id, sequence, kind, data, identity))
                        if kind in ("observation_interrupted", "inventory_invalid"):
                            detector.previous = None
                            if level_caps:
                                level_caps.discard_inventory()
                        if kind == "observation_interrupted":
                            current_context = None
                            unfinished_encounter = None
                            previous_progress = None
                            if level_caps:
                                level_caps.set_progress(None, None)
                        if (kind == "encounter_result" and unfinished_encounter
                                and data["battle"]["first_frame"] == unfinished_encounter["first_frame"]):
                            unfinished_encounter = None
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
                findings = level_caps.assess(candidate.previous, candidate.last_sequence, events) if level_caps else []
                saved = storage.record(session_id, message, events, level_findings=findings) if storage else None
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
            report_level_caps(findings)
            accepted += 1
            party_count = len(message["party"])
            pc_count = len(message["storage"])
            print(f"[INVENTORY] Snapshot #{detector.last_sequence} | "
                  f"Party: {party_count} | PC: {pc_count} | "
                  f"Observed: {party_count + pc_count} | Known: {len(detector.known)} | "
                  f"Bytes: {size} | Total JSON bytes: {total_bytes}", flush=True)
            for event in events:
                print(f"[EVENT] {event['type']} | {json.dumps(event, sort_keys=True)}", flush=True)
                if storage and event["type"] == "POKEMON_FAINTED":
                    identity = event["pokemon_id"]
                    death = storage.get_permadeath(identity)
                    if death and death["session_id"] == session_id and death["sequence"] == detector.last_sequence:
                        print(f"[RULE] PERMADEATH | {identity} | Faint event: {death['event_id']}", flush=True)
            if storage:
                print(f"[DB] State updated | Detected: {len(events)} | Persisted: {saved}", flush=True)
    finally:
        context_end = None
        if context_seen:
            if current_context:
                end_details["last_context_frame"] = current_context["frame"]
                if current_context["active"]:
                    end_details["first_frame"] = current_context["first_frame"]
            if unfinished_encounter and "map_id" in unfinished_encounter["encounter"]:
                end_details.update(encounter=unfinished_encounter["encounter"],
                                   first_frame=unfinished_encounter["first_frame"],
                                   last_frame=unfinished_encounter["frame"],
                                   partial=unfinished_encounter["partial"])
            context_end = (context_sequence + 1, dict(end_details, reason=end_reason))
            print(f"[CONTEXT] observation_interrupted | {end_reason}", flush=True)
            print(f"[CONTEXT] JSON messages: {context_count} | JSON bytes: {context_bytes}", flush=True)
        if storage:
            try:
                report_capture_opportunity(storage.end_session(session_id, context_end))
            except sqlite3.Error as error:
                print(f"[ERROR] Could not close database session: {error}", flush=True)
        print(f"[INVENTORY] Session ended | JSON messages: {received} | "
              f"Accepted: {accepted} | JSON bytes: {total_bytes}", flush=True)


def report_capture_opportunity(opportunity):
    if opportunity:
        kind, zone, status = opportunity
        print(f"[RULE] CAPTURE {kind.upper()} | {zone} | {status}", flush=True)


def report_level_caps(findings):
    for finding in findings:
        print(f"[RULE] LEVEL CAP {finding.status.upper()} | {finding.pokemon_id} | "
              f"Level {finding.level}, cap {finding.cap}", flush=True)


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


def report_local_run(storage):
    summary = storage.get_run_summary()
    if summary["last_snapshot_at"] is None:
        print("[INFO] No snapshot recorded yet", flush=True)
    else:
        print(f"[INFO] Last stored snapshot: #{summary['last_sequence']} "
              f"at {summary['last_snapshot_at']}", flush=True)
    print(f"[INFO] Stored rules | Permadeath: {summary['permadeath']} | "
          f"Capture zones: {summary['capture_zones']} | Shiny bonus: {summary['shiny_bonus']} | "
          f"Dupes clause: {summary['dupes_clause']} | Level cap stages: {summary['level_cap_stages']}", flush=True)
    print("[INFO] Awaiting a fresh inventory snapshot from mGBA", flush=True)


def format_location(location):
    if location["type"] == "party":
        return f"party slot {location['slot']}"
    return f"box {location['box']}, slot {location['slot']}"


def report_saved_observations(storage):
    checkpoint, inventory, progress = storage.get_saved_observations()
    releases = storage.get_recent_releases()
    catalog = get_catalog(storage.game_code) if checkpoint or releases else None
    print(f"Run: {storage.run_id} ({storage.game_code}) | Saved observations")
    if checkpoint is None:
        print("Inventory: no snapshot recorded yet")
    else:
        print(f"Last stored snapshot: #{checkpoint['sequence']} at {checkpoint['observed_at']} (receiver time)")
        groups = {"party": [], "box": [], "unknown": []}
        for entry in inventory:
            groups[entry["location"]["type"]].append(entry)
        groups["party"].sort(key=lambda entry: entry["location"]["slot"])
        groups["box"].sort(key=lambda entry: (entry["location"]["box"], entry["location"]["slot"]))
        for kind, title in (("party", "Party"), ("box", "PC"), ("unknown", "Not observed in last snapshot")):
            if kind == "box" and checkpoint["protocol"] == 1:
                print("PC: not sampled by this snapshot")
                continue
            print(f"{title} ({len(groups[kind])})")
            for entry in groups[kind]:
                pokemon = entry["pokemon"]
                name = catalog.species_name(pokemon["species"])
                if pokemon.get("is_egg"):
                    name = f"Egg ({name})"
                level = pokemon.get("level")
                if kind == "box" and not pokemon.get("is_egg"):
                    level = catalog.boxed_level(pokemon["species"], pokemon.get("experience"))
                detail = f" | Level {level}" if level is not None else ""
                last_location = format_location(entry["last_known_location"])
                where = f"last known {last_location}" if kind == "unknown" else last_location
                print(f"  {where} | {name} [{entry['pokemon_id']}]{detail} | Seen: {entry['last_seen_at']}")
    if progress is None:
        print("Progress: no observation recorded yet")
    else:
        badges = progress["badge_mask"]
        league = "yes" if progress["league_cleared"] else "no"
        print(f"Saved progress at {progress['observed_at']} (receiver time) | "
              f"Badges: {badges.bit_count()}/8 (mask {badges:#04x}) | League cleared: {league}")
    if releases:
        print("Recent release observations (up to 20)")
        for release in releases:
            source = release["source"]
            where = "PC cursor" if source["type"] == "cursor" else format_location(source)
            name = catalog.species_name(release["species"])
            print(f"  {where} | {name} [{release['pokemon_id']}] | "
                  f"Frames {release['prompt_frame']} -> {release['frame']} | "
                  f"Session {release['session_id']} #{release['sequence']} | {release['observed_at']}")


def main():
    parser = argparse.ArgumentParser(description="Nuzlocke Tracker")
    parser.add_argument("--mode", choices=("party", "inventory"),
                        help="Receiver protocol (defaults to party for the legacy entry point)")
    run_action = parser.add_mutually_exclusive_group()
    run_action.add_argument("--run", help="Open or create a run using the selected receiver protocol")
    run_action.add_argument("--start", metavar="RUN", help="Create a new run and start the inventory receiver")
    run_action.add_argument("--resume", metavar="RUN", help="Resume a saved run with its stored rules")
    run_action.add_argument("--list-runs", action="store_true", help="List saved runs and last stored observations")
    run_action.add_argument("--inspect", metavar="RUN", help="Show saved inventory, progress and release observations")
    run_action.add_argument("--review", metavar="RUN", help="Show saved rule findings and their evidence")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH, metavar="FILE",
                        help="SQLite file for persistent runs")
    parser.add_argument("--permadeath", action="store_true",
                        help="Permanently enable the faint rule from now on for a persistent inventory run")
    parser.add_argument("--capture-zones", type=Path, metavar="FILE",
                        help="Configure capture zones for a persistent inventory run from a JSON file")
    parser.add_argument("--level-caps", type=Path, metavar="FILE",
                        help="Configure stage level caps for a persistent inventory run from a JSON file")
    parser.add_argument("--room", metavar="UUID", help="Sync a new or resumed inventory run to a room")
    parser.add_argument("--room-url", metavar="URL", help=f"Room service URL (default: {DEFAULT_ROOM_URL})")
    parser.add_argument("--room-ca", type=Path, metavar="PEM", help="Trust a private CA for this room's HTTPS endpoint")
    args = parser.parse_args()
    has_rule_options = args.permadeath or args.capture_zones is not None or args.level_caps is not None
    room_client = None
    if args.room is not None:
        if args.start is None and args.resume is None:
            parser.error("--room requires --start or --resume")
        try:
            room_client = RoomClient(args.room_url or DEFAULT_ROOM_URL, args.room, os.getenv("NUZLOCKE_ROOM_TOKEN"),
                                     cafile=args.room_ca)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    elif args.room_url is not None:
        parser.error("--room-url requires --room")
    elif args.room_ca is not None:
        parser.error("--room-ca requires --room")
    if args.inspect is not None or args.review is not None:
        action, run_id, report = (("inspect", args.inspect, report_saved_observations) if args.inspect is not None
                                  else ("review", args.review, report_rule_review))
        if args.mode is not None or has_rule_options:
            parser.error(f"--{action} only accepts a run identifier and an optional database path")
        if not run_id.strip():
            parser.error("Run identifier must not be empty")
        try:
            with closing(TrackerStorage(args.database, run_id, "BPEE", run_mode="inspect")) as storage:
                report(storage)
        except (OSError, sqlite3.Error, ValueError) as error:
            parser.error(f"Could not {action} run: {error}")
        return
    if args.list_runs:
        if args.mode is not None or has_rule_options:
            parser.error("--list-runs only accepts a database path")
        try:
            runs = TrackerStorage.list_runs(args.database)
        except (OSError, sqlite3.Error) as error:
            parser.error(f"Could not list runs: {error}")
        if not runs:
            print("[INFO] No saved runs")
        for run in runs:
            last_snapshot = run["last_snapshot_at"] or "not yet recorded"
            print(f"{run['run_id']} | {run['game_code']} | Created: {run['created_at']} | "
                  f"Last snapshot: {last_snapshot}")
        return

    run_mode = "open_or_create"
    run_id = args.run
    if args.start is not None or args.resume is not None:
        if args.mode == "party":
            parser.error("--start and --resume use the inventory receiver")
        run_mode, run_id = ("start", args.start) if args.start is not None else ("resume", args.resume)
        args.mode = "inventory"
    mode = args.mode or "party"
    if run_id is not None and not run_id.strip():
        parser.error("Run identifier must not be empty")
    if args.resume is not None and has_rule_options:
        parser.error("--resume uses the stored rule configuration")
    if has_rule_options and (mode != "inventory" or run_id is None):
        parser.error("Rule options require --start or --mode inventory with --run")
    capture_zones = None
    if args.capture_zones is not None:
        try:
            capture_zones = load_capture_zones(args.capture_zones, "BPEE")
        except (OSError, ValueError) as error:
            parser.error(f"Invalid capture zones: {error}")
    cap_stages = None
    if args.level_caps is not None:
        try:
            cap_stages = load_level_caps(args.level_caps, "BPEE")
        except (OSError, ValueError) as error:
            parser.error(f"Invalid level caps: {error}")

    if mode == "inventory":
        if run_id is None:
            print("[INFO] Nuzlocke Tracker - inventory diagnostic mode", flush=True)
            serve(INVENTORY_PORT, handle_inventory_connection)
            return
        rules = dict(capture_zones=capture_zones, permadeath=args.permadeath, level_caps=cap_stages)
        try:
            storage = TrackerStorage(args.database, run_id, "BPEE", run_mode=run_mode,
                                     initial_rules=rules if run_mode == "start" else None)
        except (OSError, sqlite3.Error, ValueError) as error:
            parser.error(str(error))
        with closing(storage):
            sync = nullcontext()
            try:
                if run_mode == "open_or_create":
                    storage.configure_rules(**rules)
                if room_client is not None:
                    source_id = enroll_run(storage)
                    sync = background_sync(args.database, run_id, storage.game_code, source_id, room_client)
            except (ValueError, sqlite3.Error) as error:
                parser.error(str(error))
            if capture_zones is not None:
                print("[RULE] Capture zones enabled for this run", flush=True)
            if args.permadeath:
                print("[RULE] Permadeath enabled for this run", flush=True)
            if cap_stages is not None:
                print("[RULE] Level caps enabled for this run", flush=True)
            print("[INFO] Nuzlocke Tracker - persistent inventory mode", flush=True)
            print(f"[INFO] Run: {storage.run_id}", flush=True)
            print(f"[INFO] Database: {args.database}", flush=True)
            if run_mode != "open_or_create":
                report_local_run(storage)
            with sync:
                serve(INVENTORY_PORT, lambda connection: handle_inventory_connection(connection, storage))
        return

    if not run_id:
        parser.error("--run is required in party mode")
    storage = TrackerStorage(args.database, run_id=run_id, game_code="BPEE")
    with closing(storage):
        print("[INFO] Nuzlocke Tracker started")
        print(f"[INFO] Run: {storage.run_id}")
        print(f"[INFO] Database: {args.database}")
        serve(PORT, lambda connection: handle_connection(connection, storage))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[INFO] Tracker stopped")
