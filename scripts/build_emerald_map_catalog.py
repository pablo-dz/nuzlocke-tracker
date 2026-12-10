"""Generate an offline Emerald map catalog from a local pret/pokeemerald checkout."""
import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / 'data/games/emerald/maps.json'


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def build_catalog(source, revision):
    maps_dir = source / 'data/maps'
    groups = read_json(maps_dir / 'map_groups.json')
    sections = read_json(source / 'src/data/region_map/region_map_sections.json')['map_sections']
    if len(sections) >= 253:
        raise ValueError('Region section IDs overlap reserved met-location IDs')
    section_ids = {}
    region_data = {}
    for index, section in enumerate(sections):
        symbol = section['id']
        if symbol in section_ids:
            raise ValueError(f'Duplicate section: {symbol}')
        section_ids[symbol] = index
        region_data[str(index)] = {'symbol': symbol, 'name': section.get('name') or None}

    records = {}
    symbols = set()
    group_order = groups['group_order']
    if not group_order or len(group_order) > 255 or len(set(group_order)) != len(group_order):
        raise ValueError('Invalid group order')
    for group, group_name in enumerate(group_order):
        names = groups[group_name]
        if len(names) > 255:
            raise ValueError(f'Too many maps in {group_name}')
        for number, folder in enumerate(names):
            data = read_json(maps_dir / folder / 'map.json')
            symbol = data['id']
            if symbol in symbols:
                raise ValueError(f'Duplicate map: {symbol}')
            symbols.add(symbol)
            section = data['region_map_section']
            if section == 'MAPSEC_NONE':
                section_id = None
            else:
                if section not in section_ids:
                    raise ValueError(f'{symbol}: unknown section {section}')
                section_id = section_ids[section]
            records[str((group << 8) | number)] = {
                'symbol': symbol,
                'section_id': section_id,
                'map_type': data['map_type'],
            }
    return {'schema_version': 1, 'game_code': 'BPEE', 'source_revision': revision,
            'regions': region_data, 'maps': records}


def validate_emerald(data):
    """Guard against wrong games or reordered tables using verified ROM anchors."""
    expected = {0x0000: ('MAP_PETALBURG_CITY', 7),
                0x0009: ('MAP_LITTLEROOT_TOWN', 0),
                0x000A: ('MAP_OLDALE_TOWN', 1),
                0x0010: ('MAP_ROUTE101', 16),
                0x0011: ('MAP_ROUTE102', 17),
                0x0202: ('MAP_OLDALE_TOWN_POKEMON_CENTER_1F', 1),
                0x0203: ('MAP_OLDALE_TOWN_POKEMON_CENTER_2F', 1)}
    # Petalburg section is index 7 (after the seven towns).
    for map_id, (symbol, section_id) in expected.items():
        record = data['maps'].get(str(map_id), {})
        if (record.get('symbol'), record.get('section_id')) != (symbol, section_id):
            raise ValueError(f'Emerald anchor mismatch: 0x{map_id:04X}: {record}')
    for index, symbol in [(0, 'MAPSEC_LITTLEROOT_TOWN'), (1, 'MAPSEC_OLDALE_TOWN'),
                          (16, 'MAPSEC_ROUTE_101'), (17, 'MAPSEC_ROUTE_102')]:
        if data['regions'].get(str(index), {}).get('symbol') != symbol:
            raise ValueError(f'Emerald region anchor mismatch: {index}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Local pret/pokeemerald checkout')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    source = args.source.resolve()
    revision = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    # Refuse modified source inputs: the output must identify its exact revision.
    dirty = subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain', '--',
        'data/maps', 'src/data/region_map/region_map_sections.json'], text=True).strip()
    if dirty:
        parser.error('Source map data is modified; use a clean checkout')
    data = build_catalog(source, revision)
    validate_emerald(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix(args.output.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    temp.replace(args.output)
    print(f'Maps: {len(data["maps"])} | Regions: {len(data["regions"])}')
    print(f'Source: {revision}')
    print(f'Output: {args.output} ({args.output.stat().st_size} bytes)')


if __name__ == '__main__':
    main()
