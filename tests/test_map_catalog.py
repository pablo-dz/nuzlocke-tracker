import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'apps/tracker'))
from build_emerald_map_catalog import build_catalog, validate_emerald
from map_catalog import MapCatalog


class MapCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name)
        self.write('data/maps/map_groups.json', {'group_order': ['z', 'a'], 'a': ['Center', 'Unknown'], 'z': ['Town', 'Route']})
        self.write('src/data/region_map/region_map_sections.json', {'map_sections': [
            {'id': 'MAPSEC_TOWN', 'name': 'TOWN'}, {'id': 'MAPSEC_ROUTE', 'name': 'ROUTE'},
            {'id': 'MAPSEC_DYNAMIC', 'name': ''}]})
        self.map_file('Town', 'MAP_TOWN', 'MAPSEC_TOWN')
        self.map_file('Route', 'MAP_ROUTE', 'MAPSEC_ROUTE')
        self.map_file('Center', 'MAP_CENTER', 'MAPSEC_TOWN')
        self.map_file('Unknown', 'MAP_UNKNOWN', 'MAPSEC_NONE')

    def write(self, name, data):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def map_file(self, name, symbol, section):
        self.write(f'data/maps/{name}/map.json', {'id': symbol, 'region_map_section': section, 'map_type': 'MAP_TYPE_INDOOR'})

    def build(self):
        return build_catalog(self.source, 'test-revision')

    def load(self):
        return MapCatalog(path=self.write('maps.json', self.build()))

    def test_explicit_order_and_zero_map(self):
        catalog = self.load()
        self.assertEqual(len(catalog), 4)
        self.assertEqual(catalog.get_map(0).symbol, 'MAP_TOWN')
        self.assertEqual(catalog.get_map(0x0100).group, 1)
        self.assertEqual(catalog.get_map(0x0100).number, 0)

    def test_shared_region(self):
        catalog = self.load()
        self.assertIs(catalog.get_map(0).region, catalog.get_map(0x0100).region)
        self.assertEqual(catalog.get_map(1).region.section_id, 1)
        self.assertEqual(catalog.get_region(1).name, 'ROUTE')

    def test_unknown_and_special(self):
        catalog = self.load()
        for key in (-1, 0xFFFF, 65536, True, '0'):
            self.assertIsNone(catalog.get_map(key))
        self.assertIsNone(catalog.get_map(0x0101).region)
        self.assertIsNone(catalog.get_region(2).name)
        self.assertIsNone(catalog.get_region(255))

    def test_unknown_section_rejected(self):
        self.map_file('Town', 'MAP_TOWN', 'MAPSEC_MISSING')
        with self.assertRaises(ValueError):
            self.build()

    def test_duplicate_map_rejected(self):
        self.map_file('Route', 'MAP_TOWN', 'MAPSEC_ROUTE')
        with self.assertRaises(ValueError):
            self.build()

    def test_wrong_game_and_anchor_rejected(self):
        with self.assertRaises(ValueError):
            MapCatalog('BPRE')
        with self.assertRaises(ValueError):
            validate_emerald(self.build())


if __name__ == '__main__':
    unittest.main()
