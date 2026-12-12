#!/usr/bin/env python3
"""Run headless mGBA experiments using private copies."""

import argparse
from contextlib import nullcontext
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
SCRIPTS = ROOT / "tests" / "mgba"
STATES = {
    "oldale.ss0": LOCAL / "test_states" / "oldale-before-center.ss0",
    "wild-escape.ss0": LOCAL / "test_states" / "wild-escape-midbattle.ss0",
    "wild-full-party.ss0": LOCAL / "test_states" / "wild-capture-full-party.ss0",
}
EMERALD_SHA1 = "f3ae088181bf583e55daf962a92bb46f4f1d07b7"


@dataclass(frozen=True)
class Scenario:
    frames: int
    script: str
    load_state: str | None = None
    save_state: str | None = None
    extra_states: tuple[str, ...] = ()


SCENARIOS = {
    "boot": Scenario(240, "boot.lua"),
    "prepare-oldale": Scenario(1360, "prepare-oldale.lua", save_state="oldale.ss0"),
    "oldale-center": Scenario(180, "oldale-center.lua", load_state="oldale.ss0"),
    "oldale-petalburg": Scenario(19200, "oldale-petalburg.lua", load_state="oldale.ss0"),
    "petalburg-wally": Scenario(32500, "oldale-petalburg.lua", load_state="oldale.ss0"),
    "petalburg-woods": Scenario(50000, "oldale-petalburg.lua", load_state="oldale.ss0"),
    "oldale-roxanne": Scenario(185000, "oldale-petalburg.lua", load_state="oldale.ss0"),
    "oldale-roxanne-resume": Scenario(185000, "oldale-petalburg.lua", load_state="oldale.ss0"),
    "pc-transfer": Scenario(2800, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-box-move": Scenario(2500, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release": Scenario(2900, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-cancel": Scenario(2900, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-held": Scenario(3050, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-blocked": Scenario(3450, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-gap-before": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-gap-after": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-savestate": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-legacy": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-rewind": Scenario(3100, "pc-transfer.lua", load_state="oldale.ss0"),
    "pc-release-party-resume": Scenario(2100, "pc-transfer.lua", load_state="oldale.ss0"),
    "badge-progress": Scenario(56, "badge-progress.lua", load_state="oldale.ss0"),
    "badge-progression": Scenario(3600, "badge-progress.lua", load_state="oldale.ss0"),
    "roxanne-gym": Scenario(15500, "roxanne-gym.lua", load_state="oldale.ss0"),
    "prepare-wild-escape": Scenario(
        940, "wild-escape.lua", load_state="oldale.ss0", save_state="wild-escape.ss0"
    ),
    "wild-escape": Scenario(3300, "wild-escape.lua", load_state="oldale.ss0"),
    "level-cap-crossing": Scenario(3200, "wild-escape.lua", load_state="oldale.ss0"),
    "level-cap-review": Scenario(3200, "wild-escape.lua", load_state="oldale.ss0"),
    "natural-level-crossing": Scenario(12000, "wild-escape.lua", load_state="oldale.ss0"),
    "rules-progression": Scenario(15000, "wild-escape.lua", load_state="oldale.ss0"),
    "wild-escape-then-capture": Scenario(8100, "wild-escape.lua", load_state="oldale.ss0"),
    "wild-escape-midbattle": Scenario(400, "wild-escape.lua", load_state="wild-escape.ss0"),
    "wild-victory": Scenario(1700, "wild-victory.lua", load_state="wild-escape.ss0"),
    "trainer-victory": Scenario(4100, "battle-outcomes.lua", load_state="oldale.ss0"),
    "trainer-team": Scenario(5400, "battle-outcomes.lua", load_state="oldale.ss0"),
    "wild-defeat": Scenario(11700, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "wild-capture": Scenario(2050, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "wild-capture-shiny-bonus": Scenario(2050, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "wild-capture-rewind": Scenario(4100, "capture-rewind.lua", load_state="wild-escape.ss0"),
    "wild-capture-resume": Scenario(2050, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "wild-duplicate-capture": Scenario(4100, "capture-rewind.lua", load_state="wild-escape.ss0"),
    "wild-duplicate-rewind": Scenario(4100, "capture-rewind.lua", load_state="wild-escape.ss0"),
    "wild-capture-alternate-ot": Scenario(2050, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "wild-capture-retry": Scenario(3350, "battle-outcomes.lua", load_state="wild-escape.ss0"),
    "prepare-full-party": Scenario(
        1, "prepare-full-party.lua", load_state="wild-escape.ss0", save_state="wild-full-party.ss0"
    ),
    "wild-capture-to-pc": Scenario(2250, "battle-outcomes.lua", load_state="wild-full-party.ss0"),
    "battle-interruptions": Scenario(
        1100, "battle-interruptions.lua", load_state="wild-escape.ss0", extra_states=("oldale.ss0",)
    ),
}
BATTLE_PREPARATION = ("prepare-oldale", "prepare-wild-escape", "prepare-full-party")
BATTLE_REPLAYS = (
    "wild-escape", "wild-escape-midbattle", "wild-victory", "trainer-victory", "trainer-team", "wild-defeat",
    "wild-capture", "wild-capture-alternate-ot", "wild-capture-retry", "wild-capture-to-pc", "battle-interruptions",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="?", choices=(*SCENARIOS, "battle-suite"), default="boot")
    parser.add_argument("--runner", type=Path, default=LOCAL / "mgba-build" / "mgba-experiment")
    parser.add_argument("--rom", type=Path, default=ROOT / "roms" / "emerald.gba")
    parser.add_argument("--save", type=Path, help="Reference save for boot, prepare-oldale or suite setup")
    parser.add_argument("--frames", type=int)
    parser.add_argument("--expect-map", type=lambda value: int(value, 0))
    parser.add_argument("--check-bridge", action="store_true", help="Verify context via local TCP and SQLite")
    args = parser.parse_args()
    if args.check_bridge:
        from check_mgba_bridge import EXPECTED
        if args.scenario not in EXPECTED:
            parser.error("--check-bridge requires one of: " + ", ".join(EXPECTED))
    if args.scenario == "battle-suite":
        if args.frames is not None or args.expect_map is not None:
            parser.error("--frames and --expect-map apply to individual scenarios")
        return run_battle_suite(args)

    scenario = SCENARIOS[args.scenario]
    frame_limit = max(3600, scenario.frames)
    if args.frames is not None and not 1 <= args.frames <= frame_limit:
        parser.error(f"--frames must be between 1 and {frame_limit}")
    if scenario.load_state is not None and args.save is not None:
        parser.error("--save applies to boot and prepare-oldale")
    if args.expect_map is not None and (args.scenario != "oldale-center" or not 0 <= args.expect_map <= 0xFFFF):
        parser.error("--expect-map requires oldale-center and a 16-bit map ID")
    return run_scenario(args, args.scenario)


def run_battle_suite(args):
    results = {}
    for name in BATTLE_PREPARATION:
        if not STATES[SCENARIOS[name].save_state].exists():
            results[name] = run_scenario(args, name)
    for name in BATTLE_REPLAYS:
        results[name] = run_scenario(args, name)

    for name, status in results.items():
        if status:
            print(f"{'FAIL' if status == 1 else 'INCONCLUSIVE'} {name}")
    result = 1 if 1 in results.values() else 2 if 2 in results.values() else 0
    passed = sum(results[name] == 0 for name in BATTLE_REPLAYS)
    print(f"{('PASS', 'FAIL', 'INCONCLUSIVE')[result]} battle-suite ({passed}/{len(BATTLE_REPLAYS)} replays)")
    return result


def run_scenario(args, name):
    scenario = SCENARIOS[name]
    frames = scenario.frames if args.frames is None else args.frames
    expected_map = 0x0202 if args.expect_map is None else args.expect_map
    runner = args.runner.resolve()
    source_save = args.save or ROOT / "roms" / "emerald.sav"
    state_files = (scenario.load_state, *scenario.extra_states) if scenario.load_state is not None else ()
    game_inputs = tuple(STATES[state] for state in state_files) if state_files else (source_save,)
    for path in (runner, args.rom, *game_inputs):
        if not path.is_file():
            print(f"INCONCLUSIVE Missing test input: {path}")
            return 2
    output = STATES.get(scenario.save_state)
    if output is not None and output.exists():
        print(f"INCONCLUSIVE Fixture already exists: {output}")
        return 2

    try:
        LOCAL.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="mgba-experiment-", dir=LOCAL) as directory:
            workdir = Path(directory)
            rom = workdir / "emerald.gba"
            shutil.copyfile(args.rom, rom)
            with rom.open("rb") as source:
                if hashlib.file_digest(source, "sha1").hexdigest() != EMERALD_SHA1:
                    print("INCONCLUSIVE Expected the reference English Emerald ROM")
                    return 2
            save_argument = "-"
            if state_files:
                for state in state_files:
                    shutil.copyfile(STATES[state], workdir / state)
            else:
                save = workdir / "emerald.sav"
                shutil.copyfile(source_save, save)
                save_argument = str(save)
            if args.check_bridge:
                from check_mgba_bridge import bridge_receiver, verify
                receiver = bridge_receiver(workdir, scenario=name)
            else:
                receiver = nullcontext((None, None))
            replays = {
                "wild-capture-resume": ("wild-capture", "wild-capture"),
                "badge-progression": (name, "badge-progression-resume"),
                "pc-release-party-resume": ("pc-release-party", "pc-release-party"),
            }.get(name, (name,))
            steps = [(replay, scenario.script, frames) for replay in replays]
            if name == "oldale-roxanne-resume":
                steps.append((name, "roxanne-resume.lua", 600))
            with receiver as (database, bridge_port):
                for replay, script, replay_frames in steps:
                    result = subprocess.run(
                        [str(runner), str(rom), save_argument, str(SCRIPTS / script), str(replay_frames)],
                        cwd=workdir,
                        env={
                            **os.environ,
                            "LUA_PATH_5_4": str(ROOT / "integrations" / "mgba" / "?.lua") + ";;",
                            "NUZLOCKE_MGBA_ROOT": str(ROOT),
                            "NUZLOCKE_MGBA_SCENARIO": replay,
                            "NUZLOCKE_MGBA_EXPECT_MAP": str(expected_map),
                            "NUZLOCKE_MGBA_TEST_BRIDGE_PORT": str(bridge_port or ""),
                        },
                        capture_output=True,
                        text=True,
                        timeout=max(30, replay_frames // 1000),
                        check=False,
                    )
                    if result.stdout:
                        print(result.stdout.rstrip())
                    if result.stderr:
                        print(result.stderr.rstrip())
                    lines = result.stdout.splitlines()
                    passed = result.returncode == 0 and any(line.startswith("TEST_OK ") for line in lines)
                    if not passed:
                        break
            if passed and database is not None:
                try:
                    verify(database, name)
                except AssertionError as error:
                    print(f"FAIL {name} bridge validation: {error}")
                    return 1
            if output is not None and passed:
                output.parent.mkdir(exist_ok=True)
                output.hardlink_to(workdir / scenario.save_state)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"INCONCLUSIVE {error}")
        return 2

    if passed:
        print(f"PASS {name}")
        return 0
    if result.returncode == 0 and any(line.startswith("TEST_INCONCLUSIVE ") for line in lines):
        print(f"INCONCLUSIVE {name}")
        return 2
    if result.returncode in (0, 1):
        print(f"FAIL {name}")
        return 1
    print(f"INCONCLUSIVE Test runner exited with status {result.returncode}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
