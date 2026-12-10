"""Run the interactive Qt checks against copies and an isolated TCP/SQLite receiver."""

import argparse
import json
import os
from pathlib import Path
import resource
import shutil
import sqlite3
import subprocess
import tempfile
import time

from check_mgba_bridge import bridge_receiver
from run_mgba_experiment import LOCAL, ROOT


def measure_replays(work, app, timeout, native_only):
    progress = work / "progress.txt"
    seen = {}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and app.poll() is None:
        if progress.exists():
            for line in progress.read_text().splitlines():
                if line in seen:
                    continue
                print(line, flush=True)
                seen[line] = time.monotonic()
                with (work / "timings.txt").open("a") as evidence:
                    print(f"{seen[line]:.6f} {line}", file=evidence)
                if line.endswith("failed"):
                    raise ValueError(line)
        if "native load done" in seen:
            break
        time.sleep(0.05)
    if "native load done" not in seen:
        raise TimeoutError("Qt script did not finish the three checks")
    if native_only:
        return None
    normal_line, = (line for line in seen if line.startswith("normal done "))
    fast_line, = (line for line in seen if line.startswith("fast done "))
    normal_time = seen[normal_line] - seen["normal start"]
    fast_time = seen[fast_line] - seen["fast start"]
    if normal_line.split()[-1] != fast_line.split()[-1]:
        raise ValueError("Battle exited at different emulated frames")
    if fast_time >= normal_time * 0.8:
        raise ValueError(f"Fast-forward must measurably accelerate this replay ({normal_time:.2f}s vs {fast_time:.2f}s)")
    return normal_time, fast_time


def verify_database(database, native_only=False):
    with sqlite3.connect(database) as db:
        events = [(kind, identity, json.loads(payload)) for kind, identity, payload in db.execute(
            "SELECT type,pokemon_id,payload FROM context_events ORDER BY sequence")]
        locations = dict(db.execute("SELECT pokemon_id,location_type FROM pokemon"))
    captures = [(identity, data) for kind, identity, data in events if kind == "encounter_result"]
    interruptions = [data for kind, _, data in events if kind == "observation_interrupted"]
    losses = [data["reason"] for data in interruptions]
    if not interruptions or "first_frame" not in interruptions[-1]:
        raise ValueError("The receiver did not resume observing the unfinished battle")
    if native_only:
        if captures or losses != ["frame_rewind", "transport_closed"]:
            raise ValueError(f"Unexpected result after loading an unfinished battle: {losses}")
        return
    if len(captures) != 2:
        raise ValueError(f"Expected two encounter results, got {len(captures)}")
    for identity, data in captures:
        if (identity is None or data["capture_status"] != "confirmed" or data["location"]["type"] != "party"
                or data["battle"]["outcome"] != 7 or data["battle"]["encounter"]["map_id"] != 0x0010
                or data["inventory_frame"] >= data["battle"]["candidate_frame"]):
            raise ValueError("Capture evidence did not match the reference replay")
    if captures[0][0] != captures[1][0]:
        raise ValueError("Expected the same capture identity after reloading the checkpoint")
    if any(captures[0][1]["battle"][field] != captures[1][1]["battle"][field]
           for field in ("frame", "candidate_frame")):
        raise ValueError("SQLite recorded different battle evidence between speeds")
    if locations.get(captures[0][0]) != "unknown":
        raise ValueError("The loaded checkpoint did not restore the pre-capture inventory")
    if losses != ["savestate_loaded", "frame_rewind", "transport_closed"]:
        raise ValueError(f"Unexpected interruption sequence: {losses}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", default="/Applications/mGBA.app/Contents/MacOS/mGBA")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--native-only", action="store_true", help="Verify the native savestate menu only")
    args = parser.parse_args()
    work = Path(tempfile.mkdtemp(dir=LOCAL, prefix="mgba-frontend-"))
    for source in (ROOT / "roms/emerald.gba", ROOT / "roms/emerald.sav",
                   LOCAL / "test_states/wild-escape-midbattle.ss0"):
        shutil.copy2(source, work)
    if args.native_only:
        shutil.copy2(work / "wild-escape-midbattle.ss0", work / "emerald.ss1")
    (work / "portable.ini").touch()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        with bridge_receiver(work, timeout=args.timeout) as (database, port):
            environment = dict(os.environ, NUZLOCKE_MGBA_ROOT=str(ROOT),
                               NUZLOCKE_MGBA_FRONTEND_WORKDIR=str(work),
                               NUZLOCKE_MGBA_TEST_BRIDGE_PORT=str(port),
                               NUZLOCKE_MGBA_FRONTEND_NATIVE_ONLY="1" if args.native_only else "0")
            command = [args.app, "-C", "mute=1", "-C", "fastForwardRatio=4",
                       "-C", f"savegamePath={work}", "-C", f"savestatePath={work}",
                       "--savestate", "wild-escape-midbattle.ss0", "emerald.gba"]
            print(f"Script: {ROOT / 'tests/mgba/frontend-check.lua'}", flush=True)
            print(f"Savestate: {work / 'wild-escape-midbattle.ss0'}", flush=True)
            with (work / "frontend.log").open("w") as log, subprocess.Popen(
                    command, cwd=work, env=environment, stdout=log, stderr=subprocess.STDOUT) as app:
                try:
                    timings = measure_replays(work, app, args.timeout, args.native_only)
                finally:
                    if app.poll() is None:
                        app.terminate()
            # The receiver commits the disconnect record before its context manager exits.
        verify_database(database, args.native_only)
        if timings is None:
            print("PASS Qt frontend: native savestate load verified")
        else:
            normal, fast = timings
            print(f"PASS Qt frontend: normal {normal:.2f}s, fast-forward {fast:.2f}s; native load verified")
        return 0
    except (OSError, ValueError, sqlite3.Error) as error:
        print(f"Frontend check incomplete: {error}. Logs and copies: {work}", flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
