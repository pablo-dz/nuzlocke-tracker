"""Receive a headless mGBA replay on the bridge's loopback port and verify a temporary database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
import socket
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.tracker.main import HOST, handle_inventory_connection
from apps.tracker.storage import TrackerStorage


EXPECTED = {
    "wild-capture": ("confirmed", "party"),
    "wild-capture-retry": ("confirmed", "party"),
    "wild-capture-to-pc": ("confirmed", "box"),
    "wild-capture-alternate-ot": ("unresolved", "invalid_inventory"),
    "trainer-victory": ("not_capture", None),
    "battle-interruptions": None,
}


def receive(listener, database, timeout):
    with closing(TrackerStorage(database, "headless-context", "BPEE")) as storage:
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
        if expected is None:
            assert not encounters
            assert {"reset", "savestate_loaded", "frame_gap", "frame_rewind",
                    "callback_unavailable"} <= losses, losses
        else:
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
    print(f"TCP + SQLite verified for {scenario} ({len(events)} durable context events)", flush=True)


@contextmanager
def bridge_receiver(workdir, timeout=30):
    database = workdir / "tracker.sqlite3"
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as executor:
        listener.bind((HOST, 0))
        listener.listen(1)
        listener.settimeout(timeout)
        future = executor.submit(receive, listener, database, timeout)
        yield database, listener.getsockname()[1]
        future.result()
