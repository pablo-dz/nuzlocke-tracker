"""Read-only static map metadata. No rule or database dependencies."""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class RegionInfo:
    section_id: int
    symbol: str
    name: Optional[str]


@dataclass(frozen=True)
class MapInfo:
    map_id: int
    symbol: str
    map_type: str
    region: Optional[RegionInfo]

    @property
    def group(self):
        return self.map_id >> 8

    @property
    def number(self):
        return self.map_id & 0xFF


class MapCatalog:
    def __init__(self, game_code='BPEE', path=None):
        if game_code != 'BPEE':
            raise ValueError(f'Unsupported game: {game_code}')
        path = Path(path) if path is not None else ROOT / 'data/games/emerald/maps.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        if data['schema_version'] != 1 or data['game_code'] != game_code:
            raise ValueError('Unsupported map catalog')
        self.source_revision = data['source_revision']
        self._regions = {int(key): RegionInfo(int(key), row['symbol'], row['name'])
                         for key, row in data['regions'].items()}
        self._maps = {}
        for key, row in data['maps'].items():
            map_id = int(key)
            section = row['section_id']
            region = None if section is None else self._regions[section]
            self._maps[map_id] = MapInfo(map_id, row['symbol'], row['map_type'], region)

    def get_map(self, map_id):
        if type(map_id) is not int or not 0 <= map_id <= 0xFFFF:
            return None
        return self._maps.get(map_id)

    def get_region(self, section_id):
        if type(section_id) is not int or not 0 <= section_id <= 0xFF:
            return None
        return self._regions.get(section_id)

    def __len__(self):
        return len(self._maps)
