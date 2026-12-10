"""Policy, transport and durable evidence tests for level caps."""

import io
import json
import socket
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from apps.tracker.level_caps import parse_level_caps
from apps.tracker.main import handle_inventory_connection, main
from apps.tracker.storage import SCHEMA_VERSION, TrackerStorage


POKEMON = dict(pid=42, ot_id=12, species=280, slot=1, hp=12, max_hp=12, moves=[1, 0, 0, 0])
IDENTITY = "0000000C:0000002A"
CONFIG = {
    "schema_version": 1, "game_code": "BPEE",
    "stages": [{"badge_mask": 0, "league_cleared": False, "cap": 8}],
}


def snapshot(sequence, level=None, *, boxed=False):
    p = dict(POKEMON, level=level)
    return dict(schema_version=2, type="inventory_snapshot", game_code="BPEE", sequence=sequence,
                party=[p] if level is not None and not boxed else [],
                storage=[dict(p, box=1)] if boxed else [])


def context(sequence, kind, data):
    return dict(schema_version=3, type="game_context", game_code="BPEE", sequence=sequence,
                kind=kind, data=data)


def progress(sequence, mask=0, cleared=False):
    sample = False if mask is None else dict(badge_mask=mask, league_cleared=cleared)
    return context(sequence, "context_state", dict(active=False, frame=sequence * 10, progress=sample))


class LevelCapTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "tracker.sqlite3"
        self.store = self.enterContext(closing(TrackerStorage(self.path, "caps", "BPEE")))

    def receive(self, *messages):
        payload = b"".join((json.dumps(message) + "\n").encode() for message in messages)
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()) as output:
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver, self.store)
            return output.getvalue()

    def test_configuration_validates_exact_stages(self):
        stage = dict(badge_mask=5, league_cleared=True, cap=60)
        self.assertEqual(parse_level_caps(dict(CONFIG, stages=[*CONFIG["stages"], stage]), "BPEE"),
                         {(0, False): 8, (5, True): 60})
        for invalid in (dict(stage, badge_mask=-1), dict(stage, cap=101), dict(stage, cap=True),
                        dict(stage, league_cleared=1), dict(stage, badge_mask=256)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_level_caps(dict(CONFIG, stages=[invalid]), "BPEE")
        with self.assertRaises(ValueError):
            parse_level_caps(dict(CONFIG, stages=[stage, stage]), "BPEE")

    def test_crossing_requires_a_strict_increase_past_the_cap_and_links_evidence(self):
        self.store.configure_level_caps({(0, False): 8})
        output = self.receive(progress(1), snapshot(1, 7), snapshot(2, 8), snapshot(3, 9), snapshot(4, 10))
        finding, = self.store.get_level_cap_findings()
        self.assertEqual((finding["status"], finding["level"], finding["cap"]), ("violation", 9, 8))
        self.assertEqual(finding["pokemon_id"], IDENTITY)
        self.assertEqual(finding["progress_sequence"], 1)
        self.assertEqual(finding["inventory_sequence"], 3)
        kind, raw = self.store.db.execute(
            "SELECT type,payload FROM events WHERE id=?", (finding["level_event_id"],)).fetchone()
        self.assertEqual(kind, "POKEMON_LEVEL_CHANGED")
        self.assertEqual(json.loads(raw)["data"], {"before": 8, "after": 9})
        self.assertEqual(output.count("[RULE] LEVEL CAP VIOLATION"), 1)

    def test_already_above_and_return_from_pc_are_review_only(self):
        self.store.configure_level_caps({(0, False): 8})
        output = self.receive(progress(1), snapshot(1, 11), snapshot(2, 12),
                              snapshot(3, 12, boxed=True), snapshot(4, 12))
        findings = self.store.get_level_cap_findings()
        self.assertEqual([(row["status"], row["level"], row["level_event_id"]) for row in findings],
                         [("review", 11, None), ("review", 12, None)])
        self.assertEqual(output.count("[RULE] LEVEL CAP REVIEW"), 2)

    def test_unavailable_unconfigured_and_rewound_stages_do_not_impute_a_crossing(self):
        self.store.configure_level_caps({(0, False): 8})
        rewind = context(5, "observation_interrupted", {"reason": "frame_rewind"})
        self.receive(progress(1), snapshot(1, 8), progress(2, None), snapshot(2, 9),
                     progress(3, 1), snapshot(3, 10),
                     progress(4), snapshot(4, 8), rewind, snapshot(5, 10),
                     progress(6), snapshot(6, 10))
        finding, = self.store.get_level_cap_findings()
        self.assertEqual((finding["status"], finding["inventory_sequence"], finding["progress_sequence"]),
                         ("review", 6, 6))

    def test_badge_mask_change_uses_the_new_stage_without_retroactive_infractions(self):
        self.store.configure_level_caps({(0, False): 8, (1, False): 12, (1, True): 20})
        self.receive(progress(1), snapshot(1, 8), progress(2, 1), snapshot(2, 9),
                     snapshot(3, 12), snapshot(4, 13), progress(3, 1, True), snapshot(5, 13))
        finding, = self.store.get_level_cap_findings()
        self.assertEqual((finding["status"], finding["level"], finding["cap"]), ("violation", 13, 12))

    def test_gap_and_reconnection_only_report_overlevel_as_review(self):
        self.store.configure_level_caps({(0, False): 8})
        self.receive(progress(1), snapshot(1, 8), snapshot(3, 9))
        self.receive(progress(1), snapshot(1, 9))
        self.assertEqual([row["status"] for row in self.store.get_level_cap_findings()], ["review", "review"])

    def test_inventory_loss_requires_new_evidence_and_does_not_repeat_a_review(self):
        self.store.configure_level_caps({(0, False): 8})
        self.receive(progress(1), snapshot(1, 8), context(2, "inventory_invalid", {"frame": 12}),
                     snapshot(2, 9), context(3, "inventory_invalid", {"frame": 15}), snapshot(3, 9))
        finding, = self.store.get_level_cap_findings()
        self.assertEqual((finding["status"], finding["inventory_sequence"]), ("review", 2))

    def test_failed_finding_write_rolls_back_level_event_and_checkpoint(self):
        self.store.configure_level_caps({(0, False): 8})
        with self.store.db:
            self.store.db.execute("""CREATE TRIGGER fail_cap BEFORE INSERT ON level_cap_findings
                BEGIN SELECT RAISE(ABORT, 'finding write failed'); END""")
        output = self.receive(progress(1), snapshot(1, 8), snapshot(2, 9))
        self.assertIn("Database write failed", output)
        self.assertEqual(self.store.get_level_cap_findings(), [])
        self.assertEqual(self.store.get_checkpoint()["sequence"], 1)
        self.assertIsNone(self.store.db.execute(
            "SELECT 1 FROM events WHERE type='POKEMON_LEVEL_CHANGED'").fetchone())

    def test_cli_is_opt_in_and_configuration_persists_per_run(self):
        self.receive(progress(1), snapshot(1, 8), snapshot(2, 9))
        self.assertEqual(self.store.get_level_cap_findings(), [])
        config = self.path.with_name("caps.json")
        config.write_text(json.dumps(CONFIG), encoding="utf-8")
        with (
            patch("apps.tracker.main.DATABASE_PATH", self.path),
            patch("apps.tracker.main.serve") as serve,
            patch("sys.argv", ["main.py", "--mode", "inventory", "--run", "caps", "--level-caps", str(config)]),
            redirect_stdout(io.StringIO()),
        ):
            main()
        serve.assert_called_once()
        self.assertEqual(self.store.get_level_cap_findings(), [])
        self.store.configure_level_caps({(0, False): 8})
        with self.assertRaises(ValueError):
            self.store.configure_level_caps({(0, False): 9})
        with closing(TrackerStorage(self.path, "another", "BPEE")) as other:
            self.assertEqual(other.get_level_cap_stages(), {})

    def test_cli_rejects_mixed_rule_options_without_partially_enabling_rules(self):
        self.store.configure_level_caps({(0, False): 8})
        caps = self.path.with_name("caps.json")
        caps.write_text(json.dumps(dict(CONFIG, stages=[dict(CONFIG["stages"][0], cap=9)])), encoding="utf-8")
        zones = self.path.with_name("zones.json")
        zones.write_text(json.dumps({"schema_version": 1, "game_code": "BPEE",
                                    "zones": [{"id": "route-101", "maps": [16]}]}), encoding="utf-8")
        args = ["main.py", "--mode", "inventory", "--run", "caps", "--permadeath",
                "--capture-zones", str(zones), "--level-caps", str(caps)]
        with (
            patch("apps.tracker.main.DATABASE_PATH", self.path),
            patch("apps.tracker.main.serve") as serve,
            patch("sys.argv", args),
            redirect_stdout(io.StringIO()),
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit) as error,
        ):
            main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn("Level caps are already configured differently", stderr.getvalue())
        serve.assert_not_called()
        self.assertEqual(self.store.get_level_cap_stages(), {(0, False): 8})
        self.assertEqual(self.store.get_capture_opportunities(), {})
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM permadeath_runs").fetchone())

    def test_migration_from_v6_keeps_progress_and_inventory(self):
        self.receive(progress(1), snapshot(1, 8))
        with self.store.db:
            self.store.db.execute("DROP TABLE capture_duplicate_evidence")
            self.store.db.execute("DROP TABLE capture_family_claims")
            self.store.db.execute("DROP TABLE duplicate_clause_runs")
            self.store.db.execute("DROP TABLE level_cap_findings")
            self.store.db.execute("DROP TABLE level_cap_stages")
            self.store.db.execute("PRAGMA user_version=6")
        self.store.close()
        with closing(TrackerStorage(self.path, "caps", "BPEE")) as upgraded:
            self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone(), (SCHEMA_VERSION,))
            self.assertEqual(upgraded.get_progress()["badge_mask"], 0)
            self.assertEqual(upgraded.get_checkpoint()["sequence"], 1)
            self.assertEqual(upgraded.get_level_cap_stages(), {})
