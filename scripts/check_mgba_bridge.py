"""Receive a headless mGBA replay on the bridge's loopback port and verify a temporary database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
import socket
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.tracker.main import HOST, handle_inventory_connection
from apps.tracker.capture_zones import parse_capture_zones
from apps.tracker.storage import TrackerStorage


EXPECTED = {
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
    "wild-duplicate-capture": ("confirmed", "party"),
    "wild-duplicate-rewind": ("confirmed", "party"),
    "battle-interruptions": None,
    "badge-progress": None,
    "level-cap-crossing": ("not_capture", None),
    "level-cap-review": ("not_capture", None),
}

EXPECTED_OPPORTUNITIES = {
    "wild-escape": "failed",
    "wild-escape-then-capture": "failed",
    "wild-escape-midbattle": "failed",
    "wild-capture": "captured",
    "wild-capture-shiny-bonus": "unobserved",
    "wild-capture-rewind": "captured",
    "wild-duplicate-capture": "captured",
    "wild-duplicate-rewind": "captured",
    "wild-capture-to-pc": "captured",
    "wild-capture-alternate-ot": "indeterminate",
    "battle-interruptions": "indeterminate",
}

EXPECTED_DECISIONS = {
    "wild-escape-then-capture": "violation",
    "wild-capture-rewind": "reobserved",
    "wild-duplicate-capture": "violation",
    "wild-duplicate-rewind": "reobserved",
}

DUPE_SCENARIOS = {"wild-duplicate-capture", "wild-duplicate-rewind"}


def receive(listener, database, timeout, scenario):
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
        if scenario == "wild-defeat":
            storage.enable_permadeath()
        if scenario == "level-cap-crossing":
            storage.configure_level_caps({(0, False): 8})
        if scenario == "level-cap-review":
            storage.configure_level_caps({(0, False): 7})
        if scenario in EXPECTED_OPPORTUNITIES:
            storage.configure_capture_zones(parse_capture_zones({
                "schema_version": 1, "game_code": "BPEE",
                "zones": [{"id": "route-101", "maps": [16]}],
            }, "BPEE"), shiny_bonus=scenario == "wild-capture-shiny-bonus", dupes_clause=scenario in DUPE_SCENARIOS)
        connection, _ = listener.accept()
        with connection:
            connection.settimeout(timeout)
            handle_inventory_connection(connection, storage)


def verify(database, scenario):
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
        events = [(kind, identity, json.loads(raw)) for kind, identity, raw in storage.db.execute(
            "SELECT type, pokemon_id, payload FROM context_events ORDER BY sequence")]
        checkpoint = storage.get_checkpoint()
        assert checkpoint and checkpoint["schema_version"] == 2
        assert all(event[0] != "context_state" for event in events)
        losses = {data["reason"] for kind, _, data in events if kind == "observation_interrupted"}
        assert "transport_closed" in losses, losses
        encounters = [(identity, data) for kind, identity, data in events if kind == "encounter_result"]
        expected = EXPECTED[scenario]
        if scenario == "badge-progress":
            check_badge_progress(storage, events, losses, encounters)
        elif expected is None:
            assert not encounters
            assert {"reset", "savestate_loaded", "frame_gap", "frame_rewind",
                    "callback_unavailable"} <= losses, losses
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
        if scenario == "level-cap-crossing":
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
    print(f"TCP + SQLite verified for {scenario} ({len(events)} durable context events)", flush=True)


def check_capture_decision(storage, scenario, encounters, losses):
    assert len(encounters) == 2, encounters
    first, later = encounters
    decisions = storage.get_capture_decisions()
    assert len(decisions) == 1, decisions
    decision, = decisions
    assert decision["status"] == EXPECTED_DECISIONS[scenario], decision
    assert decision["pokemon_id"] == later[0]
    if scenario in DUPE_SCENARIOS:
        assert decision["family_capture_session_id"] == decision["session_id"]
        assert decision["family_id"] == 290
        assert decision["reason"] == (
            "duplicate_capture" if scenario == "wild-duplicate-capture" else "duplicate_reobserved")
    else:
        assert decision["first_session_id"] == decision["session_id"]
    if scenario == "wild-escape-then-capture":
        assert first[1]["battle"]["outcome"] == 4
        assert first[1]["battle"]["frame"] < later[1]["battle"]["first_frame"]
        assert not later[1]["battle"]["partial"]
        assert losses == {"transport_closed"}, losses
    elif scenario == "wild-duplicate-capture":
        assert first[0] != later[0] and "frame_rewind" in losses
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


def check_level_cap(storage):
    findings = storage.get_level_cap_findings()
    assert len(findings) == 1, findings
    finding, = findings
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
