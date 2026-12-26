#!/usr/bin/env python3
import unittest

from resource_path722 import (
    decode_resource_name, get_lane_path, get_round_lane_path, path_type_for_race_type,
)


class ResourcePath722Test(unittest.TestCase):
    def test_tokyo_turf_and_dirt_are_distinct(self):
        turf = get_lane_path(10006, 1600, 1, 1)
        dirt = get_lane_path(10006, 1600, 2, 1)
        self.assertEqual(turf, "an_pos_race10006_00_1600_00_0_0")
        self.assertEqual(dirt, "an_pos_race10006_00_1600_01_0_0")
        self.assertNotEqual(turf, dirt)

    def test_decode_normal(self):
        decoded = decode_resource_name("an_pos_race10006_00_1600_00_0_0")
        self.assertEqual(decoded["kind"], "normal")
        self.assertEqual(decoded["ground_name"], "Turf")
        self.assertEqual(decoded["around_name"], "None")
        self.assertEqual(decoded["path_type_name"], "NormalRace")

    def test_round_lane_path(self):
        name = get_round_lane_path(10006, 1)
        self.assertEqual(name, "an_pos_race10006_01_0000_00_0_0")
        decoded = decode_resource_name(name)
        self.assertEqual(decoded["kind"], "overrun")
        self.assertIsNone(decoded["distance"])
        self.assertEqual(decoded["ground_name"], "Turf")

    def test_race_type_overload(self):
        self.assertEqual(path_type_for_race_type(3), 1)
        for race_type in (0, 1, 2, 4, 99):
            self.assertEqual(path_type_for_race_type(race_type), 0)

    def test_all_around_values(self):
        for around, encoded in ((1, 0), (2, 1), (3, 2), (4, 3)):
            name = get_lane_path(10001, 1200, 1, around)
            self.assertTrue(name.endswith(f"_00_{encoded}_0"))
            self.assertEqual(decode_resource_name(name)["around"], around)


if __name__ == "__main__":
    unittest.main()
