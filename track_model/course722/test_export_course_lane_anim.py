#!/usr/bin/env python3
import math
import unittest
from pathlib import Path

from export_course_lane_anim import (
    CourseLane, F32, distance_to_time, fmodf, load_course_lane, load_source,
    overrun_continuity, position_lerp, quaternion_lerp, quaternion_multiply,
    rotation_fix, sample,
)


class CourseLaneAnim722Test(unittest.TestCase):
    def test_distance_to_time_uses_1000_not_length(self):
        self.assertEqual(distance_to_time(0, 1600), 0.0)
        self.assertEqual(distance_to_time(800, 1600), 500.0)
        self.assertEqual(distance_to_time(1600, 1600), 1000.0)
        self.assertEqual(distance_to_time(400, 1600), 250.0)

    def test_position_linear_half_step(self):
        self.assertEqual(position_lerp([1, 2, 3], [3, 6, 7], 0.5), [2.0, 4.0, 5.0])

    def test_quaternion_half_identity(self):
        q = quaternion_lerp([0, 0, 0, 1], [0, 0, 1, 0], 0.5)
        self.assertAlmostEqual(q[2], math.sqrt(0.5), places=6)
        self.assertAlmostEqual(q[3], math.sqrt(0.5), places=6)
        self.assertAlmostEqual(sum(x * x for x in q), 1.0, places=6)

    def test_quaternion_shortest_hemisphere(self):
        # q and -q encode the same orientation. The result must remain finite
        # and normalized rather than passing through a zero quaternion.
        q = quaternion_lerp([0, 0, 0, 1], [0, 0, 0, -1], 0.5)
        self.assertAlmostEqual(sum(x * x for x in q), 1.0, places=6)

    def test_course_lane_rotation_fix(self):
        left = rotation_fix("left")
        raw = [0.1, 0.2, 0.3, 0.9]
        self.assertEqual(quaternion_multiply(raw, left), [F32(x) for x in raw])
        right = rotation_fix("right")
        self.assertEqual(right[:3], [0.0, 1.0, 0.0])
        self.assertAlmostEqual(right[3], 0.0, places=7)
        self.assertEqual(quaternion_multiply([0, 0, 0, 1], right), right)
        # 722 _InitRotationFix tests turn&1: straight=4 and left=2 both identity.
        self.assertEqual(rotation_fix("straight"), left)

    def test_tokyo_integer_position_keys(self):
        path = Path(__file__).resolve().parents[1] / "data/cdn-extra/an_pos_race10006_00_1600_00_0_0.json"
        raw, doc, data, points, rotations = load_source(path)
        self.assertEqual(len(raw), 242150)
        self.assertEqual(data["Distance"], 1600)
        self.assertNotEqual(data["length"], 1000.0)
        for i in (0, 1, 500, 999, 1000):
            p, q = sample(points, rotations, i)
            self.assertEqual(p, [F32(x) for x in points[i]])
            self.assertAlmostEqual(sum(x * x for x in q), 1.0, places=5)

    def test_tokyo_overrun_integer_position_keys(self):
        path = Path(__file__).resolve().parents[1] / "data/cdn-extra/an_pos_race10006_01_0000_00_0_0.json"
        raw, doc, data, points, rotations = load_source(path)
        self.assertEqual(data["Distance"], 2095)
        self.assertEqual(data["m_Name"], "an_pos_race10006_01_0000_00_0_0")
        for i in (0, 1, 500, 999, 1000):
            p, q = sample(points, rotations, i)
            self.assertEqual(p, [F32(x) for x in points[i]])
            self.assertAlmostEqual(sum(x * x for x in q), 1.0, places=5)

    def test_tokyo_real_overrun_seam(self):
        root = Path(__file__).resolve().parents[1] / "data/cdn-extra"
        main, lane, over = load_course_lane(
            root / "an_pos_race10006_00_1600_00_0_0.json", "left",
            root / "an_pos_race10006_01_0000_00_0_0.json")
        continuity = overrun_continuity(lane)
        self.assertTrue(continuity["main_to_overrun_position_exact"])
        self.assertEqual(continuity["main_to_overrun_position_gap_m"], 0.0)
        self.assertAlmostEqual(continuity["main_to_overrun_rotation_gap_deg"], 0.05674539098981343, places=9)
        self.assertAlmostEqual(continuity["overrun_endpoint_position_gap_m"], 0.3543853759765625, places=9)
        self.assertTrue(continuity["overrun_periodic_sample_check"])
        self.assertTrue(continuity["overrun_integer_position_keys_exact"])

    def test_goal_fallback_uses_ten_metre_chord(self):
        points = [(float(i), 0.0, 0.0) for i in range(1001)]
        rotations = [(0.0, 0.0, 0.0, 1.0)] * 1001
        lane = CourseLane(points, rotations, 1000, "left")
        self.assertEqual(lane.goal_pos, [1000.0, 0.0, 0.0])
        self.assertEqual(lane.goal_dir, [1.0, 0.0, 0.0])
        p, q = lane.get_lane_transform(1010)
        self.assertEqual(p, [1010.0, 0.0, 0.0])
        self.assertEqual(q, lane.goal_rot)

    def test_overrun_uses_fmodf_and_strictly_after_goal(self):
        main_points = [(float(i), 0.0, 0.0) for i in range(1001)]
        over_points = [(float(2 * i), 1.0, 0.0) for i in range(1001)]
        rotations = [(0.0, 0.0, 0.0, 1.0)] * 1001
        lane = CourseLane(main_points, rotations, 1000, "left",
                          overrun=(over_points, rotations, 100))
        self.assertEqual(lane.get_lane_transform(1000)[0], [1000.0, 0.0, 0.0])
        self.assertEqual(lane.get_lane_transform(1100)[0], [0.0, 1.0, 0.0])
        # over_d=25 maps to frame 250 because Overrun.Distance=100.
        self.assertEqual(lane.get_lane_transform(1125)[0], [500.0, 1.0, 0.0])
        self.assertEqual(lane.transform_details(1125)["overrun_distance_m"], 25.0)
        self.assertEqual(fmodf(125, 100), 25.0)

    def test_overrun_uses_same_rotation_fix(self):
        points = [(float(i), 0.0, 0.0) for i in range(1001)]
        rotations = [(0.0, 0.0, 0.0, 1.0)] * 1001
        lane = CourseLane(points, rotations, 1000, "right",
                          overrun=(points, rotations, 100))
        self.assertEqual(lane.get_lane_transform(1100)[1], rotation_fix("right"))


if __name__ == "__main__":
    unittest.main()
