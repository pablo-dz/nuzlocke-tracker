"""Generate a game-specific catalog from pokeemerald."""

import argparse
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

OUTPUT = ROOT / "data/games/emerald/catalog.json"

SOURCE_URL = "https://github.com/pret/pokeemerald"

ROM_SHA1 = "f3ae088181bf583e55daf962a92bb46f4f1d07b7"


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


def read_species_abilities(
    path, species_ids, ability_ids
):

    source = path.read_text(encoding="utf-8")

    pattern = r"\[(SPECIES_[A-Z0-9_]+)\]\s*="

    sections = re.split(pattern, source)

    result = {}

    for i in range(1, len(sections), 2):

        species = sections[i]
        body = sections[i + 1]

        match = re.search(
            r"\.abilities\s*=\s*\{\s*"
            r"(ABILITY_[A-Z0-9_]+)\s*,\s*"
            r"(ABILITY_[A-Z0-9_]+)\s*,?\s*\}",
            body
        )

        if match and species in species_ids:

            result[str(species_ids[species])] = [
                ability_ids[match.group(1)],
                ability_ids[match.group(2)]
            ]

    return result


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

    species_abilities = read_species_abilities(
        source / "src/data/pokemon/species_info.h",
        species,
        abilities
    )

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

    args = parser.parse_args()

    catalog = build_catalog(args.source)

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
