"""Cover mixed-stream persistence and failure boundaries with local sockets."""

from contextlib import closing, redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from apps.tracker.main import handle_inventory_connection, main
from apps.tracker.storage import SCHEMA_VERSION, TrackerStorage


def context(sequence, kind, data):
    return dict(schema_version=3, type="game_context", game_code="BPEE",
                sequence=sequence, kind=kind, data=data)


def inventory(sequence, *party):
    return dict(schema_version=2, type="inventory_snapshot", game_code="BPEE",
                sequence=sequence, party=list(party), storage=[])


RIVAL = dict(pid=42, ot_id=91, species=290, slot=1, level=5)
CAPTURED = dict(RIVAL, ot_id=123, moves=[1, 0, 0, 0], hp=12, max_hp=12)
EVIDENCE = dict(status="observed", battle_type="wild", flags=4, opponents=[RIVAL],
                opponents_frame=10, map_id=16, map_frame=12)
BATTLE_STATE = dict(active=True, first_frame=9, frame=12, encounter=EVIDENCE, partial=False)
BATTLE_EXIT = dict(kind="battle_exited", first_frame=9, frame=100, partial=False, flags=4,
                   raw_outcome=7, last_active_outcome=7, candidate_frame=51, candidate_outcome=7,
                   outcome=7, outcome_status="observed", encounter=EVIDENCE)
CAPTURE = dict(kind="encounter_result", capture_status="confirmed", battle=BATTLE_EXIT,
               pokemon=dict(CAPTURED, container="party"), inventory_frame=50)
RELEASE = dict(pid=42, ot_id=123, species=290, source={"type": "cursor"}, prompt_frame=120, frame=180)


FAILED_ENCOUNTER = {
    "kind": "encounter_result",
    "capture_status": "not_capture",
    "battle": dict(BATTLE_EXIT, outcome=4, raw_outcome=4, candidate_outcome=4, last_active_outcome=4),
}


def capture_in_battle(pid, frame_offset, partial=False, *, species=290, map_id=16):
    outcome = deepcopy(CAPTURE)
    p = dict(CAPTURED, pid=pid, species=species)
    outcome["pokemon"].update(p)
    outcome["inventory_frame"] += frame_offset
    battle = outcome["battle"]
    battle["partial"] = partial
    for key in ("frame", "first_frame", "candidate_frame"):
        battle[key] += frame_offset
    encounter = battle["encounter"]
    for key in ("map_frame", "opponents_frame"):
        encounter[key] += frame_offset
    encounter["map_id"] = map_id
    encounter["opponents"][0].update(pid=pid, ot_id=p["ot_id"], species=species)
    return p, outcome


class GameContextTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "tracker.sqlite3"
        self.store = self.enterContext(closing(TrackerStorage(self.path, "context-test", "BPEE")))

    def receive(self, *messages):
        payload = b"".join((json.dumps(message) + "\n").encode() for message in messages)
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()):
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver, self.store)

    def context_rows(self):
        return [(seq, kind, identity, json.loads(raw)) for seq, kind, identity, raw in
                self.store.db.execute("""SELECT sequence,type,pokemon_id,payload
                    FROM context_events ORDER BY sequence""")]

    def test_mixed_stream_keeps_inventory_checkpoint_and_save_only_significant_context(self):
        self.receive(inventory(1), context(1, "context_state", BATTLE_STATE),
                     inventory(2, CAPTURED), context(2, "encounter_result", CAPTURE),
                     context(3, "context_state", dict(active=False, frame=100)))
        start, caught, ended = self.context_rows()
        self.assertEqual(start[:3], (0, "context_started", None))
        self.assertEqual(caught[:3], (2, "encounter_result", "0000007B:0000002A"))
        self.assertEqual(caught[3]["location"], {"type": "party", "slot": 1})
        self.assertEqual(caught[3]["battle"]["encounter"]["map_id"], 16)
        self.assertNotIn("pokemon", caught[3])
        self.assertEqual(ended[3], {"reason": "transport_closed", "last_context_frame": 100})
        self.assertEqual(self.store.get_checkpoint()["sequence"], 2)

    def test_context_sequence_gap_closes_stream(self):
        self.receive(context(1, "context_state", BATTLE_STATE),
                     context(3, "context_state", dict(active=False, frame=100)), inventory(1))
        self.assertIsNone(self.store.get_checkpoint())
        self.assertEqual(self.context_rows()[-1][:3], (2, "observation_interrupted", None))
        self.assertEqual(self.context_rows()[-1][3]["reason"], "context_sequence_gap")

    def test_release_persists_without_presence_in_latest_inventory(self):
        self.receive(inventory(1, CAPTURED), context(1, "context_state", dict(active=False, frame=110)),
                     inventory(2), context(2, "pokemon_released", RELEASE),
                     context(3, "context_state", dict(active=False, frame=200)), inventory(3))
        _, released, ended = self.context_rows()
        self.assertEqual(released[:3], (2, "pokemon_released", "0000007B:0000002A"))
        self.assertEqual(released[3], {key: RELEASE[key] for key in ("species", "source", "frame", "prompt_frame")})
        self.assertEqual(ended[:2], (4, "observation_interrupted"))
        self.assertEqual(self.store.get_checkpoint()["sequence"], 3)
        self.assertEqual(self.store.get_inventory()[0]["location"], {"type": "unknown"})
        with closing(TrackerStorage(self.path, "context-test", "BPEE", run_mode="inspect")) as reopened:
            observation, = reopened.get_recent_releases()
        self.assertEqual((observation["pokemon_id"], observation["sequence"], observation["source"]),
                         ("0000007B:0000002A", 2, {"type": "cursor"}))

    def test_bad_release_evidence_is_rejected_before_storage(self):
        for invalid in (
            {"pid": True}, {"ot_id": 0x100000000}, {"species": 412}, {"prompt_frame": 180},
            {"source": {"type": "cursor", "slot": 1}}, {"source": {"type": "party", "slot": 7}},
            {"source": {"type": "box", "slot": 1}}, {"source": {"type": "box", "box": 15, "slot": 1}},
        ):
            with self.subTest(invalid=invalid):
                self.receive(context(1, "pokemon_released", dict(RELEASE, **invalid)))
        self.assertEqual(self.store.get_recent_releases(), [])
        self.assertEqual([row[3]["reason"] for row in self.context_rows()], ["invalid_context"] * 8)

    def test_release_retransmission_preserves_one_row_and_retry_boundary(self):
        message = context(1, "pokemon_released", RELEASE)
        self.receive(inventory(1, CAPTURED), message, message, inventory(2))
        observation, = self.store.get_recent_releases()
        self.assertEqual(observation["sequence"], 1)
        self.assertEqual(self.context_rows()[-1][3]["reason"], "context_sequence_gap")
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)
        self.assertEqual(self.store.get_inventory()[0]["location"], {"type": "party", "slot": 1})

    def test_release_write_failure_rolls_back_without_changing_inventory(self):
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_release BEFORE INSERT ON context_events
                WHEN NEW.type='pokemon_released' BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        self.receive(inventory(1, CAPTURED), context(1, "pokemon_released", RELEASE), inventory(2))
        self.assertEqual(self.store.get_recent_releases(), [])
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)

    def test_reject_inconsistent_or_unbacked_capture(self):
        wrong = deepcopy(CAPTURE)
        wrong["battle"]["candidate_outcome"] = 4
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", wrong))
        self.receive(inventory(1), context(1, "encounter_result", CAPTURE))
        self.assertEqual([(kind, data["reason"]) for _, kind, _, data in self.context_rows()],
                         [("observation_interrupted", "invalid_context")] * 2)

    def test_invalid_inventory_resynchronizes_without_inferring_faint(self):
        self.receive(inventory(1, CAPTURED), context(1, "inventory_invalid", {"frame": 50}),
                     inventory(2, dict(CAPTURED, hp=0)))
        events = self.store.db.execute("SELECT type FROM events ORDER BY sequence").fetchall()
        self.assertEqual(events, [("INVENTORY_INITIALIZED",)] * 2)
        self.assertEqual(self.store.get_checkpoint()["party"][0]["hp"], 0)

    def test_restart_marks_stale_context_session_closed(self):
        session = self.store.start_session()
        self.store.record_context_event(session, 0, "context_started", {})
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as reopened:
            reopened.start_session()
            data, = reopened.db.execute("SELECT payload FROM context_events WHERE sequence=1").fetchone()
            self.assertEqual(json.loads(data), {"reason": "receiver_restarted"})

    def test_v2_db_migration_keeps_checkpoint_and_history(self):
        self.receive(inventory(1, CAPTURED))
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("DROP TABLE level_cap_findings")
            self.store.db.execute("DROP TABLE level_cap_stages")
            self.store.db.execute("DROP INDEX idx_context_continuity")
            self.store.db.execute("DROP TABLE capture_decisions")
            self.store.db.execute("DROP TABLE capture_zone_options")
            self.store.db.execute("DROP TABLE capture_opportunities")
            self.store.db.execute("DROP TABLE capture_zone_maps")
            self.store.db.execute("DROP TABLE permadeath_deaths")
            self.store.db.execute("DROP TABLE permadeath_runs")
            self.store.db.execute("DROP TABLE context_events")
            self.store.db.execute("PRAGMA user_version=2")
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.get_checkpoint()["party"][0]["pid"], CAPTURED["pid"])
            self.assertEqual(upgraded.db.execute("SELECT type FROM events").fetchall(),
                             [("INVENTORY_INITIALIZED",)])
            with self.assertRaises(ValueError):
                session, = upgraded.db.execute("SELECT id FROM sessions").fetchone()
                upgraded.record_context_event(session, 1, "inventory_invalid", {})
            self.assertEqual(upgraded.db.execute("SELECT COUNT(*) FROM context_events").fetchone(), (0,))

    def test_context_write_error_rolls_back_and_closes_session(self):
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_context BEFORE INSERT ON context_events
                WHEN NEW.type='encounter_result' BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE), inventory(2))
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")
        self.assertNotIn("encounter_result", [row[1] for row in self.context_rows()])

    def test_first_failed_encounter_is_shared_by_maps_and_survives_reconnect(self):
        self.store.configure_capture_zones({16: "shared", 17: "shared", 10: "oldale"})
        fled = dict(BATTLE_EXIT, outcome=4, raw_outcome=4, candidate_outcome=4, last_active_outcome=4)
        self.receive(context(1, "encounter_result",
                             dict(kind="encounter_result", capture_status="not_capture", battle=fled)))
        first = self.store.get_capture_opportunities()["shared"]
        self.assertEqual(first["status"], "failed")
        self.assertEqual(first["sequence"], 1)
        self.assertIsNone(first["pokemon_id"])

        capture = dict(CAPTURE, battle=dict(BATTLE_EXIT, encounter=dict(EVIDENCE, map_id=17)))
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", capture))
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as reopened:
            self.assertEqual(reopened.get_capture_opportunities()["shared"], first)
            self.assertEqual(reopened.get_capture_opportunities()["oldale"]["status"], "unobserved")
        self.assertEqual(sum(kind == "encounter_result" for _, kind, _, _ in self.context_rows()), 2)

    def test_first_confirmed_capture_links_to_the_context_event(self):
        self.store.configure_capture_zones({16: "route-101"})
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        opportunity = self.store.get_capture_opportunities()["route-101"]
        self.assertEqual(opportunity["status"], "captured")
        self.assertEqual(opportunity["pokemon_id"], "0000007B:0000002A")
        row = self.store.db.execute("SELECT type FROM context_events WHERE session_id=? AND sequence=?",
                                    (opportunity["session_id"], opportunity["sequence"])).fetchone()
        self.assertEqual(row, ("encounter_result",))

    def test_invalid_transfer_does_not_turn_into_a_later_first_capture(self):
        self.store.configure_capture_zones({16: "route-101"})
        uncertain = dict(CAPTURE, capture_status="unresolved", reason="invalid_inventory")
        self.receive(context(1, "encounter_result", uncertain))
        first = self.store.get_capture_opportunities()["route-101"]
        self.assertEqual(first["status"], "indeterminate")
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"], first)
        decision, = self.store.get_capture_decisions()
        self.assertEqual(decision["reason"], "first_opportunity_unresolved")

    def test_transport_closure_preserves_pending_encounter_after_idle(self):
        self.store.configure_capture_zones({16: "route-101"})
        self.receive(context(1, "context_state", BATTLE_STATE),
                     context(2, "context_state", dict(active=False, frame=100)))
        opportunity = self.store.get_capture_opportunities()["route-101"]
        self.assertEqual(opportunity["status"], "indeterminate")
        self.assertEqual(opportunity["sequence"], 3)
        self.assertEqual(self.context_rows()[-1][1], "observation_interrupted")

    def test_unmapped_or_unknown_location_leaves_zone_unobserved(self):
        self.store.configure_capture_zones({16: "route-101"})
        for encounter in (dict(EVIDENCE, map_id=17),
                          {key: value for key, value in EVIDENCE.items() if key not in ("map_id", "map_frame")}):
            capture = dict(CAPTURE, battle=dict(BATTLE_EXIT, encounter=encounter))
            self.receive(inventory(1, CAPTURED), context(1, "encounter_result", capture))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")

    def test_zone_configuration_is_prospective_and_immutable_per_run(self):
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        self.store.configure_capture_zones({16: "route-101", 17: "route-102"})
        self.store.configure_capture_zones({17: "route-102", 16: "route-101"})
        with self.assertRaises(ValueError):
            self.store.configure_capture_zones({16: "different"})
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        with closing(TrackerStorage(self.path, "another", "BPEE")) as other:
            self.assertEqual(other.get_capture_opportunities(), {})

    def test_zone_projection_failure_rolls_back_the_context_fact(self):
        self.store.configure_capture_zones({16: "route-101"})
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_opportunity BEFORE INSERT ON capture_opportunities
                BEGIN SELECT RAISE(ABORT, 'rule write failed'); END""")
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        self.assertNotIn("encounter_result", [kind for _, kind, _, _ in self.context_rows()])
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")

    def test_cli_loads_capture_zones_from_json(self):
        config = self.path.with_name("zones.json")
        config.write_text(json.dumps({"schema_version": 1, "game_code": "BPEE", "shiny_bonus": True,
                                      "dupes_clause": True,
                                      "zones": [{"id": "route-101", "maps": [16]}]}), encoding="utf-8")
        with (
            patch("apps.tracker.main.DATABASE_PATH", self.path),
            patch("apps.tracker.main.serve") as serve,
            patch("sys.argv", ["main.py", "--mode", "inventory", "--run", "context-test",
                               "--capture-zones", str(config)]),
            redirect_stdout(io.StringIO()),
        ):
            main()
        serve.assert_called_once()
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        shiny, captured = capture_in_battle(126, 0)
        self.receive(inventory(1, shiny), context(1, "encounter_result", captured))
        self.assertEqual(self.store.get_capture_decisions()[0]["status"], "exempt")
        self.assertEqual(self.store.db.execute("SELECT family_id FROM capture_family_claims").fetchall(), [(290,)])

    def test_v4_migration_keeps_permadeath_and_context(self):
        self.store.enable_permadeath()
        self.receive(context(1, "context_state", BATTLE_STATE), inventory(1, CAPTURED),
                     inventory(2, dict(CAPTURED, hp=0)))
        identity = "0000007B:0000002A"
        death = self.store.get_permadeath(identity)
        self.assertIsNotNone(death)
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("DROP TABLE level_cap_findings")
            self.store.db.execute("DROP TABLE level_cap_stages")
            self.store.db.execute("DROP INDEX idx_context_continuity")
            self.store.db.execute("DROP TABLE capture_decisions")
            self.store.db.execute("DROP TABLE capture_zone_options")
            self.store.db.execute("DROP TABLE capture_opportunities")
            self.store.db.execute("DROP TABLE capture_zone_maps")
            self.store.db.execute("PRAGMA user_version=4")
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.get_permadeath(identity), death)
            self.assertEqual(upgraded.get_capture_opportunities(), {})

    def test_later_distinct_capture_in_same_continuous_zone_is_a_violation(self):
        self.store.configure_capture_zones({16: "shared", 17: "shared"})
        pokemon, captured = capture_in_battle(86, 150)
        captured["battle"]["encounter"]["map_id"] = 17
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER), inventory(1, pokemon),
                     context(2, "encounter_result", captured))
        decision, = self.store.get_capture_decisions()
        self.assertEqual(decision["status"], "violation")
        self.assertEqual(decision["reason"], "opportunity_spent")
        self.assertEqual(decision["pokemon_id"], "0000007B:00000056")
        self.assertEqual(decision["first_sequence"], 1)
        self.assertEqual(decision["sequence"], 2)
        self.assertEqual(decision["first_session_id"], decision["session_id"])
        self.assertEqual(self.store.get_capture_opportunities()["shared"]["status"], "failed")
        self.receive(inventory(1, pokemon), context(1, "encounter_result", captured))
        decisions = self.store.get_capture_decisions()
        self.assertCountEqual([row["status"] for row in decisions], ["violation", "reobserved"])

    def test_continuity_loss_prevents_a_violation_for_a_new_identity(self):
        pokemon, captured = capture_in_battle(86, 150)
        self.store.configure_capture_zones({16: "route-101"})
        cut = context(2, "observation_interrupted", {"reason": "frame_gap"})
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER), cut,
                     inventory(1, pokemon), context(3, "encounter_result", captured))
        another, after_reconnect = capture_in_battle(87, 300)
        self.receive(inventory(1, another), context(1, "encounter_result", after_reconnect))
        self.assertEqual(len(self.store.get_capture_decisions()), 2)
        self.assertTrue(all(row["status"] == "indeterminate" and row["reason"] == "continuity_unverified"
                            for row in self.store.get_capture_decisions()))

    def test_overlapping_or_partial_battle_cannot_prove_a_later_encounter(self):
        self.store.configure_capture_zones({16: "route-101"})
        pokemon, overlapping = capture_in_battle(86, 25)
        another, partial = capture_in_battle(87, 150, partial=True)
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER), inventory(1, pokemon),
                     context(2, "encounter_result", overlapping), inventory(2, another),
                     context(3, "encounter_result", partial))
        self.assertEqual([row["status"] for row in self.store.get_capture_decisions()], ["indeterminate"] * 2)

    def test_rewind_recognizes_reobserved_identity(self):
        self.store.configure_capture_zones({16: "route-101"})
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE),
                     context(2, "observation_interrupted", {"reason": "frame_rewind"}),
                     inventory(2, CAPTURED), context(3, "encounter_result", CAPTURE))
        decision, = self.store.get_capture_decisions()
        self.assertEqual(decision["status"], "reobserved")
        self.assertEqual(decision["reason"], "same_provisional_identity")

    def test_second_distinct_capture_is_a_violation_after_a_first_capture(self):
        self.store.configure_capture_zones({16: "route-101"})
        pokemon, captured = capture_in_battle(86, 150)
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE),
                     inventory(2, CAPTURED, dict(pokemon, slot=2)), context(2, "encounter_result", captured))
        opportunity = self.store.get_capture_opportunities()["route-101"]
        decision, = self.store.get_capture_decisions()
        self.assertEqual(opportunity["pokemon_id"], "0000007B:0000002A")
        self.assertEqual(decision["status"], "violation")

    def test_shiny_bonus_leaves_the_regular_slot_for_a_non_shiny_encounter(self):
        self.store.configure_capture_zones({16: "route-101"}, shiny_bonus=True)
        shiny, captured = capture_in_battle(126, 0)
        self.receive(inventory(1, shiny), context(1, "encounter_result", captured))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER),
                     inventory(1, shiny), context(2, "encounter_result", captured))
        decisions = self.store.get_capture_decisions()
        self.assertEqual([decision["status"] for decision in decisions], ["exempt", "exempt"])
        self.assertTrue(all(decision["reason"] == "shiny_bonus" and decision["first_sequence"] is None
                            for decision in decisions))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "failed")

    def test_failed_shiny_only_leaves_the_slot_open_under_the_configured_clause(self):
        shiny_failed = deepcopy(FAILED_ENCOUNTER)
        shiny_failed["battle"]["encounter"]["opponents"][0].update(pid=126, ot_id=123)
        self.store.configure_capture_zones({16: "route-101"}, shiny_bonus=True)
        self.receive(context(1, "encounter_result", shiny_failed))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        with self.assertRaises(ValueError):
            self.store.configure_capture_zones({16: "route-101"})
        with closing(TrackerStorage(self.path, "strict", "BPEE")) as strict:
            strict.configure_capture_zones({16: "route-101"})
            self.store = strict
            self.receive(context(1, "encounter_result", shiny_failed))
            self.assertEqual(strict.get_capture_opportunities()["route-101"]["status"], "failed")

    def test_capture_decision_rolls_back_if_its_write_fails(self):
        self.store.configure_capture_zones({16: "route-101"})
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_decision BEFORE INSERT ON capture_decisions
                BEGIN SELECT RAISE(ABORT, 'decision write failed'); END""")
        pokemon, captured = capture_in_battle(86, 150)
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER),
                     inventory(1, pokemon), context(2, "encounter_result", captured))
        self.assertEqual(self.store.get_capture_decisions(), [])
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "failed")
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")
        self.assertEqual(sum(kind == "encounter_result" for _, kind, _, _ in self.context_rows()), 1)

    def test_v5_migration_preserves_first_opportunity_and_defaults_to_regular_policy(self):
        assignment = {16: "route-101"}
        self.store.configure_capture_zones(assignment)
        self.receive(context(1, "encounter_result", FAILED_ENCOUNTER))
        first = self.store.get_capture_opportunities()
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("DROP TABLE level_cap_findings")
            self.store.db.execute("DROP TABLE level_cap_stages")
            self.store.db.execute("DROP INDEX idx_context_continuity")
            self.store.db.execute("DROP TABLE capture_decisions")
            self.store.db.execute("DROP TABLE capture_zone_options")
            self.store.db.execute("PRAGMA user_version=5")
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.get_capture_opportunities(), first)
            self.assertEqual(upgraded.get_capture_decisions(), [])
            upgraded.configure_capture_zones(assignment)
            with self.assertRaises(ValueError):
                upgraded.configure_capture_zones(assignment, shiny_bonus=True)

    def test_fleeing_an_evolutionary_duplicate_leaves_the_zone_available(self):
        self.store.configure_capture_zones({16: "first", 17: "second"}, dupes_clause=True)
        wurmple, first = capture_in_battle(60, 0)
        _, silcoon = capture_in_battle(72, 140, species=291, map_id=17)
        fled = deepcopy(FAILED_ENCOUNTER)
        fled["battle"]["encounter"] = silcoon["battle"]["encounter"]
        for key in ("frame", "first_frame", "candidate_frame"):
            fled["battle"][key] = silcoon["battle"][key]
        self.receive(inventory(1, wurmple), context(1, "encounter_result", first),
                     context(2, "encounter_result", fled))
        decision, = self.store.get_capture_decisions()
        self.assertEqual((decision["status"], decision["reason"]), ("exempt", "duplicate_encounter"))
        self.assertEqual((decision["family_id"], decision["family_capture_sequence"]), (290, 1))
        self.assertIsNone(decision["pokemon_id"])
        self.assertEqual(self.store.get_capture_opportunities()["second"]["status"], "unobserved")

    def test_catching_a_duplicate_preserves_the_new_zones_opportunity(self):
        self.store.configure_capture_zones({16: "first", 17: "second"}, dupes_clause=True)
        wurmple, first = capture_in_battle(60, 0)
        dustox, duplicate = capture_in_battle(72, 140, species=294, map_id=17)
        torchic, allowed = capture_in_battle(82, 280, species=280, map_id=17)
        self.receive(inventory(1, wurmple), context(1, "encounter_result", first))
        self.receive(inventory(1, dustox), context(1, "encounter_result", duplicate))
        first_decision, = self.store.get_capture_decisions()
        self.assertEqual((first_decision["status"], first_decision["reason"]), ("violation", "duplicate_capture"))
        self.assertNotEqual(first_decision["session_id"], first_decision["family_capture_session_id"])
        self.assertEqual(self.store.get_capture_opportunities()["second"]["status"], "unobserved")
        self.receive(inventory(1, dustox), context(1, "encounter_result", duplicate),
                     inventory(2, torchic), context(2, "encounter_result", allowed))
        first_decision, repeated = self.store.get_capture_decisions()
        self.assertEqual(repeated["reason"], "duplicate_reobserved")
        self.assertEqual(self.store.get_capture_opportunities()["second"]["status"], "captured")

    def test_accepted_capture_still_counts_after_permadeath(self):
        self.store.enable_permadeath()
        self.store.configure_capture_zones({16: "first", 17: "second"}, dupes_clause=True)
        wurmple, first = capture_in_battle(60, 0)
        silcoon, second = capture_in_battle(72, 150, species=291, map_id=17)
        self.receive(context(1, "context_state", BATTLE_STATE), inventory(1, wurmple),
                     context(2, "encounter_result", first), inventory(2, dict(wurmple, hp=0)))
        self.assertIsNotNone(self.store.get_permadeath("0000007B:0000003C"))
        self.receive(inventory(1, silcoon), context(1, "encounter_result", second))
        self.assertEqual(self.store.get_capture_decisions()[0]["reason"], "duplicate_capture")

    def test_inventory_only_pokemon_and_invalid_captures_do_not_claim_a_family(self):
        self.store.configure_capture_zones({16: "first", 17: "second"}, dupes_clause=True)
        gift, invalid = capture_in_battle(86, 180, species=280)
        second, allowed = capture_in_battle(90, 340, species=281, map_id=17)
        self.receive(inventory(1, gift), context(1, "encounter_result", FAILED_ENCOUNTER),
                     context(2, "encounter_result", invalid))
        self.assertEqual(self.store.get_capture_decisions()[0]["reason"], "opportunity_spent")
        self.receive(inventory(1, second), context(1, "encounter_result", allowed))
        self.assertEqual(self.store.get_capture_opportunities()["second"]["status"], "captured")
        self.assertEqual(self.store.db.execute("SELECT family_id FROM capture_family_claims").fetchall(), [(280,)])

    def test_shiny_bonus_takes_precedence_and_its_capture_claims_the_family(self):
        self.store.configure_capture_zones({16: "first", 17: "second"}, shiny_bonus=True, dupes_clause=True)
        shiny, first = capture_in_battle(126, 0)
        another_shiny, second = capture_in_battle(125, 160, species=291, map_id=17)
        regular, third = capture_in_battle(80, 320, species=294, map_id=17)
        self.receive(inventory(1, shiny), context(1, "encounter_result", first),
                     inventory(2, another_shiny), context(2, "encounter_result", second),
                     inventory(3, regular), context(3, "encounter_result", third))
        decisions = self.store.get_capture_decisions()
        self.assertEqual([row["reason"] for row in decisions], ["shiny_bonus", "shiny_bonus", "duplicate_capture"])
        self.assertEqual(decisions[-1]["family_capture_sequence"], 1)
        self.assertEqual({row["status"] for row in self.store.get_capture_opportunities().values()}, {"unobserved"})

    def test_disabled_clause_keeps_the_existing_zone_policy(self):
        self.store.configure_capture_zones({16: "first", 17: "second"})
        first, one = capture_in_battle(60, 0)
        second, two = capture_in_battle(72, 150, species=291, map_id=17)
        self.receive(inventory(1, first), context(1, "encounter_result", one),
                     inventory(2, second), context(2, "encounter_result", two))
        self.assertEqual(self.store.get_capture_decisions(), [])
        self.assertEqual({row["status"] for row in self.store.get_capture_opportunities().values()}, {"captured"})

    def test_capture_and_opportunity_roll_back_if_family_claim_cannot_be_saved(self):
        self.store.configure_capture_zones({16: "route-101"}, dupes_clause=True)
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_claim BEFORE INSERT ON capture_family_claims
                BEGIN SELECT RAISE(ABORT, 'family claim write failed'); END""")
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        self.assertEqual(self.store.get_capture_opportunities()["route-101"]["status"], "unobserved")
        self.assertEqual(self.context_rows()[-1][3]["reason"], "database_error")
        self.assertNotIn("encounter_result", [kind for _, kind, _, _ in self.context_rows()])

    def test_v7_migration_leaves_configured_runs_on_their_previous_policy(self):
        assignment = {16: "route"}
        self.store.configure_capture_zones(assignment)
        self.receive(inventory(1, CAPTURED), context(1, "encounter_result", CAPTURE))
        opportunities = self.store.get_capture_opportunities()
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("PRAGMA user_version=7")
        self.store.close()
        with closing(TrackerStorage(self.path, "context-test", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.get_capture_opportunities(), opportunities)
            self.assertEqual(upgraded.db.execute("SELECT COUNT(*) FROM capture_family_claims").fetchone(), (0,))
            upgraded.configure_capture_zones(assignment)
            with self.assertRaises(ValueError):
                upgraded.configure_capture_zones(assignment, dupes_clause=True)
