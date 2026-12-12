"""Receive a headless mGBA replay on the bridge's loopback port and verify a temporary database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from http.client import HTTPConnection, HTTPSConnection
import json
import socket
import ssl
import subprocess
import sys

from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.tracker.main import HOST, handle_inventory_connection
from apps.tracker.capture_zones import parse_capture_zones
from apps.tracker.catalog import get_catalog
from apps.tracker.room_client import RoomClient, background_sync
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.room_view import read_room_view
from apps.tracker.storage import TrackerStorage
from apps.rooms.server import RoomHTTPServer
from apps.rooms.storage import RoomStore


EXPECTED = {
    "oldale-petalburg": None,
    "petalburg-wally": None,
    "petalburg-woods": None,
    "oldale-roxanne": None,
    "oldale-roxanne-resume": None,
    "wild-capture": ("confirmed", "party"),
    "wild-capture-shiny-bonus": ("confirmed", "party"),
    "wild-capture-retry": ("confirmed", "party"),
    "wild-capture-to-pc": ("confirmed", "box"),
    "wild-capture-alternate-ot": ("unresolved", "invalid_inventory"),
    "trainer-victory": ("not_capture", None),
    "wild-defeat": ("not_capture", None),
    "wild-escape": ("not_capture", None),
    "wild-escape-then-capture": ("confirmed", "party"),
    "wild-escape-midbattle": ("not_capture", None),
    "wild-capture-rewind": ("confirmed", "party"),
    "wild-capture-resume": ("confirmed", "party"),
    "wild-duplicate-capture": ("confirmed", "party"),
    "wild-duplicate-rewind": ("confirmed", "party"),
    "battle-interruptions": None,
    "badge-progress": None,
    "pc-transfer": None,
    "pc-box-move": None,
    "pc-release": None,
    "pc-release-cancel": None,
    "pc-release-held": None,
    "pc-release-blocked": None,
    "pc-release-party": None,
    "pc-release-party-gap-before": None,
    "pc-release-party-gap-after": None,
    "pc-release-party-savestate": None,
    "pc-release-party-legacy": None,
    "pc-release-party-rewind": None,
    "pc-release-party-resume": None,
    "badge-progression": None,
    "roxanne-gym": ("not_capture", None),
    "level-cap-crossing": ("not_capture", None),
    "level-cap-review": ("not_capture", None),
    "natural-level-crossing": ("not_capture", None),
    "rules-progression": ("not_capture", None),
}

PETALBURG_SCENARIOS = {"oldale-petalburg", "petalburg-wally", "petalburg-woods", "oldale-roxanne"}
WOODS_SCENARIOS = {"petalburg-woods", "oldale-roxanne"}
WOODS_ENCOUNTERS = [(19, "wild"), (0x180B, "wild"), (0x180B, "trainer"), (0x180B, "wild")]

PC_FINAL_LOCATIONS = {
    "pc-transfer": {"type": "party", "slot": 2},
    "pc-box-move": {"type": "box", "box": 2, "slot": 3},
    "pc-release": {"type": "unknown"},
    "pc-release-cancel": {"type": "box", "box": 1, "slot": 1},
    "pc-release-held": {"type": "unknown"},
    "pc-release-blocked": {"type": "box", "box": 1, "slot": 1},
}

PARTY_RELEASE_GAPS = {
    "pc-release-party": [],
    "pc-release-party-gap-before": [210],
    "pc-release-party-gap-after": [60],
    "pc-release-party-savestate": [],
    "pc-release-party-legacy": [],
    "pc-release-party-rewind": [],
    "pc-release-party-resume": [],
}

RELEASE_SOURCES = {
    "pc-release": {"type": "box", "box": 1, "slot": 1},
    "pc-release-held": {"type": "cursor"},
    "pc-release-party": {"type": "party", "slot": 1},
    "pc-release-party-gap-after": {"type": "party", "slot": 1},
    "pc-release-party-rewind": {"type": "party", "slot": 1},
    "pc-release-party-resume": {"type": "party", "slot": 1},
}

EXPECTED_OPPORTUNITIES = {
    "wild-escape": "failed",
    "wild-escape-then-capture": "failed",
    "wild-escape-midbattle": "failed",
    "wild-capture": "captured",
    "wild-capture-shiny-bonus": "unobserved",
    "wild-capture-rewind": "captured",
    "wild-capture-resume": "captured",
    "wild-duplicate-capture": "captured",
    "wild-duplicate-rewind": "captured",
    "wild-capture-to-pc": "captured",
    "wild-capture-alternate-ot": "indeterminate",
    "battle-interruptions": "indeterminate",
}

EXPECTED_DECISIONS = {
    "wild-escape-then-capture": "violation",
    "wild-capture-rewind": "reobserved",
    "wild-capture-resume": "reobserved",
    "wild-duplicate-capture": "violation",
    "wild-duplicate-rewind": "reobserved",
}

RESUME_SCENARIO = "wild-capture-resume"
DUPE_SCENARIOS = {"wild-duplicate-capture", "wild-duplicate-rewind", RESUME_SCENARIO}
SHARED_RULES = {
    "level-cap-crossing": ("level_caps", "inventory_sequence", "POKEMON_LEVEL_CHANGED"),
    "natural-level-crossing": ("level_caps", "inventory_sequence", "POKEMON_LEVEL_CHANGED"),
    "rules-progression": ("level_caps", "inventory_sequence", "POKEMON_LEVEL_CHANGED"),
    "wild-defeat": ("permadeath", "sequence", "POKEMON_FAINTED"),
    "wild-escape-then-capture": ("capture_decisions", "sequence", "encounter_result"),
}


def receive_connection(listener, storage, timeout):
    connection, _ = listener.accept()
    with connection:
        connection.settimeout(timeout)
        handle_inventory_connection(connection, storage)


def configure_petalburg_rules(storage, *, stone_cap=False):
    zones = parse_capture_zones({
        "schema_version": 1, "game_code": "BPEE",
        "zones": [{"id": "route-101", "maps": [16]}, {"id": "route-102", "maps": [17]},
                  {"id": "petalburg", "maps": [0]}, {"id": "route-104", "maps": [19]},
                  {"id": "petalburg-woods", "maps": [0x180B]}],
    }, "BPEE")
    caps = {(0, False): 8}
    if stone_cap:
        caps[(1, False)] = 10
    storage.configure_rules(capture_zones=(zones, True, True), permadeath=True, level_caps=caps)


def receive(listener, database, timeout, scenario):
    if scenario in {RESUME_SCENARIO, "pc-release-party-resume"}:
        receive_with_room_outage(listener, database, timeout, scenario)
        return
    if scenario in {"badge-progression", "oldale-roxanne-resume"}:
        receive_badge_progression(listener, database, timeout, scenario)
        return
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
        if scenario in PETALBURG_SCENARIOS:
            configure_petalburg_rules(storage, stone_cap=scenario == "oldale-roxanne")
        if scenario == "wild-defeat":
            storage.enable_permadeath()
        if scenario in ("level-cap-crossing", "natural-level-crossing"):
            storage.configure_level_caps({(0, False): 8})
        if scenario == "level-cap-review":
            storage.configure_level_caps({(0, False): 7})
        if scenario == "rules-progression":
            storage.configure_level_caps({(0, False): 8, (1, False): 9, (3, False): 10})
        if scenario == "roxanne-gym":
            storage.configure_level_caps({(0, False): 8, (1, False): 10})
        if scenario in EXPECTED_OPPORTUNITIES:
            storage.configure_capture_zones(parse_capture_zones({
                "schema_version": 1, "game_code": "BPEE",
                "zones": [{"id": "route-101", "maps": [16]}],
            }, "BPEE"), shiny_bonus=scenario == "wild-capture-shiny-bonus", dupes_clause=scenario in DUPE_SCENARIOS)
        receive_connection(listener, storage, timeout)


def verify(database, scenario, *, check_room=True):
    if scenario in {"badge-progression", "oldale-roxanne-resume"}:
        # The receiver checks the local and remote history at each replay boundary.
        return
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
        events = [(kind, identity, json.loads(raw)) for kind, identity, raw in storage.db.execute(
            """SELECT e.type,e.pokemon_id,e.payload FROM context_events e
               JOIN sessions s ON e.session_id=s.id ORDER BY s.rowid,e.sequence""")]
        checkpoint = storage.get_checkpoint()
        assert checkpoint and checkpoint["schema_version"] == 2
        assert all(event[0] != "context_state" for event in events)
        releases = storage.get_recent_releases()
        if scenario not in RELEASE_SOURCES:
            assert not releases, releases
        losses = {data["reason"] for kind, _, data in events if kind == "observation_interrupted"}
        assert "transport_closed" in losses, losses
        encounters = [(identity, data) for kind, identity, data in events if kind == "encounter_result"]
        expected = EXPECTED[scenario]
        if scenario == "badge-progress":
            check_badge_progress(storage, events, losses, encounters)
        elif scenario in PETALBURG_SCENARIOS:
            check_petalburg_run(storage, events, losses, encounters, scenario)
        elif scenario in PC_FINAL_LOCATIONS:
            assert not encounters
            assert all(kind != "inventory_invalid" for kind, _, _ in events), events
            identity = check_pc_inventory(storage, PC_FINAL_LOCATIONS[scenario])
        elif scenario in PARTY_RELEASE_GAPS:
            assert not encounters
            assert all(kind != "inventory_invalid" for kind, _, _ in events), events
            gaps = [data["frame"] - data["last_frame"] - 1 for kind, _, data in events
                    if kind == "observation_interrupted" and data["reason"] == "frame_gap"]
            assert gaps == PARTY_RELEASE_GAPS[scenario], events
            if scenario == "pc-release-party-savestate":
                assert losses == {"savestate_loaded", "transport_closed"}, losses
            identity = check_party_release(storage)["pokemon_id"]
        elif expected is None:
            assert not encounters
            assert {"reset", "savestate_loaded", "frame_gap", "frame_rewind",
                    "callback_unavailable"} <= losses, losses
        elif scenario in ("natural-level-crossing", "rules-progression"):
            assert len(encounters) >= 2, encounters
            assert all(identity is None and data["capture_status"] == "not_capture"
                       and data["battle"]["outcome"] == 1 for identity, data in encounters), encounters
        else:
            if scenario in EXPECTED_DECISIONS:
                encounters = check_capture_decision(storage, scenario, encounters, losses)
            (identity, result), = encounters
            status, detail = expected
            assert result["capture_status"] == status, result
            if status == "confirmed":
                assert result["location"]["type"] == detail, result
                assert result["battle"]["encounter"]["map_id"] == 0x0010
                assert identity in {entry["pokemon_id"] for entry in storage.get_inventory()}
            else:
                assert identity is None
                assert result.get("reason") == detail, result
        if scenario == "wild-defeat":
            check_permadeath(storage)
        if scenario in ("level-cap-crossing", "rules-progression", "natural-level-crossing"):
            check_level_cap(storage)
        if scenario == "level-cap-review":
            findings = storage.get_level_cap_findings()
            assert len(findings) == 1, findings
            finding, = findings
            assert (finding["status"], finding["cap"], finding["level"], finding["level_event_id"]) == (
                "review", 7, 8, None), finding
            print("Level cap review verified for an already-overlevel starter", flush=True)
        if scenario == "wild-capture-shiny-bonus":
            decisions = storage.get_capture_decisions()
            assert len(decisions) == 1 and decisions[0]["status"] == "exempt", decisions
            assert decisions[0]["reason"] == "shiny_bonus"
            print("Capture decision verified: exempt", flush=True)
        if scenario in EXPECTED_OPPORTUNITIES:
            (opportunity,) = storage.get_capture_opportunities().values()
            assert opportunity["status"] == EXPECTED_OPPORTUNITIES[scenario], opportunity
            if opportunity["status"] != "unobserved":
                source = storage.db.execute("""SELECT type FROM context_events
                    WHERE session_id=? AND sequence=?""",
                    (opportunity["session_id"], opportunity["sequence"])).fetchone()
                kind = "observation_interrupted" if scenario == "battle-interruptions" else "encounter_result"
                assert source == (kind,), source
            print("Capture opportunity verified:", opportunity["status"], flush=True)
    if scenario in RELEASE_SOURCES:
        expected_count = 2 if scenario in {"pc-release-party-rewind", "pc-release-party-resume"} else 1
        assert len(releases) == expected_count, releases
        for release in releases:
            assert release["pokemon_id"] == identity and release["species"] == 280, releases
            assert release["source"] == RELEASE_SOURCES[scenario], release
            assert "pid" not in release and "ot_id" not in release, release
        evidence = releases[0]
        if scenario == "pc-release-party-gap-after":
            gap, = (data for kind, _, data in events
                    if kind == "observation_interrupted" and data["reason"] == "frame_gap")
            assert evidence["frame"] <= gap["last_frame"], (evidence, gap)
        if expected_count == 2:
            latest, first = releases
            assert (latest["frame"], latest["prompt_frame"]) == (first["frame"], first["prompt_frame"]), releases
            if scenario == "pc-release-party-rewind":
                assert latest["session_id"] == first["session_id"] and first["sequence"] < latest["sequence"]
                first_index, latest_index = [index for index, event in enumerate(events)
                                             if event[0] == "pokemon_released"]
                assert any(kind == "observation_interrupted" and data["reason"] == "frame_rewind"
                           for kind, _, data in events[first_index + 1:latest_index]), events
            else:
                assert latest["session_id"] != first["session_id"] and latest["sequence"] == first["sequence"]
        location = evidence["source"]
        label = ("PC cursor" if location["type"] == "cursor" else
                 f"party slot {location['slot']}" if location["type"] == "party" else
                 f"box {location['box']}, slot {location['slot']}")
        check_cli(database, "--inspect", f"{label} | Torchic [{identity}]", f"Frames {evidence['prompt_frame']}")
        print(f"Reopened SQLite with {len(releases)} release observation(s) from {location['type']}", flush=True)
    if scenario == "wild-capture-to-pc":
        box = result["location"]
        opponent, = result["battle"]["encounter"]["opponents"]
        check_cli(database, "--inspect", f"box {box['box']}, slot {box['slot']} | ",
                  f"[{identity}] | Level {opponent['level']}")
    if scenario == "badge-progress":
        check_cli(database, "--inspect", "Saved progress at ", "Badges: 0/8 (mask 0x00) | League cleared: no")
    if scenario in PETALBURG_SCENARIOS:
        level = 5 if scenario == "oldale-roxanne" else 4
        check_cli(database, "--inspect", "party slot 2 | Poochyena ", f"Level {level}")
        check_cli(database, "--review", "VIOLATION | Level cap", "Level 8 -> 9 crossed cap 8")
    if scenario in WOODS_SCENARIOS:
        check_cli(database, "--review", "EXEMPT | Capture | petalburg-woods", "Family #286 credit:")
    if scenario == "oldale-roxanne":
        check_cli(database, "--inspect", "party slot 1 | Combusken ", "Level ")
        check_cli(database, "--inspect", "Saved progress at ", "Badges: 1/8 (mask 0x01) | League cleared: no")
    if scenario == "pc-transfer":
        check_cli(database, "--inspect", "party slot 2 | Torchic ", f"[{identity}] | Level 8")
    if scenario == "pc-box-move":
        check_cli(database, "--inspect", "box 2, slot 3 | Torchic ", f"[{identity}] | Level 8")
    if scenario in {"pc-release", "pc-release-held"}:
        check_cli(database, "--inspect", "last known box 1, slot 1 | Torchic ", f"[{identity}]")
    if scenario in {"pc-release-cancel", "pc-release-blocked"}:
        check_cli(database, "--inspect", "box 1, slot 1 | Torchic ", f"[{identity}] | Level 8")
    if scenario in PARTY_RELEASE_GAPS:
        check_cli(database, "--inspect", "last known party slot 1 | Torchic ", f"[{identity}]")
    review = {
        "level-cap-crossing": ("VIOLATION | Level cap", "Level 8 -> 9 crossed cap 8 | event #"),
        "level-cap-review": ("REVIEW | Level cap", "Observed at level 8 above cap 7"),
        "battle-interruptions": ("INDETERMINATE | Capture opportunity", "Observation interrupted ("),
        "wild-capture-alternate-ot": ("INDETERMINATE | Capture opportunity", "invalid_inventory"),
        "wild-defeat": ("EXCLUDED | Permadeath", "Faint observed at"),
        "wild-duplicate-capture": ("VIOLATION | Capture", "Family #290 credit: session"),
        "wild-capture-resume": ("REOBSERVED | Capture", "Family #290 credit: session"),
    }
    if scenario in review:
        check_cli(database, "--review", *review[scenario])
    if check_room and (scenario in SHARED_RULES or scenario in PC_FINAL_LOCATIONS or scenario in PARTY_RELEASE_GAPS
                       or scenario in PETALBURG_SCENARIOS or scenario in {"roxanne-gym", "wild-capture-to-pc"}):
        verify_shared_view(database, scenario)
    print(f"TCP + SQLite verified for {scenario} ({len(events)} durable context events)", flush=True)


def read_all_facts(read_page, *, after=0):
    facts = []
    while page := read_page(after):
        assert page[0]["position"] > after, page
        facts.extend(page)
        after = page[-1]["position"]
    return facts


def verify_shared_view(database, scenario):
    room_id, player_id, observer_id = (str(uuid4()) for _ in range(3))
    room_db = database.with_name("rules-room.sqlite3")
    path = f"/v1/rooms/{room_id}"
    with closing(RoomStore(room_db)) as rooms:
        token = rooms.provision_player(player_id)
        observer = rooms.provision_player(observer_id)
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
        source_id = enroll_run(storage)
        journal = read_all_facts(lambda after: read_batch(storage, after)["facts"])
        released = check_party_release(storage) if scenario in PARTY_RELEASE_GAPS else None
        cursor = journal[-1]["position"]
        _, expected_view = read_room_view(storage, cursor, None)
        with room_http_server(room_db) as port:
            room_request(port, token, "POST", "/v1/rooms",
                         {"room_id": room_id, "name": "Rule evidence", "display_name": "Player"})
            room_request(port, token, "POST", f"{path}/members",
                         {"player_id": observer_id, "display_name": "Observer"})
            client = RoomClient(f"http://127.0.0.1:{port}", room_id, token)
            with background_sync(database, storage.run_id, storage.game_code, source_id, client):
                wait_for_room_cursor(room_db, room_id, player_id, cursor, require_view=True)
                projection = room_request(port, observer, "GET", f"{path}/view?player_id={player_id}&include_releases=1")
                view = projection["observation"]
                facts = read_all_facts(lambda after: room_request(
                    port, observer, "GET", f"{path}/facts?player_id={player_id}&after={after}")["facts"])
    assert view == expected_view and facts == journal
    release_facts = [fact for fact in facts if fact["kind"] == "pokemon_released"]
    assert projection["releases"] == {"items": release_facts[::-1], "has_more": False}
    if scenario in RELEASE_SOURCES:
        assert release_facts and all(fact["payload"]["source"] == RELEASE_SOURCES[scenario] for fact in release_facts)
        print(f"Room observer verified {len(release_facts)} shared release observation(s)", flush=True)
    if scenario in PETALBURG_SCENARIOS:
        check_petalburg_room(view, facts, scenario)
        return
    if released is not None:
        inventory = view["inventory"]
        assert inventory["unknown_count"] == 1, inventory
        assert all(item["pokemon_id"] != released["pokemon_id"] for item in inventory["items"]), inventory
        party, = (item for item in inventory["items"] if item["location"] == "party")
        assert (party["slot"], party["level"]) == (1, 8), party
        assert [fact for fact in facts if fact["pokemon_id"] == released["pokemon_id"]] == release_facts, facts
        room_gaps = [fact["payload"]["frame"] - fact["payload"]["last_frame"] - 1 for fact in facts
                     if fact["kind"] == "observation_interrupted" and fact["payload"]["reason"] == "frame_gap"]
        assert room_gaps == PARTY_RELEASE_GAPS[scenario], facts
        print(f"Room member verified the compacted party and recorded gaps: {room_gaps}", flush=True)
        return
    if scenario == "roxanne-gym":
        check_roxanne_progression(view, facts)
        return
    if scenario == "pc-transfer":
        from_pc = [fact for fact in facts if fact["kind"] == "POKEMON_LOCATION_CHANGED"
                   and fact["payload"]["data"]["before"]["type"] == "box"]
        withdrawal, = from_pc
        withdrawn, = (item for item in view["inventory"]["items"] if item["pokemon_id"] == withdrawal["pokemon_id"])
        assert (withdrawn["location"], withdrawn["slot"], withdrawn["level"]) == ("party", 2, 8), withdrawn
        print("Room member verified both transfer facts and the returning Pokémon's level", flush=True)
        return
    if scenario in PC_FINAL_LOCATIONS:
        inventory = view["inventory"]
        deposit, = (fact for fact in facts if fact["kind"] == "POKEMON_LOCATION_CHANGED")
        target = [item for item in inventory["items"] if item["pokemon_id"] == deposit["pokemon_id"]]
        assert [fact for fact in facts if fact["pokemon_id"] == deposit["pokemon_id"]] == [deposit, *release_facts]
        final_slot = PC_FINAL_LOCATIONS[scenario]
        if final_slot["type"] == "unknown":
            assert not target and inventory["unknown_count"] == 1, inventory
            print("Room member sees one unobserved Pokémon alongside the release evidence", flush=True)
        else:
            boxed, = target
            assert inventory["unknown_count"] == 0, inventory
            assert (boxed["location"], boxed["box"], boxed["slot"], boxed["level"]) == (
                "box", final_slot["box"], final_slot["slot"], 8), boxed
            print("Room member verified the PC slot and level with only the deposit in the journal", flush=True)
        return
    if scenario == "wild-capture-to-pc":
        capture, = (fact for fact in facts if fact["kind"] == "encounter_result")
        opponent, = capture["payload"]["battle"]["encounter"]["opponents"]
        boxed, = (item for item in view["inventory"]["items"] if item["pokemon_id"] == capture["pokemon_id"])
        assert (boxed["location"], boxed["species"], boxed["level"]) == (
            "box", opponent["species"], opponent["level"]), (boxed, opponent)
        print(f"Room member verified the captured Pokémon's PC level ({boxed['level']})", flush=True)
        return
    category, sequence_field, kind = SHARED_RULES[scenario]
    decision, = view["review"][category]["items"]
    evidence = [fact for fact in facts if fact["kind"] == kind
                and fact["session_id"] == decision["session_id"]
                and fact["sequence"] == decision[sequence_field]
                and fact["pokemon_id"] == decision["pokemon_id"]]
    assert len(evidence) == 1, (decision, evidence)
    if scenario == "rules-progression":
        check_rule_progression(view, facts)
    print(f"Room member verified {category} evidence in the synchronized journal", flush=True)


def check_party_release(storage):
    inventory = storage.get_inventory()
    released, = (entry for entry in inventory if entry["location"]["type"] == "unknown")
    survivor, = (entry for entry in inventory if entry["location"]["type"] == "party")
    first_slot = {"type": "party", "slot": 1}
    assert released["last_known_location"] == survivor["location"] == first_slot
    assert released["pokemon"]["species"] == survivor["pokemon"]["species"] == 280
    assert released["pokemon"]["pid"] == survivor["pokemon"]["pid"]
    assert released["pokemon"]["ot_id"] != survivor["pokemon"]["ot_id"]
    assert not storage.db.execute("SELECT type FROM events WHERE pokemon_id=?", (released["pokemon_id"],)).fetchall()
    return released


def check_pc_inventory(storage, final_slot):
    changes = [(identity, json.loads(raw)["data"]) for identity, raw in storage.db.execute(
        "SELECT pokemon_id,payload FROM events WHERE type='POKEMON_LOCATION_CHANGED' ORDER BY id")]
    first_slot = {"type": "party", "slot": 1}
    box = {"type": "box", "box": 1, "slot": 1}
    assert changes, "Expected a durable deposit"
    identity, _ = changes[0]
    expected = [(identity, {"before": first_slot, "after": box})]
    if final_slot["type"] == "party":
        expected.append((identity, {"before": box, "after": final_slot}))
    assert changes == expected, changes
    current, = (entry for entry in storage.get_inventory() if entry["pokemon_id"] == identity)
    last_known = box if final_slot["type"] == "unknown" else final_slot
    assert current["location"] == final_slot and current["last_known_location"] == last_known, current
    pokemon = current["pokemon"]
    level = get_catalog(storage.game_code).boxed_level(pokemon["species"], pokemon["experience"])
    assert pokemon["species"] == 280 and level == 8, current
    if final_slot["type"] == "party":
        assert pokemon["level"] == level, current
    return identity


def check_petalburg_run(storage, events, losses, encounters, scenario):
    tutorial = scenario != "oldale-petalburg"
    woods = scenario in WOODS_SCENARIOS
    roxanne = scenario == "oldale-roxanne"
    assert losses == {"transport_closed"}, losses
    assert storage.db.execute("SELECT COUNT(*) FROM sessions WHERE run_id=?", (storage.run_id,)).fetchone() == (1,)
    expected_count = 5 if tutorial else 4
    if woods:
        expected_count += len(WOODS_ENCOUNTERS)
    if roxanne:
        assert len(encounters) > expected_count, encounters
        for identity, data in encounters[expected_count:]:
            assert identity is None and data["capture_status"] == "not_capture", data
            assert not data["battle"]["partial"] and data["battle"]["outcome"] in {1, 10}, data
    else:
        assert len(encounters) == expected_count, encounters
    for identity, data in encounters[:3]:
        battle = data["battle"]
        assert identity is None and data["capture_status"] == "not_capture", data
        assert battle["outcome"] == 1 and not battle["partial"], battle
        assert (battle["encounter"]["battle_type"], battle["encounter"]["map_id"]) == ("trainer", 17), battle
    battle_windows = [(data["battle"]["first_frame"], data["battle"]["frame"]) for _, data in encounters
                      if data["capture_status"] == "not_capture"]
    invalid_frames = [data["frame"] for kind, _, data in events
                      if kind == "inventory_invalid" and "reason" not in data]
    outside_battles = [frame for frame in invalid_frames
                       if not any(begin <= frame <= end for begin, end in battle_windows)]
    if roxanne:
        training_starts = [data["battle"]["first_frame"] for _, data in encounters[expected_count:]
                           if data["battle"]["encounter"].get("map_id") == 31]
        # The fixture can expose an invalid slot before the battle flag is set.
        assert all(any(0 < start - frame <= 120 for start in training_starts)
                   for frame in outside_battles), outside_battles
    else:
        assert not outside_battles, outside_battles
    identity, capture = encounters[3]
    battle = capture["battle"]
    assert capture["capture_status"] == "confirmed" and battle["outcome"] == 7 and not battle["partial"], capture
    assert (battle["encounter"]["battle_type"], battle["encounter"]["map_id"]) == ("wild", 17), battle
    assert capture["location"] == {"type": "party", "slot": 2}, capture

    opportunities = storage.get_capture_opportunities()
    for zone in ("route-101", "petalburg"):
        assert opportunities[zone]["status"] == "unobserved", opportunities
    if woods:
        check_woods_encounters(encounters[5:expected_count])
        for zone, map_id in (("route-104", 19), ("petalburg-woods", 0x180B)):
            opportunity = opportunities[zone]
            assert (opportunity["status"], opportunity["pokemon_id"]) == ("failed", None), opportunities
            sequence, payload = storage.db.execute("""SELECT sequence,payload FROM context_events
                WHERE session_id=? AND sequence=? AND type='encounter_result'""",
                (opportunity["session_id"], opportunity["sequence"])).fetchone()
            recorded = json.loads(payload)
            first = next(data for _, data in encounters[5:] if data["battle"]["encounter"]["map_id"] == map_id
                         and data["battle"]["encounter"]["battle_type"] == "wild")
            assert recorded == first and sequence > opportunities["route-102"]["sequence"], opportunity
        print("Route 104 and Petalburg Woods retained separate first encounter evidence", flush=True)
    else:
        for zone in ("route-104", "petalburg-woods"):
            assert opportunities[zone]["status"] == "unobserved", opportunities
    opportunity = opportunities["route-102"]
    assert (opportunity["status"], opportunity["pokemon_id"]) == ("captured", identity)
    source = storage.db.execute("SELECT type,pokemon_id FROM context_events WHERE session_id=? AND sequence=?",
                                (opportunity["session_id"], opportunity["sequence"])).fetchone()
    assert source == ("encounter_result", identity)
    decisions = storage.get_capture_decisions()
    if woods:
        assert len(decisions) == 1, decisions
        decision = decisions[0]
        check_woods_duplicate(decision, opportunity["session_id"], opportunity["sequence"])
        source = storage.db.execute("""SELECT payload FROM context_events
            WHERE session_id=? AND sequence=? AND type='encounter_result'""",
            (decision["session_id"], decision["sequence"])).fetchone()
        assert source is not None and json.loads(source[0]) == encounters[expected_count - 1][1], decision
    else:
        assert not decisions, decisions
    assert storage.db.execute("SELECT COUNT(*) FROM permadeath_deaths").fetchone() == (0,)
    progress = storage.get_progress()
    assert (progress["badge_mask"], progress["league_cleared"]) == (int(roxanne), False)
    if tutorial:
        wally_battle = check_wally_result(*encounters[4])
        suspended, = (data for kind, _, data in events
                      if kind == "inventory_invalid" and data.get("reason") == "wally_tutorial")
        assert battle["frame"] < suspended["frame"] < wally_battle["first_frame"], suspended
        inventory = storage.get_inventory()
        assert len(inventory) == 6 and all(item["location"]["type"] != "unknown" for item in inventory), inventory
    check_level_cap(storage, expected_findings=2 if roxanne else 1)
    print("Route 102 first capture and pre-badge level cap verified in one saved session. "
          f"Inventory interruptions during battles: {len(invalid_frames) - len(outside_battles)}, "
          f"before training battles: {len(outside_battles)}", flush=True)


def check_wally_result(identity, result):
    battle = result["battle"]
    assert identity is None and result["capture_status"] == "unresolved", result
    assert (battle["outcome"], battle["flags"], battle["encounter"]["status"]) == (7, 0x204, "unsupported"), battle
    return battle


def check_woods_encounters(encounters):
    assert len(encounters) == len(WOODS_ENCOUNTERS), encounters
    for (identity, result), expected in zip(encounters, WOODS_ENCOUNTERS):
        battle = result["battle"]
        assert identity is None and result["capture_status"] == "not_capture", result
        assert (battle["encounter"]["map_id"], battle["encounter"]["battle_type"]) == expected, battle
        assert battle["outcome"] == 1 and not battle["partial"], battle


def check_woods_duplicate(decision, session, sequence):
    assert (decision["zone_id"], decision["status"], decision["reason"]) == (
        "petalburg-woods", "exempt", "duplicate_encounter"), decision
    assert (decision["family_id"], decision["family_capture_session_id"], decision["family_capture_sequence"]) == (
        286, session, sequence), decision
    assert decision["session_id"] == session and decision["sequence"] > sequence, decision


def check_petalburg_room(view, facts, scenario):
    roxanne = scenario == "oldale-roxanne"
    findings = view["review"]["level_caps"]["items"]
    finding, = (item for item in findings if item["status"] == "violation")
    assert (finding["status"], finding["cap"], finding["level"]) == ("violation", 8, 9), finding
    source, = (fact for fact in facts if fact["event_id"] == finding["level_event_id"])
    assert (source["kind"], source["pokemon_id"], source["session_id"], source["sequence"]) == (
        "POKEMON_LEVEL_CHANGED", finding["pokemon_id"], finding["session_id"], finding["inventory_sequence"])
    capture, = (fact for fact in facts if fact["kind"] == "encounter_result"
                and fact["payload"]["capture_status"] == "confirmed")
    assert capture["session_id"] == source["session_id"] == view["inventory"]["session_id"]
    assert source["position"] < capture["position"]
    assert capture["payload"]["battle"]["encounter"]["map_id"] == 17
    party = [item for item in view["inventory"]["items"] if item["location"] == "party"]
    lead, caught = party
    assert (lead["slot"], lead["pokemon_id"]) == (1, finding["pokemon_id"]), party
    assert (caught["slot"], caught["species"], caught["level"], caught["pokemon_id"]) == (
        2, 286, 5 if roxanne else 4, capture["pokemon_id"]), party
    if roxanne:
        assert lead["species"] == 281 and lead["level"] >= 16, lead
        evolution, = (fact for fact in facts if fact["kind"] == "POKEMON_SPECIES_CHANGED"
                      and fact["pokemon_id"] == lead["pokemon_id"])
        assert evolution["payload"]["data"] == {"before": 280, "after": 281}, evolution
        check_roxanne_progression(view, facts, level=lead["level"])
    else:
        assert (lead["species"], lead["level"]) == (280, 11 if scenario in WOODS_SCENARIOS else 10), lead
        assert view["progress"]["badge_mask"] == 0
    if scenario != "oldale-petalburg":
        wally, = (fact for fact in facts if fact["kind"] == "encounter_result"
                  and fact["payload"]["battle"]["flags"] == 0x204)
        check_wally_result(wally["pokemon_id"], wally["payload"])
        assert wally["session_id"] == capture["session_id"] and wally["position"] > capture["position"]
        suspension, = (fact for fact in facts if fact["kind"] == "inventory_invalid"
                        and fact["payload"].get("reason") == "wally_tutorial")
        assert capture["position"] < suspension["position"] < wally["position"]
        assert suspension["session_id"] == wally["session_id"] and view["inventory"]["unknown_count"] == 0
        print("Room observer verified Wally's tutorial separately from the player's capture", flush=True)
        if scenario in WOODS_SCENARIOS:
            later = [fact for fact in facts if fact["kind"] == "encounter_result" and fact["position"] > wally["position"]]
            assert all(fact["session_id"] == wally["session_id"] for fact in later), later
            woods = later[:len(WOODS_ENCOUNTERS)] if roxanne else later
            check_woods_encounters([(fact["pokemon_id"], fact["payload"]) for fact in woods])
            decision, = view["review"]["capture_decisions"]["items"]
            check_woods_duplicate(decision, capture["session_id"], capture["sequence"])
            assert decision["sequence"] == woods[-1]["sequence"], decision
            print("Room observer verified the Route 104 and Petalburg Woods encounter timeline", flush=True)
    print("Room observer verified the original level evidence and the Route 102 capture", flush=True)


def check_rule_progression(view, facts):
    decision, = view["review"]["level_caps"]["items"]
    assert (decision["status"], decision["cap"], decision["level"]) == ("violation", 8, 9), decision
    gains = [fact for fact in facts if fact["event_id"] == decision["level_event_id"]
             and fact["kind"] == "POKEMON_LEVEL_CHANGED"]
    gain, = gains
    progress = [fact for fact in facts if fact["kind"] == "progress_observed"]
    assert [(fact["payload"]["badge_mask"], fact["payload"]["league_cleared"]) for fact in progress] == [
        (0, False), (1, False), (3, False),
    ], progress
    assert {fact["session_id"] for fact in [*progress, gain]} == {decision["session_id"]}
    assert progress[0]["sequence"] == decision["progress_sequence"]
    assert progress[0]["position"] < gain["position"] < progress[1]["position"] < progress[2]["position"]
    latest = view["progress"]
    assert (latest["session_id"], latest["sequence"], latest["badge_mask"]) == (
        progress[2]["session_id"], progress[2]["sequence"], 3), latest
    assert decision["progress"]["badge_mask"] == 0, decision
    print("Room preserved the original level cap violation after two badge changes in the same session", flush=True)


def check_roxanne_progression(view, facts, level=None):
    progress = [fact for fact in facts if fact["kind"] == "progress_observed"]
    assert [(fact["payload"]["badge_mask"], fact["payload"]["league_cleared"]) for fact in progress] == [
        (0, False), (1, False),
    ], progress
    baseline, stone = progress
    encounters = [fact for fact in facts if fact["kind"] == "encounter_result"]
    victory = encounters[-1]
    if level is None:
        assert len(encounters) == 1, encounters
    battle = victory["payload"]["battle"]
    assert battle["outcome"] == 1 and not battle["partial"], battle
    encounter = battle["encounter"]
    assert encounter["battle_type"] == "trainer" and encounter["map_id"] == 0x0B03, encounter
    assert [(mon["species"], mon["level"]) for mon in encounter["opponents"]] == [
        (74, 12), (74, 12), (320, 15),
    ], encounter

    decisions = view["review"]["level_caps"]["items"]
    violation, = (item for item in decisions if item["status"] == "violation")
    assert (violation["cap"], violation["level"], violation["progress_sequence"]) == (
        8, 9, baseline["sequence"]), violation
    gain, = (fact for fact in facts if fact["kind"] == "POKEMON_LEVEL_CHANGED"
             and fact["event_id"] == violation["level_event_id"])
    assert gain["payload"]["data"] == {"before": 8, "after": 9}, gain
    assert baseline["position"] < gain["position"] < victory["position"] < stone["position"]

    review, = (item for item in decisions if item["progress_sequence"] == stone["sequence"])
    assert (review["status"], review["cap"], review["level"], review["level_event_id"]) == (
        "review", 10, 12 if level is None else level, None), review
    assert review["pokemon_id"] == gain["pokemon_id"] == violation["pokemon_id"]
    session = stone["session_id"]
    assert all(item["session_id"] == session for item in (baseline, gain, victory, violation, review))
    latest = view["progress"]
    assert (latest["session_id"], latest["sequence"], latest["badge_mask"]) == (
        session, stone["sequence"], 1), latest
    print("Room verified Roxanne's victory, the preserved level-eight violation and the new level-ten cap", flush=True)


def receive_with_room_outage(listener, database, timeout, scenario):
    room_id, player_id, observer_id = (str(uuid4()) for _ in range(3))
    room_db = database.with_name("rooms.sqlite3")
    path = f"/v1/rooms/{room_id}"
    failed_send = Event()

    class OutageClient(RoomClient):
        def send_batch(self, batch):
            try:
                return super().send_batch(batch)
            except OSError:
                failed_send.set()
                raise

    zones = parse_capture_zones({
        "schema_version": 1, "game_code": "BPEE", "zones": [{"id": "route-101", "maps": [16]}],
    }, "BPEE")
    with closing(RoomStore(room_db)) as rooms:
        token = rooms.provision_player(player_id)
        observer = rooms.provision_player(observer_id)
        outsider = rooms.provision_player(str(uuid4()))
    rules = {"capture_zones": (zones, False, True)} if scenario == RESUME_SCENARIO else None
    with ExitStack() as sync:
        with closing(TrackerStorage(database, "headless-context", "BPEE", run_mode="start",
                                    initial_rules=rules)) as storage:
            source_id = enroll_run(storage)
            with room_http_server(room_db) as port:
                room_request(port, token, "POST", "/v1/rooms",
                             {"room_id": room_id, "name": "Route 101", "display_name": "Player"})
                room_request(port, token, "POST", f"{path}/members",
                             {"player_id": observer_id, "display_name": "Observer"})
                client = OutageClient(f"http://127.0.0.1:{port}", room_id, token)
                sync.enter_context(background_sync(database, storage.run_id, storage.game_code, source_id, client))
                receive_connection(listener, storage, timeout)
                first = read_batch(storage, 0)
                acknowledged = first["facts"][-1]["position"]
                wait_for_room_cursor(room_db, room_id, player_id, acknowledged)
                room_request(port, outsider, "POST", f"{path}/facts", first, expected=404)
        with closing(TrackerStorage(database, "headless-context", "BPEE", run_mode="resume")) as storage:
            receive_connection(listener, storage, timeout)
            pending = read_batch(storage, acknowledged)["facts"]
            assert pending, "Expected more evidence to be saved while the room is offline"
        assert failed_send.wait(timeout=4), "Expected a failed HTTP delivery while the room is offline"
        with closing(RoomStore(room_db)) as rooms:
            assert rooms.get_run(room_id, player_id).last_position == acknowledged
        with room_http_server(room_db, port):
            wait_for_room_cursor(room_db, room_id, player_id, pending[-1]["position"], require_view=True)
            retried = room_request(port, token, "POST", f"{path}/facts", first)
            assert retried["last_position"] == pending[-1]["position"], retried
            observed = room_request(port, observer, "GET", f"{path}/facts?player_id={player_id}")["facts"]
            view_path = f"{path}/view?player_id={player_id}&include_releases=1"
            projection = room_request(port, observer, "GET", view_path)
            room_request(port, outsider, "GET", view_path, expected=404)
            view = projection["observation"]
    assert observed == first["facts"] + pending, observed
    if scenario == "pc-release-party-resume":
        outcomes = [fact for fact in observed if fact["kind"] == "pokemon_released"]
        assert len(outcomes) == 2 and outcomes[0]["session_id"] != outcomes[1]["session_id"], outcomes
        assert outcomes[0]["pokemon_id"] == outcomes[1]["pokemon_id"], outcomes
        assert [fact for fact in pending if fact["kind"] == "pokemon_released"] == outcomes[1:]
        assert projection["releases"] == {"items": outcomes[::-1], "has_more": False}, projection
        assert view["inventory"]["unknown_count"] == 1, view
        print("Room observer recovered the real release recorded during the outage, with no duplicate", flush=True)
        return
    outcomes = [fact for fact in observed if fact["kind"] == "encounter_result"]
    assert len(outcomes) == 2 and outcomes[0]["session_id"] != outcomes[1]["session_id"], outcomes
    assert outcomes[0]["pokemon_id"] == outcomes[1]["pokemon_id"] and outcomes[0]["pokemon_id"] is not None
    assert view["progress"]["session_id"] == outcomes[1]["session_id"]
    assert view["progress"]["badge_mask"] == 0
    assert view["inventory"]["box_observed"] and any(item["location"] == "box" for item in view["inventory"]["items"])
    assert any(item["pokemon_id"] == outcomes[1]["pokemon_id"] and item["location"] == "party"
               for item in view["inventory"]["items"])
    decision, = view["review"]["capture_decisions"]["items"]
    assert decision["status"] == "reobserved" and decision["session_id"] == outcomes[1]["session_id"]
    assert (decision["family_capture_session_id"], decision["family_capture_sequence"]) == (
        outcomes[0]["session_id"], outcomes[0]["sequence"])
    losses = [fact["payload"]["reason"] for fact in observed if fact["kind"] == "observation_interrupted"]
    assert losses == ["transport_closed", "transport_closed"], losses
    print("Background room sync recovered all facts after recording a real capture while offline", flush=True)
    print("Room view verified for inventory, progress and capture decision evidence", flush=True)


def receive_badge_progression(listener, database, timeout, scenario):
    roxanne = scenario == "oldale-roxanne-resume"
    masks_before, mask_after = ([0, 1], 1) if roxanne else ([0, 1, 3], 3)
    room_id, player_id = str(uuid4()), str(uuid4())
    observer_id = str(uuid4())
    room_db = database.with_name("rooms.sqlite3")
    path = f"/v1/rooms/{room_id}"
    with closing(RoomStore(room_db)) as rooms:
        token = rooms.provision_player(player_id)
        observer_token = rooms.provision_player(observer_id)
    with room_http_server(room_db) as port:
        room_request(port, token, "POST", "/v1/rooms",
                     {"room_id": room_id, "name": "Badge progression", "display_name": "Player"})
        room_request(port, token, "POST", f"{path}/members",
                     {"player_id": observer_id, "display_name": "Observer"})
        client = RoomClient(f"http://127.0.0.1:{port}", room_id, token)
        cursor, history, previous_session = 0, [], None
        for mode, expected_masks in (("start", masks_before), ("resume", [mask_after])):
            with closing(TrackerStorage(database, "headless-context", "BPEE", run_mode=mode)) as storage:
                if mode == "start":
                    if roxanne:
                        configure_petalburg_rules(storage, stone_cap=True)
                    source_id = enroll_run(storage)
                    run_id = storage.run_id
                else:
                    assert storage.run_id == run_id
                    saved = storage.get_progress()
                    assert saved["badge_mask"] == mask_after and not saved["current"], saved
                with background_sync(database, run_id, storage.game_code, source_id, client):
                    receive_connection(listener, storage, timeout)
                    facts = read_all_facts(lambda after: read_batch(storage, after)["facts"], after=cursor)
                    progress = [fact for fact in facts if fact["kind"] == "progress_observed"]
                    masks = [fact["payload"]["badge_mask"] for fact in progress]
                    assert masks == expected_masks, masks
                    assert all(not fact["payload"]["league_cleared"] for fact in progress)
                    latest = progress[-1]
                    session = latest["session_id"]
                    assert {fact["session_id"] for fact in progress} == {session}
                    assert session != previous_session
                    previous_session = session
                    history.extend(facts)
                    cursor = facts[-1]["position"]
                    wait_for_room_cursor(room_db, room_id, player_id, cursor, require_view=True)
                    facts_path = f"{path}/facts?player_id={player_id}"
                    view_path = f"{path}/view?player_id={player_id}"
                    observed = read_all_facts(lambda after: room_request(
                        port, observer_token, "GET", f"{facts_path}&after={after}")["facts"])
                    assert observed == history
                    view = room_request(port, observer_token, "GET", view_path)["observation"]
                    _, expected_view = read_room_view(storage, cursor, None)
                    assert view == expected_view
                    saved_progress = view["progress"]
                    assert saved_progress["badge_mask"] == expected_masks[-1] and not saved_progress["league_cleared"]
                    assert (saved_progress["session_id"], saved_progress["sequence"]) == (session, latest["sequence"])
                    if roxanne and mode == "start":
                        verify(database, "oldale-roxanne", check_room=False)
                        check_petalburg_room(view, observed, "oldale-roxanne")
                        original_view = view
                        original_opportunities = storage.get_capture_opportunities()
                    elif roxanne:
                        assert storage.get_capture_opportunities() == original_opportunities
                        check_roxanne_resume(original_view, view, facts, latest)
                    print(f"Room {mode}: badge masks {masks}, cursor {cursor}, {len(facts)} facts", flush=True)


def check_roxanne_resume(before, after, facts, progress):
    session = progress["session_id"]
    assert all(fact["session_id"] == session for fact in facts), facts
    assert sorted(fact["kind"] for fact in facts) == [
        "INVENTORY_INITIALIZED", "context_started", "observation_interrupted", "progress_observed",
    ], facts
    assert progress["payload"]["transition"] == "baseline", progress
    interruption, = (fact for fact in facts if fact["kind"] == "observation_interrupted")
    assert interruption["payload"]["reason"] == "transport_closed", interruption
    assert after["inventory"]["session_id"] == session
    for field in ("items", "box_observed", "unknown_count"):
        assert after["inventory"][field] == before["inventory"][field], after["inventory"]
    before_review, after_review = before["review"], after["review"]
    for category in ("permadeath", "capture_gaps", "capture_decisions"):
        assert before_review[category] == after_review[category], after_review[category]
    original = before_review["level_caps"]["items"]
    current = after_review["level_caps"]["items"]
    reopened, *retained = current
    assert retained == original and not after_review["level_caps"]["has_more"], current
    assert (reopened["status"], reopened["cap"], reopened["level_event_id"]) == ("review", 10, None), reopened
    assert (reopened["session_id"], reopened["progress_sequence"]) == (session, progress["sequence"]), reopened
    lead, = (item for item in after["inventory"]["items"] if item["location"] == "party" and item["slot"] == 1)
    assert (reopened["pokemon_id"], reopened["level"]) == (lead["pokemon_id"], lead["level"]), reopened


def wait_for_room_cursor(database, room_id, player_id, position, *, require_view=False):
    deadline = monotonic() + 8
    with closing(RoomStore(database)) as rooms:
        while monotonic() < deadline:
            run = rooms.get_run(room_id, player_id)
            if run is not None and run.last_position == position:
                if not require_view:
                    return
                view = rooms.get_view(room_id, player_id)
                if view is not None and view["observation"]["position"] == position:
                    return
            sleep(0.05)
    assert False, f"Room did not acknowledge cursor {position}"


@contextmanager
def room_http_server(database, port=0, **options):
    with RoomHTTPServer(database, port, **options) as server, ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(server.serve_forever, 0.05)
        try:
            yield server.server_port
        finally:
            server.shutdown()
            future.result()


def room_request(port, token, method, path, payload=None, *, expected=200, cafile=None):
    connection = (HTTPSConnection("localhost", port, timeout=3, context=ssl.create_default_context(cafile=cafile))
                  if cafile else HTTPConnection("127.0.0.1", port, timeout=3))
    with closing(connection):
        body = json.dumps(payload).encode() if payload is not None else None
        connection.request(method, path, body=body,
                           headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with connection.getresponse() as response:
            result = json.load(response)
            assert response.status == expected, (response.status, result)
            return result


def check_cli(database, action, prefix, detail):
    cli = Path(__file__).resolve().parents[1] / "apps" / "tracker" / "main.py"
    result = subprocess.run([sys.executable, str(cli), "--database", str(database), action, "headless-context"],
                            capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert any(line.lstrip().startswith(prefix) and detail in line for line in result.stdout.splitlines()), result.stdout
    print(f"Saved evidence verified through {action}:", detail, flush=True)


def check_capture_decision(storage, scenario, encounters, losses):
    assert len(encounters) == 2, encounters
    first, later = encounters
    decisions = storage.get_capture_decisions()
    assert len(decisions) == 1, decisions
    decision, = decisions
    assert decision["status"] == EXPECTED_DECISIONS[scenario], decision
    assert decision["pokemon_id"] == later[0]
    if scenario in DUPE_SCENARIOS:
        assert decision["family_id"] == 290
        assert decision["reason"] == (
            "duplicate_capture" if scenario == "wild-duplicate-capture" else "duplicate_reobserved")
        if scenario != RESUME_SCENARIO:
            assert decision["family_capture_session_id"] == decision["session_id"]
    else:
        assert decision["first_session_id"] == decision["session_id"]
    if scenario == "wild-escape-then-capture":
        assert first[1]["battle"]["outcome"] == 4
        assert first[1]["battle"]["frame"] < later[1]["battle"]["first_frame"]
        assert not later[1]["battle"]["partial"]
        assert losses == {"transport_closed"}, losses
    elif scenario == "wild-duplicate-capture":
        assert first[0] != later[0] and "frame_rewind" in losses
    elif scenario == RESUME_SCENARIO:
        assert first[0] == later[0]
        assert losses == {"transport_closed"}, losses
        first_session, second_session = storage.db.execute(
            "SELECT id,ended_at FROM sessions WHERE run_id=? ORDER BY rowid", (storage.run_id,)
        ).fetchall()
        assert first_session[1] and second_session[1]
        assert decision["family_capture_session_id"] == first_session[0] != second_session[0] == decision["session_id"]
        checkpoint_session, = storage.db.execute(
            "SELECT session_id FROM checkpoints WHERE run_id=?", (storage.run_id,)).fetchone()
        assert checkpoint_session == second_session[0]
        assert storage.get_capture_opportunities()["route-101"]["session_id"] == first_session[0]
        print("Run resume verified across two bridge sessions and SQLite reopen", flush=True)
    else:
        assert first[0] == later[0] and "frame_rewind" in losses
        assert first[1]["battle"]["frame"] == later[1]["battle"]["frame"]
    print("Capture decision verified:", decision["status"], flush=True)
    return [later]


def check_badge_progress(storage, events, losses, encounters):
    assert not encounters
    assert losses == {"frame_rewind", "transport_closed"}, losses
    observed = [data for kind, _, data in events if kind == "progress_observed"]
    assert [(data["badge_mask"], data["league_cleared"], data["transition"]) for data in observed] == [
        (0, False, "baseline"), (1, False, "baseline"), (0, False, "baseline"),
    ], observed
    progress = storage.get_progress()
    assert progress and progress["badge_mask"] == 0 and not progress["current"], progress
    print("Badge progress verified through award, rewind and database reopen", flush=True)


def check_level_cap(storage, expected_findings=1):
    findings = storage.get_level_cap_findings()
    assert len(findings) == expected_findings, findings
    finding, = (item for item in findings if item["status"] == "violation")
    assert (finding["status"], finding["cap"], finding["level"]) == ("violation", 8, 9), finding
    kind, raw = storage.db.execute(
        "SELECT type,payload FROM events WHERE id=?", (finding["level_event_id"],)).fetchone()
    assert kind == "POKEMON_LEVEL_CHANGED"
    assert json.loads(raw)["data"] == {"before": 8, "after": 9}
    print("Level cap violation verified against the native level increase", flush=True)


def check_permadeath(storage):
    party = [entry for entry in storage.get_inventory() if entry["location"]["type"] == "party"]
    (entry,) = party
    pokemon = entry["pokemon"]
    assert pokemon["hp"] == pokemon["max_hp"] > 0
    identity = entry["pokemon_id"]
    death = storage.get_permadeath(identity)
    assert death is not None
    events = storage.db.execute(
        """SELECT id,type FROM events WHERE pokemon_id=? AND type IN ('POKEMON_FAINTED','POKEMON_REVIVED')
           ORDER BY id""", (identity,)).fetchall()
    assert [kind for _, kind in events] == ["POKEMON_FAINTED", "POKEMON_REVIVED"], events
    assert death["event_id"] == events[0][0]
    print("Permadeath verified after physical recovery and database reopen", flush=True)


@contextmanager
def bridge_receiver(workdir, timeout=30, scenario=None):
    database = workdir / "tracker.sqlite3"
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as executor:
        listener.bind((HOST, 0))
        listener.listen(1)
        listener.settimeout(timeout)
        future = executor.submit(receive, listener, database, timeout, scenario)
        yield database, listener.getsockname()[1]
        future.result()
