"""Generate a game-specific catalog from pokeemerald."""

import argparse
import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "data/games/emerald/catalog.json"

SOURCE_URL = "https://github.com/pret/pokeemerald"

ROM_SHA1 = "f3ae088181bf583e55daf962a92bb46f4f1d07b7"
GROWTH_ORDER = ("medium_fast", "erratic", "fluctuating", "medium_slow", "fast", "slow")


NAME_OVERRIDES = {
    "NIDORAN_F": "Nidoran♀",
    "NIDORAN_M": "Nidoran♂",
    "MR_MIME": "Mr. Mime",
    "FARFETCHD": "Farfetch'd",
    "HO_OH": "Ho-Oh",
    "DOUBLE_EDGE": "Double-Edge",
    "WILL_O_WISP": "Will-O-Wisp",
    "HP_UP": "HP Up",
    "PP_UP": "PP Up",
    "PP_MAX": "PP Max",
    "POKE_BALL": "Poké Ball",
}


def display_name(symbol):

    return NAME_OVERRIDES.get(
        symbol,
        symbol.replace("_", " ").title()
    )


def read_defines(path, prefix, maximum):

    source = path.read_text(encoding="utf-8")

    pattern = (
        rf"^#define\s+({prefix}[A-Z0-9_]+)"
        r"\s+(0[xX][0-9A-Fa-f]+|\d+)\s*$"
    )

    result = {}

    for symbol, value in re.findall(
        pattern, source, re.MULTILINE
    ):

        identifier = int(value, 0)

        if identifier <= maximum:
            result[symbol] = identifier

    return result


def build_names(constants, prefix):

    return {
        str(identifier): display_name(
            symbol[len(prefix):]
        )
        for symbol, identifier in constants.items()
    }


def read_items(path):

    source = path.read_text(encoding="utf-8")

    # Remove comments
    source = re.sub(r"//[^\n]*", "", source)

    source = re.sub(
        r"/\*.*?\*/",
        "",
        source,
        flags=re.DOTALL
    )

    # Extract the first enum
    enum = re.search(
        r"\benum\s*\{(.*?)\};",
        source,
        re.DOTALL
    )

    if enum is None:
        raise ValueError("Item enum not found")

    result = {}

    for identifier, value in enumerate(
        enum.group(1).split(",")
    ):

        symbol = value.strip()

        if not symbol:
            continue

        if symbol == "ITEMS_COUNT":
            break

        if not re.fullmatch(r"ITEM_[A-Z0-9_]+", symbol):
            raise ValueError(
                f"Unexpected item constant: {symbol}"
            )

        result[symbol] = identifier

    return result


def read_species_traits(
    path, species_ids, ability_ids
):

    source = path.read_text(encoding="utf-8")

    pattern = r"\[(SPECIES_[A-Z0-9_]+)\]\s*="

    sections = re.split(pattern, source)

    abilities = {}
    growth_rates = {}

    for i in range(1, len(sections), 2):

        species = sections[i]
        if species not in species_ids or species in {"SPECIES_NONE", "SPECIES_EGG"}:
            continue
        identifier = str(species_ids[species])
        body = sections[i + 1]

        match = re.search(
            r"\.abilities\s*=\s*\{\s*"
            r"(ABILITY_[A-Z0-9_]+)\s*,\s*"
            r"(ABILITY_[A-Z0-9_]+)\s*,?\s*\}",
            body
        )

        if match:

            abilities[identifier] = [
                ability_ids[match.group(1)],
                ability_ids[match.group(2)]
            ]

        growth = re.search(r"\.growthRate\s*=\s*GROWTH_([A-Z_]+)\s*,", body)
        if growth is None:
            raise ValueError(f"Missing growth rate for {species}")
        growth_rates[identifier] = growth.group(1).lower()

    return abilities, growth_rates


def erratic_experience(level):
    cube = level**3
    if level <= 50:
        return (100 - level) * cube // 50
    if level <= 68:
        return (150 - level) * cube // 100
    if level <= 98:
        return ((1911 - 10 * level) // 3) * cube // 500
    return (160 - level) * cube // 100


def fluctuating_experience(level):
    cube = level**3
    if level <= 15:
        return ((level + 1) // 3 + 24) * cube // 50
    if level <= 36:
        return (level + 14) * cube // 50
    return (level // 2 + 32) * cube // 50


def experience_thresholds():
    # Match experience_tables.h, including intermediate integer division.
    formulas = {
        "medium_fast": lambda n: n**3,
        "erratic": erratic_experience,
        "fluctuating": fluctuating_experience,
        "medium_slow": lambda n: 6 * n**3 // 5 - 15 * n**2 + 100 * n - 140,
        "fast": lambda n: 4 * n**3 // 5,
        "slow": lambda n: 5 * n**3 // 4,
    }
    return {curve: [1, *(formula(level) for level in range(2, 101))]
            for curve, formula in formulas.items()}


def verify_growth_rom(catalog, path):
    rom = path.read_bytes()
    if hashlib.sha1(rom).hexdigest() != ROM_SHA1:
        raise ValueError("Expected English Emerald BPEE revision 0")
    # gExperienceTables and the growthRate field of gSpeciesInfo in the reference ROM.
    experience = [value for curve in GROWTH_ORDER for value in [0, *catalog["experience_thresholds"][curve]]]
    table = struct.pack(f"<{len(experience)}I", *experience)
    if rom[0x31F72C:0x31F72C + len(table)] != table:
        raise ValueError("Experience thresholds do not match the reference ROM")
    for species, curve in catalog["species_growth_rates"].items():
        if rom[0x3203CC + int(species) * 28 + 0x13] != GROWTH_ORDER.index(curve):
            raise ValueError(f"Growth rate does not match the reference ROM for species {species}")


def read_locations(path):

    source = json.loads(
        path.read_text(encoding="utf-8")
    )

    sections = source["map_sections"]

    result = {}

    for identifier, section in enumerate(sections):

        name = section.get("name") or (
            section["id"].removeprefix("MAPSEC_")
            if hasattr(str, "removeprefix")
            else section["id"][7:]
        )

        result[str(identifier)] = display_name(name)

    result[str(len(sections))] = "None"

    result.update({
        "253": "Special Egg",
        "254": "In-game Trade",
        "255": "Fateful Encounter"
    })

    return result


def read_species_families(path, species):
    """Group Emerald species by the undirected edges in its evolution table."""
    playable = {name: identifier for name, identifier in species.items() if 0 < identifier < 412}
    neighbors = {identifier: set() for identifier in playable.values()}
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"\[(SPECIES_[A-Z0-9_]+)\]\s*=\s*\{", text)
    for origin, body in zip(sections[1::2], sections[2::2]):
        targets = re.findall(r"\{\s*EVO_[A-Z0-9_]+\s*,[^,{}]+,\s*(SPECIES_[A-Z0-9_]+)\s*\}", body)
        if not targets or body.count("EVO_") != len(targets):
            raise ValueError(f"Could not fully read evolutions for {origin}")
        for target in targets:
            first, second = playable[origin], playable[target]
            neighbors[first].add(second)
            neighbors[second].add(first)

    families = {}
    for identifier in sorted(neighbors):
        if str(identifier) in families:
            continue
        pending = [identifier]
        while pending:
            member = pending.pop()
            if str(member) in families:
                continue
            families[str(member)] = identifier
            pending.extend(neighbors[member])
    if len(families) != 386 or len(sections) < 3:
        raise ValueError("Incomplete evolution families")
    return families


def build_catalog(source):

    constants = source / "include/constants"

    species = read_defines(
        constants / "species.h",
        "SPECIES_",
        412
    )

    moves = read_defines(
        constants / "moves.h",
        "MOVE_",
        354
    )

    abilities = read_defines(
        constants / "abilities.h",
        "ABILITY_",
        77
    )

    items = read_items(constants / "items.h")

    # Exclude unused legacy species slots.
    species = {
        symbol: identifier
        for symbol, identifier in species.items()
        if not symbol.startswith("SPECIES_OLD_UNOWN_")
    }

    species_abilities, growth_rates = read_species_traits(
        source / "src/data/pokemon/species_info.h",
        species,
        abilities
    )
    thresholds = experience_thresholds()

    locations = read_locations(
        source
        / "src/data/region_map/region_map_sections.json"
    )

    revision = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"],
        text=True
    ).strip()

    catalog = {
        "metadata": {
            "schema_version": 1,
            "game": "Pokemon Emerald",
            "game_code": "BPEE",
            "generation": 3,
            "rom_sha1": ROM_SHA1,
            "source": SOURCE_URL,
            "source_revision": revision
        },
        "species": build_names(species, "SPECIES_"),
        "moves": build_names(moves, "MOVE_"),
        "abilities": build_names(abilities, "ABILITY_"),
        "items": build_names(items, "ITEM_"),
        "species_abilities": species_abilities,
        "species_families": read_species_families(source / "src/data/pokemon/evolution.h", species),
        "species_growth_rates": growth_rates,
        "experience_thresholds": thresholds,
        "locations": locations
    }

    # Validate expected game data.
    if len(catalog["species"]) != 388:
        raise ValueError("Unexpected species count")

    if len(catalog["moves"]) != 355:
        raise ValueError("Unexpected move count")

    if len(catalog["abilities"]) != 78:
        raise ValueError("Unexpected ability count")

    if len(species_abilities) != 386:
        raise ValueError("Incomplete species abilities")

    playable_species = {str(identifier) for symbol, identifier in species.items()
                        if symbol not in {"SPECIES_NONE", "SPECIES_EGG"}}
    if set(growth_rates) != playable_species or set(growth_rates.values()) != set(thresholds):
        raise ValueError("Incomplete growth curves")

    expected = [
        (catalog["species"]["280"], "Torchic"),
        (catalog["species"]["290"], "Wurmple"),
        (catalog["moves"]["10"], "Scratch"),
        (catalog["abilities"]["66"], "Blaze"),
        (catalog["items"]["13"], "Potion"),
        (catalog["locations"]["16"], "Route 101"),
        (species_abilities["280"], [66, 0])
    ]

    for actual, required in expected:
        if actual != required:
            raise ValueError(
                f"Catalog mismatch: {actual} != {required}"
            )

    return catalog


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "source",
        type=Path,
        help="Path to the pokeemerald repository"
    )
    parser.add_argument("--verify-rom", type=Path, help="Check growth data against a private copy of BPEE rev. 0")

    args = parser.parse_args()

    catalog = build_catalog(args.source)
    if args.verify_rom:
        verify_growth_rom(catalog, args.verify_rom)
        print("[OK] All growth rates and experience thresholds matched the reference ROM")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT.write_text(
        json.dumps(
            catalog,
            ensure_ascii=False,
            indent=2,
            sort_keys=True
        ) + "\n",
        encoding="utf-8"
    )

    print(f"[OK] Catalog generated: {OUTPUT}")

    for category, values in catalog.items():

        if category != "metadata":
            print(f"[OK] {category}: {len(values)} entries")


if __name__ == "__main__":
    main()
