"""Configuration and domain tests for capture zone rules."""

from copy import deepcopy
import unittest

from apps.tracker.capture_zones import capture_opportunity, is_shiny_encounter, parse_capture_zones, species_families


CONFIG = {
    "schema_version": 1,
    "game_code": "BPEE",
    "zones": [
        {"id": "shared-zone", "maps": [16, 17]},
        {"id": "oldale", "maps": [10]},
    ],
}


class CaptureZoneTests(unittest.TestCase):
    def test_zone_configuration_groups_explicit_map_ids(self):
        self.assertEqual(parse_capture_zones(CONFIG, "BPEE"),
                         {16: "shared-zone", 17: "shared-zone", 10: "oldale"})

    def test_invalid_zone_configurations_are_rejected(self):
        invalid_zones = [
            [], [{"id": "bad id", "maps": [16]}], [{"id": "empty", "maps": []}],
            [{"id": "unknown", "maps": [0xFFFF]}], [{"id": "boolean", "maps": [True]}],
            [{"id": "repeat", "maps": [16, 16]}],
            [{"id": "repeat", "maps": [16]}, {"id": "repeat", "maps": [17]}],
            [{"id": "first", "maps": [16]}, {"id": "second", "maps": [16]}],
        ]
        for zones in invalid_zones:
            with self.subTest(zones=zones), self.assertRaises(ValueError):
                parse_capture_zones(dict(CONFIG, zones=zones), "BPEE")
        for overrides in ({"game_code": "XXXX"}, {"schema_version": True}, {"shiny_bonus": 1},
                          {"dupes_clause": "true"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                parse_capture_zones(dict(CONFIG, **overrides), "BPEE")

    def test_family_index_covers_branches_and_excludes_non_species_slots(self):
        families = species_families("BPEE")
        self.assertEqual(len(families), 386)
        self.assertEqual(len(set(families.values())), 202)
        for branch in ((290, 291, 292, 293, 294), (133, 134, 135, 136, 196, 197), (301, 302, 303)):
            with self.subTest(branch=branch):
                self.assertEqual({families[str(species)] for species in branch}, {branch[0]})
        self.assertNotEqual(families["280"], families["290"])
        for unused in ("0", "252", "412"):
            self.assertNotIn(unused, families)

    def test_shiny_threshold_uses_both_halves_of_the_opening_identity(self):
        ot_id = 0x4321ABCD
        for value in (0, 7, 8, 65535):
            pid = ot_id ^ (0x5678 << 16) ^ (0x5678 ^ value)
            data = {"encounter": {"opponents": [{"pid": pid, "ot_id": ot_id}]}}
            with self.subTest(value=value):
                self.assertEqual(is_shiny_encounter("observation_interrupted", data), value < 8)

    def test_policy_requires_supported_wild_battle_and_map_evidence(self):
        encounter = {"status": "observed", "battle_type": "wild", "map_id": 16}
        result = {
            "capture_status": "not_capture",
            "battle": {"flags": 4, "outcome_status": "observed", "outcome": 4, "encounter": encounter},
        }
        self.assertEqual(capture_opportunity("encounter_result", result), (16, "failed"))
        self.assertEqual(capture_opportunity("observation_interrupted", {"encounter": encounter}),
                         (16, "indeterminate"))
        self.assertIsNone(capture_opportunity("inventory_invalid", {"encounter": encounter}))
        for field, value in (("flags", 5), ("encounter", dict(encounter, battle_type="trainer")),
                             ("encounter", {"status": "observed", "battle_type": "wild"})):
            unsupported = deepcopy(result)
            unsupported["battle"][field] = value
            with self.subTest(field=field, value=value):
                self.assertIsNone(capture_opportunity("encounter_result", unsupported))

    def test_only_evidenced_results_consume_the_opportunity(self):
        encounter = {"status": "observed", "battle_type": "wild", "map_id": 16}
        for outcome, capture, attribution, expected in (
            (7, "confirmed", "observed", "captured"),
            (7, "unresolved", "observed", "indeterminate"),
            (1, "not_capture", "observed", "failed"),
            (2, "not_capture", "observed", "failed"),
            (4, "not_capture", "observed", "failed"),
            (5, "not_capture", "observed", "indeterminate"),
            (None, "unresolved", "not_observed", "indeterminate"),
        ):
            data = dict(capture_status=capture, battle=dict(encounter=encounter, flags=4,
                        outcome_status=attribution, outcome=outcome))
            with self.subTest(outcome=outcome, capture=capture):
                self.assertEqual(capture_opportunity("encounter_result", data), (16, expected))
