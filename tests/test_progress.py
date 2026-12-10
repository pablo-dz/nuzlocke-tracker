"""Validate progress observations through the context receiver and SQLite."""

import io
import json
import socket
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path

from apps.tracker.game_context import validate_context
from apps.tracker.main import handle_inventory_connection
from apps.tracker.storage import TrackerStorage


def context(sequence, kind, data):
    return dict(schema_version=3, type="game_context", game_code="BPEE",
                sequence=sequence, kind=kind, data=data)


def field(sequence, frame, progress=None, active=False):
    data = dict(frame=frame, active=active)
    if progress is not None:
        data["progress"] = progress
    return context(sequence, "context_state", data)


def badge_state(mask, cleared=False):
    return dict(badge_mask=mask, league_cleared=cleared)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "tracker.sqlite3"
        self.store = self.enterContext(closing(TrackerStorage(self.path, "progress", "BPEE")))

    def receive(self, *messages):
        payload = b"".join((json.dumps(message) + "\n").encode() for message in messages)
        sender, receiver = socket.socketpair()
        with sender, receiver, redirect_stdout(io.StringIO()):
            sender.sendall(payload)
            sender.shutdown(socket.SHUT_WR)
            handle_inventory_connection(receiver, self.store)

    def events(self):
        return [(kind, json.loads(data)) for kind, data in self.store.db.execute(
            "SELECT type,payload FROM context_events WHERE type LIKE 'progress_%' ORDER BY sequence")]

    def test_validate_only_field_observations_with_bounded_flags(self):
        self.assertNotIn("progress", validate_context(field(1, 15), None)[2])
        self.assertIs(validate_context(field(1, 15, False), None)[2]["progress"], False)
        for progress in (badge_state(-1), badge_state(256), badge_state(True), badge_state(1, 1), []):
            with self.subTest(progress=progress), self.assertRaises(ValueError):
                validate_context(field(1, 15, progress), None)
        with self.assertRaises(ValueError):
            validate_context(field(1, 15, badge_state(1), active=True), None)

    def test_stable_changes_are_durable_and_rewind_starts_new_baseline(self):
        self.receive(field(1, 5, badge_state(0)), field(2, 6, badge_state(0)),
                     field(3, 15, badge_state(5)), field(4, 18),
                     context(5, "observation_interrupted", {"reason": "frame_rewind", "frame": 8}),
                     field(6, 10, badge_state(1)))
        self.assertEqual(
            [(event["badge_mask"], event["transition"]) for _, event in self.events()],
            [(0, "baseline"), (5, "changed"), (1, "baseline")],
        )
        with closing(TrackerStorage(self.path, "progress", "BPEE")) as reopened:
            self.assertEqual(reopened.get_progress()["badge_mask"], 1)
            self.assertFalse(reopened.get_progress()["current"])

    def test_regression_and_unavailable_are_explicit(self):
        self.receive(field(1, 5, badge_state(255, True)), field(2, 9, badge_state(127, False)),
                     field(3, 10, False), field(4, 12, False), field(5, 16, badge_state(127)))
        initial, lowered, unavailable, recovered = self.events()
        self.assertTrue(initial[1]["league_cleared"])
        self.assertEqual(lowered[1]["transition"], "regressed")
        self.assertEqual(unavailable, ("progress_unavailable", {"frame": 10}))
        self.assertEqual(recovered[1]["transition"], "baseline")

    def test_query_distinguishes_valid_observation_from_loss_and_session_end(self):
        self.assertIsNone(self.store.get_progress())
        session = self.store.start_session()
        self.store.record_context_event(session, 1, "progress_observed", dict(badge_state(4), frame=1))
        self.assertTrue(self.store.get_progress()["current"])
        self.store.record_context_event(session, 2, "progress_unavailable", {"frame": 2})
        self.assertFalse(self.store.get_progress()["current"])
        self.store.record_context_event(session, 3, "progress_observed", dict(badge_state(0), frame=3))
        self.assertTrue(self.store.get_progress()["current"])
        self.store.record_context_event(session, 4, "observation_interrupted", {"reason": "reset"})
        self.assertFalse(self.store.get_progress()["current"])
        self.store.record_context_event(session, 5, "progress_observed", dict(badge_state(0), frame=1))
        self.assertTrue(self.store.get_progress()["current"])
        self.store.end_session(session)
        progress = self.store.get_progress()
        self.assertFalse(progress["current"])
        self.assertEqual(progress["badge_mask"], 0)
        with closing(TrackerStorage(self.path, "another", "BPEE")) as other:
            self.assertIsNone(other.get_progress())
