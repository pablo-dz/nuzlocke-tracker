"""Regression coverage for explicit creation, listing and resumption of runs."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from apps.tracker.main import INVENTORY_PORT, main, prepare_mgba_script
from apps.tracker.storage import SCHEMA, TrackerStorage, encode
from test_game_context import BATTLE_STATE, CAPTURE
from test_inventory_storage import mon, snapshot


class LocalRunTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "private #1" / "tracker.sqlite3"

    def invoke_cli(self, *args):
        output = StringIO()
        with (patch("sys.argv", ["tracker", "--database", str(self.path), *args]),
              patch("apps.tracker.main.serve") as serve, redirect_stdout(output)):
            main()
        return output.getvalue(), serve

    def test_listing_and_resuming_missing_database_do_not_create_files(self):
        output, serve = self.invoke_cli("--list-runs")
        self.assertIn("No saved runs", output)
        serve.assert_not_called()
        with self.assertRaisesRegex(ValueError, "No saved runs"):
            TrackerStorage(self.path, "missing", "BPEE", run_mode="resume")
        self.assertFalse(self.path.parent.exists())

    def test_listing_legacy_database_does_not_migrate_it(self):
        self.path.parent.mkdir()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO runs VALUES (?, ?, ?)", ("legacy", "BPEE", "2026-12-09T00:00:00Z"))
        output, serve = self.invoke_cli("--list-runs")
        self.assertIn("legacy | BPEE", output)
        self.assertIn("Last snapshot: not yet recorded", output)
        serve.assert_not_called()
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (0,))

    def test_wrong_run_actions_preserve_saved_configuration(self):
        with closing(TrackerStorage(self.path, "saved", "BPEE", run_mode="start")) as storage:
            before = storage.get_run_summary()
        with self.assertRaisesRegex(ValueError, "Run already exists"):
            TrackerStorage(self.path, "saved", "BPEE", run_mode="start", initial_rules={"permadeath": True})
        with self.assertRaisesRegex(ValueError, "Unknown run"):
            TrackerStorage(self.path, "typo", "BPEE", run_mode="resume")
        self.assertEqual([run["run_id"] for run in TrackerStorage.list_runs(self.path)], ["saved"])
        with closing(TrackerStorage(self.path, "saved", "BPEE", run_mode="resume")) as storage:
            self.assertEqual(storage.get_run_summary(), before)

    def test_failed_initial_rules_roll_back_new_run_and_earlier_rules(self):
        with patch.object(TrackerStorage, "_configure_level_caps", side_effect=sqlite3.IntegrityError):
            with self.assertRaises(sqlite3.IntegrityError):
                TrackerStorage(self.path, "retry", "BPEE", run_mode="start", initial_rules={
                    "permadeath": True, "level_caps": {(0, False): 8},
                })
        self.assertEqual(TrackerStorage.list_runs(self.path), [])
        with closing(TrackerStorage(self.path, "retry", "BPEE", run_mode="start")) as storage:
            self.assertFalse(storage.get_run_summary()["permadeath"])

    def test_cli_resume_uses_saved_rules_and_reports_historical_snapshot(self):
        zones_path = self.path.parent.parent / "zones.json"
        zones_path.write_text(json.dumps({"schema_version": 1, "game_code": "BPEE", "dupes_clause": True,
                                          "zones": [{"id": "route-101", "maps": [16]}]}), encoding="utf-8")
        output, serve = self.invoke_cli("--start", "emerald", "--permadeath", "--capture-zones", str(zones_path))
        self.assertIn("No snapshot recorded yet", output)
        serve.assert_called_once()
        self.assertEqual(serve.call_args.args[0], INVENTORY_PORT)
        zones_path.unlink()
        with closing(TrackerStorage(self.path, "emerald", "BPEE", run_mode="resume")) as storage:
            session = storage.start_session()
            storage.record(session, snapshot(1, [mon()]), [])
            storage.end_session(session)
        output, serve = self.invoke_cli("--resume", "emerald")
        self.assertIn("Last stored snapshot: #1", output)
        self.assertIn("Permadeath: True | Capture zones: 1", output)
        self.assertIn("Dupes clause: True", output)
        self.assertIn("Awaiting a fresh inventory snapshot", output)
        serve.assert_called_once()
        self.assertEqual(serve.call_args.args[0], INVENTORY_PORT)
        summary, = TrackerStorage.list_runs(self.path)
        self.assertEqual(summary["last_sequence"], 1)
        self.assertIsNotNone(summary["last_snapshot_at"])

    def test_classic_profile_persists_rules(self):
        output, serve = self.invoke_cli("--start", "classic", "--rules", "classic")
        serve.assert_called_once()
        self.assertIn("Permadeath: True | Capture zones: 77", output)
        self.assertIn("Shiny bonus: True | Dupes clause: True | Level cap stages: 0", output)
        with closing(TrackerStorage(self.path, "classic", "BPEE", run_mode="resume")) as storage:
            assignments = dict(storage.db.execute(
                "SELECT map_id, zone_id FROM capture_zone_maps WHERE run_id=?", ("classic",)))
            self.assertEqual(len(assignments), 142)
            self.assertEqual([assignments[i] for i in range(16, 50)],
                             [f"route-{i}" for i in range(101, 135)])
            self.assertEqual(assignments[6155], "petalburg-woods")
            self.assertEqual({assignments[i] for i in range(6151, 6155)}, {"granite-cave"})
            self.assertEqual(assignments[6159], assignments[6166])
            self.assertNotEqual(assignments[39], assignments[50])
            self.assertNotIn(6656, assignments)  # Safari battle format is not supported.
            self.assertEqual(storage.get_level_cap_stages(), {})

    def test_hardcore_profile_resumes_without_reloading_files(self):
        output, serve = self.invoke_cli("--start", "hardcore", "--rules", "hardcore")
        serve.assert_called_once()
        self.assertIn("Level cap stages: 9", output)
        expected = {(2 ** i - 1, False): cap for i, cap in enumerate(
            (15, 19, 24, 29, 31, 33, 42, 46, 58))}
        with closing(TrackerStorage(self.path, "hardcore", "BPEE", run_mode="resume")) as storage:
            self.assertEqual(storage.get_level_cap_stages(), expected)
        with (patch("apps.tracker.main.load_capture_zones", side_effect=AssertionError),
              patch("apps.tracker.main.load_level_caps", side_effect=AssertionError)):
            output, serve = self.invoke_cli("--resume", "hardcore")
        self.assertIn("Permadeath: True | Capture zones: 77", output)
        self.assertIn("Level cap stages: 9", output)
        serve.assert_called_once()

    def test_profiles_require_start_without_custom_options(self):
        for args in (("--resume", "run"), ("--run", "run", "--mode", "inventory"),
                     ("--list-runs",), ("--start", "run", "--permadeath"),
                     ("--start", "run", "--capture-zones", "custom.json"),
                     ("--start", "run", "--level-caps", "custom.json")):
            with self.subTest(args=args), redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit):
                self.invoke_cli(*args, "--rules", "classic")
            self.assertIn("--rules", errors.getvalue())
            self.assertFalse(self.path.exists())

    def test_invalid_profile_data_does_not_create_run(self):
        with (patch("apps.tracker.main.load_level_caps", side_effect=ValueError("invalid stages")),
              redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit)):
            self.invoke_cli("--start", "run", "--rules", "hardcore")
        self.assertIn("Invalid level caps", errors.getvalue())
        self.assertFalse(self.path.exists())

    def test_start_and_resume_prepare_mgba_script_without_rewriting_it(self):
        output, serve = self.invoke_cli("--start", "save")
        script = self.path.parent / "connect-mgba.lua"
        self.assertIn(str(script), output)
        self.assertIn('dofile(scripts .. "/inventory_bridge.lua")', script.read_text())
        self.assertIn('package.path = scripts .. "/?.lua;" .. package.path', script.read_text())
        before = script.stat().st_mtime_ns
        output, serve = self.invoke_cli("--resume", "save")
        self.assertIn(str(script), output)
        self.assertEqual(script.stat().st_mtime_ns, before)
        serve.assert_called_once()

    def test_generated_script_handles_lua_long_string_delimiters(self):
        self.path.parent.mkdir()
        root = self.path.parent / 'Pokémon "test" ]] ]=]'
        with patch("apps.tracker.main.PROJECT_ROOT", root):
            script = prepare_mgba_script(self.path)
        self.assertIn(f"local scripts = [==[{root.as_posix()}/integrations/mgba]==]", script.read_text())

    def test_custom_script_is_not_overwritten(self):
        self.path.parent.mkdir()
        script = self.path.parent / "connect-mgba.lua"
        script.write_text("-- Custom loader\n")
        with redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit):
            self.invoke_cli("--start", "save")
        self.assertIn("Refusing to overwrite a custom script", errors.getvalue())
        self.assertEqual(script.read_text(), "-- Custom loader\n")
        self.assertEqual([run["run_id"] for run in TrackerStorage.list_runs(self.path)], ["save"])

    def test_queries_do_not_prepare_mgba_script(self):
        with closing(TrackerStorage(self.path, "save", "BPEE", run_mode="start")):
            pass
        for args in (("--list-runs",), ("--inspect", "save"), ("--review", "save")):
            self.invoke_cli(*args)
        self.assertFalse((self.path.parent / "connect-mgba.lua").exists())

    def test_cli_rejects_new_rules_at_resume(self):
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as result:
            self.invoke_cli("--resume", "emerald", "--permadeath")
        self.assertEqual(result.exception.code, 2)
        self.assertIn("--resume uses the stored rule configuration", errors.getvalue())
        self.assertFalse(self.path.exists())

    def test_inspect_distinguishes_inventory_and_progress_observation_times(self):
        with closing(TrackerStorage(self.path, "emerald", "BPEE")) as storage:
            session = storage.start_session()
            with patch("apps.tracker.storage.utc_now", side_effect=[
                    "2026-12-10T01:00:00+00:00", "2026-12-10T02:00:00+00:00", "2026-12-10T03:00:00+00:00"]):
                storage.record(session, snapshot(1, [mon()], [mon(pid=2, box=2, slot=9)]), [])
                storage.record_context_event(session, 1, "progress_observed", {"badge_mask": 5, "league_cleared": True})
                storage.record(session, snapshot(2, [mon(pid=3, slot=4, is_egg=True)],
                                                 [mon(pid=4, box=3, slot=5)]), [])
            storage.end_session(session)
        before = self.path.read_bytes()
        output, serve = self.invoke_cli("--inspect", "emerald")
        serve.assert_not_called()
        self.assertIn("Last stored snapshot: #2 at 2026-12-10T03:00:00+00:00", output)
        self.assertIn("Party (1)\n  party slot 4 | Egg (", output)
        self.assertIn("PC (1)\n  box 3, slot 5 | Torchic [00000064:00000004] | Level 8 |", output)
        self.assertIn("Not observed in last snapshot (2)\n  last known party slot 1 |", output)
        self.assertIn("last known box 2, slot 9 |", output)
        self.assertEqual(output.count("Seen: 2026-12-10T01:00:00+00:00"), 2)
        self.assertEqual(output.count("Seen: 2026-12-10T03:00:00+00:00"), 2)
        self.assertIn("Saved progress at 2026-12-10T02:00:00+00:00", output)
        self.assertIn("Badges: 2/8 (mask 0x05) | League cleared: yes", output)
        self.assertEqual(self.path.read_bytes(), before)

    def test_inspect_preserves_legacy_data_and_reports_pc_as_unsampled(self):
        self.path.parent.mkdir()
        seen = "2026-12-10T01:00:00+00:00"
        pokemon = mon()
        checkpoint = dict(schema_version=1, type="party_snapshot", game_code="BPEE", sequence=1, party=[pokemon])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO runs VALUES (?, ?, ?)", ("legacy", "BPEE", seen))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", ("s", "legacy", seen, seen))
            db.execute("INSERT INTO pokemon VALUES (?, ?, ?, ?, ?, ?, ?)",
                       ("legacy", "00000064:00000001", 280, 1, encode(pokemon), seen, seen))
            db.execute("INSERT INTO checkpoints VALUES (?, ?, ?, ?, ?)", ("legacy", "s", 1, seen, encode(checkpoint)))
        before = self.path.read_bytes()
        output, serve = self.invoke_cli("--inspect", "legacy")
        serve.assert_not_called()
        self.assertIn("Party (1)\n  party slot 1 |", output)
        self.assertIn("PC: not sampled by this snapshot", output)
        self.assertIn("Progress: no observation recorded yet", output)
        self.assertEqual(self.path.read_bytes(), before)

    def test_inspect_empty_run_and_unknown_run(self):
        with closing(TrackerStorage(self.path, "empty", "BPEE")):
            pass
        output, serve = self.invoke_cli("--inspect", "empty")
        serve.assert_not_called()
        self.assertIn("Inventory: no snapshot recorded yet", output)
        self.assertIn("Progress: no observation recorded yet", output)
        errors = StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit) as result:
            self.invoke_cli("--inspect", "typo")
        self.assertEqual(result.exception.code, 2)
        self.assertIn("Unknown run: typo", errors.getvalue())
        self.assertEqual([run["run_id"] for run in TrackerStorage.list_runs(self.path)], ["empty"])

    def test_inspect_reads_one_database_snapshot_while_receiver_writes(self):
        with (closing(TrackerStorage(self.path, "emerald", "BPEE")) as writer,
              closing(TrackerStorage(self.path, "emerald", "BPEE", run_mode="inspect")) as reader):
            session = writer.start_session()
            writer.record(session, snapshot(1, [mon()]), [])
            writer.record_context_event(session, 1, "progress_observed", {"badge_mask": 0, "league_cleared": False})
            read_inventory = reader.get_inventory

            def update_during_read():
                writer.record(session, snapshot(2, [], [mon(box=1)]), [])
                writer.record_context_event(session, 2, "progress_observed", {"badge_mask": 1, "league_cleared": False})
                return read_inventory()

            with patch.object(reader, "get_inventory", side_effect=update_during_read):
                checkpoint, inventory, progress = reader.get_saved_observations()
            self.assertEqual(checkpoint["sequence"], 1)
            self.assertEqual(inventory[0]["location"]["type"], "party")
            self.assertEqual(progress["badge_mask"], 0)
            checkpoint, inventory, progress = reader.get_saved_observations()
            self.assertEqual(checkpoint["sequence"], 2)
            self.assertEqual(inventory[0]["location"]["type"], "box")
            self.assertEqual(progress["badge_mask"], 1)

    def test_review_keeps_both_indeterminate_sources_in_an_older_database(self):
        with closing(TrackerStorage(self.path, "emerald", "BPEE")) as storage:
            storage.configure_capture_zones({16: "route-101"})
            first = storage.start_session()
            storage.record_context_event(first, 1, "observation_interrupted", {
                "reason": "frame_gap", "encounter": BATTLE_STATE["encounter"],
            })
            second = storage.start_session()
            storage.record_context_event(second, 1, "encounter_result", CAPTURE, "0000007B:0000002A")
            with storage.db:
                storage.db.execute("DROP TABLE capture_duplicate_evidence")
                storage.db.execute("DROP TABLE capture_family_claims")
                storage.db.execute("DROP TABLE duplicate_clause_runs")
                storage.db.execute("PRAGMA user_version=7")
        before = self.path.read_bytes()
        output, serve = self.invoke_cli("--review", "emerald")
        serve.assert_not_called()
        self.assertIn("Capture opportunity | route-101 | Observation interrupted (frame_gap) | "
                      f"session {first}, context #1", output)
        self.assertIn(f"session {second}, context #1 | First opportunity: session {first}, context #1", output)
        self.assertIn("INDETERMINATE | Capture | route-101 | [0000007B:0000002A]", output)
        self.assertNotIn("VIOLATION", output)
        self.assertEqual(self.path.read_bytes(), before)

    def test_review_empty_run_has_no_findings_and_no_receiver(self):
        with closing(TrackerStorage(self.path, "empty", "BPEE")) as storage:
            storage.enable_permadeath()
            storage.configure_capture_zones({16: "route-101"})
        output, serve = self.invoke_cli("--review", "empty")
        serve.assert_not_called()
        self.assertIn("No saved rule findings", output)
