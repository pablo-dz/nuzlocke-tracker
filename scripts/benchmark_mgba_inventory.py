#!/usr/bin/env python3
"""Measure headless mGBA, tracker payloads and room sync on an isolated inventory."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from check_mgba_bridge import receive_connection, room_http_server, room_request, wait_for_room_cursor
from run_mgba_experiment import EMERALD_SHA1, LOCAL, ROOT, SCRIPTS, STATES

from apps.rooms.storage import RoomStore
from apps.tracker.room_client import RoomClient, background_sync
from apps.tracker.room_sync import enroll_run, read_batch
from apps.tracker.storage import TrackerStorage


PROFILES = ("full-baseline", "small-idle", "full-idle", "full-party-changes")


class MeasuredRoomClient(RoomClient):
    def __init__(self, *args):
        super().__init__(*args)
        self.body_bytes = Counter()
        self.requests = Counter()

    def _request(self, method, route, payload):
        result = super()._request(method, route, payload)
        self.body_bytes[route] += len(json.dumps(payload, separators=(",", ":")).encode())
        self.requests[route] += 1
        return result


def run_emulator(args, directory, rom, profile, port=None):
    mac = sys.platform == "darwin"
    timer = ("/usr/bin/time", "-l", "-p") if mac else ("/usr/bin/time", "-v")
    result = subprocess.run(
        [*timer, str(args.runner.resolve()), str(rom), "-", str(SCRIPTS / "inventory-benchmark.lua"), str(args.frames)],
        cwd=directory, capture_output=True, text=True, timeout=60,
        env={**os.environ, "LC_ALL": "C", "NUZLOCKE_MGBA_ROOT": str(ROOT), "NUZLOCKE_BENCHMARK_PROFILE": profile,
             "NUZLOCKE_MGBA_TEST_BRIDGE_PORT": str(port or "")},
    )
    if result.returncode or not re.search(r"^TEST_OK ", result.stdout, re.MULTILINE):
        raise RuntimeError(f"{profile}: mGBA benchmark did not finish\n{result.stdout}\n{result.stderr}")
    if mac:
        metrics = {label: float(value) for label, value in re.findall(
            r"^(real|user|sys) ([\d.]+)$", result.stderr, re.MULTILINE)}
        rss, = re.findall(r"^\s*(\d+)\s+maximum resident set size\s*$", result.stderr, re.MULTILINE)
        wall, cpu, rss_bytes = metrics["real"], metrics["user"] + metrics["sys"], int(rss)
    else:
        user, = re.findall(r"User time \(seconds\): ([\d.]+)", result.stderr)
        system, = re.findall(r"System time \(seconds\): ([\d.]+)", result.stderr)
        elapsed, = re.findall(r"Elapsed .*: ([\d:.]+)", result.stderr)
        rss, = re.findall(r"Maximum resident set size \(kbytes\): (\d+)", result.stderr)
        wall = sum(float(part) * 60**index for index, part in enumerate(reversed(elapsed.split(":"))))
        cpu, rss_bytes = float(user) + float(system), int(rss) * 1024
    stats = re.findall(r"\[PERF\] Frames: \d+ \| Inventory scans: (\d+) \| Sent: (\d+) \| Invalid: (\d+)",
                       result.stdout)
    return {"wall_s": wall, "mgba_cpu_s": cpu, "mgba_peak_rss_mib": rss_bytes / 2**20,
            "pc_scans": sum(int(scan) for scan, _, _ in stats),
            "invalid_reads": sum(int(invalid) for _, _, invalid in stats)}


def receive_inventory(listener, database):
    with closing(TrackerStorage(database, "benchmark", "BPEE", run_mode="resume")) as storage:
        receive_connection(listener, storage, 30)
        return monotonic()


def measure_pipeline(args, directory, rom, profile):
    tracker_db, room_db = (directory / name for name in ("tracker.sqlite3", "rooms.sqlite3"))
    room, player = (str(uuid4()) for _ in range(2))
    with closing(RoomStore(room_db)) as rooms:
        token = rooms.provision_player(player)
    with closing(TrackerStorage(tracker_db, "benchmark", "BPEE", run_mode="start")) as storage:
        source = enroll_run(storage)
    path = f"/v1/rooms/{room}"
    with (directory / "receiver.log").open("w+") as log, redirect_stdout(log):
        with (room_http_server(room_db) as port, ThreadPoolExecutor(max_workers=1) as worker,
              socket.socket() as listener):
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(30)
            room_request(port, token, "POST", "/v1/rooms",
                         {"room_id": room, "name": "Inventory benchmark", "display_name": "Player"})
            client = MeasuredRoomClient(f"http://127.0.0.1:{port}", room, token)
            with background_sync(tracker_db, "benchmark", "BPEE", source, client):
                receiver = worker.submit(receive_inventory, listener, tracker_db)
                results = run_emulator(args, directory, rom, profile, listener.getsockname()[1])
                closed_at = receiver.result()
                with closing(TrackerStorage(tracker_db, "benchmark", "BPEE", run_mode="inspect")) as storage:
                    facts = read_batch(storage, 0)["facts"]
                wait_for_room_cursor(room_db, room, player, facts[-1]["position"], require_view=True)
                published_after_close = monotonic() - closed_at
                view = room_request(port, token, "GET", f"{path}/view")["observation"]
        log.seek(0)
        snapshots = re.findall(r"Snapshot #\d+ \| .*? \| Bytes: (\d+) \| Total JSON bytes:", log.read())
    expected_pc = 4 if profile == "small-idle" else 420
    assert view["inventory"]["box_observed"] and sum(
        item["location"] == "box" for item in view["inventory"]["items"]) == expected_pc
    assert len(snapshots) == view["inventory"]["sequence"]
    expected = 2 + (args.frames // 600 if profile == "full-party-changes" else 0)
    assert len(snapshots) == expected and not results["invalid_reads"], (profile, results, snapshots)
    assert not any(fact["kind"] == "inventory_invalid" for fact in facts)
    return dict(results, snapshots=len(snapshots), inventory_bytes=sum(map(int, snapshots)),
                room_fact_bytes=client.body_bytes["/facts"], room_view_bytes=client.body_bytes["/view"],
                room_publish_after_close_s=round(published_after_close, 3),
                room_views=client.requests["/view"], tracker_db_kib=tracker_db.stat().st_size / 1024,
                room_db_kib=room_db.stat().st_size / 1024)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, default=LOCAL / "mgba-build" / "mgba-experiment")
    parser.add_argument("--rom", type=Path, default=ROOT / "roms" / "emerald.gba")
    parser.add_argument("--frames", type=int, default=2400)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if not 600 <= args.frames <= 6000 or args.frames % 600 or not 1 <= args.repeat <= 10:
        parser.error("--frames requires a multiple of 600 in 600–6000. --repeat requires 1–10")
    with args.rom.open("rb") as source:
        if hashlib.file_digest(source, "sha1").hexdigest() != EMERALD_SHA1:
            parser.error("Expected the reference English Emerald ROM")
    samples = defaultdict(list)
    with TemporaryDirectory(prefix="inventory-benchmark-", dir=LOCAL) as temporary:
        base = Path(temporary)
        rom = base / "emerald.gba"
        shutil.copyfile(args.rom, rom)
        for run in range(args.repeat):
            for profile in PROFILES:
                directory = base / f"{profile}-{run}"
                directory.mkdir()
                shutil.copyfile(STATES["oldale.ss0"], directory / "oldale.ss0")
                sample = (run_emulator(args, directory, rom, profile) if profile == "full-baseline"
                          else measure_pipeline(args, directory, rom, profile))
                samples[profile].append(sample)
                print(json.dumps({"profile": profile, "sample": run + 1, **sample}), flush=True)
    summary = {profile: {key: median(sample[key] for sample in values) for key in values[0]}
               for profile, values in samples.items()}
    print(json.dumps({"frames_per_sample": args.frames, "median": summary}, indent=2))


if __name__ == "__main__":
    main()
