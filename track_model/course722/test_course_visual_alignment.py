#!/usr/bin/env python3
"""Validate the committed Tokyo logical-centerline vs visual-turf alignment."""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "analysis" / "course722" / "tokyo1600-visual"
REPORT = ROOT / "tokyo-course-daytime.alignment.json"
MARKDOWN = ROOT / "tokyo-course-daytime.alignment.md"
GLB = ROOT / "tokyo-course-daytime.glb"
CENTERLINE = ROOT.parent / "tokyo1600-overrun" / "an_pos_race10006_00_1600_00_0_0.centerline.json"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class CourseVisualAlignmentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())
        cls.overall = cls.report["alignment"]["overall"]
        cls.branches = cls.report["alignment"]["by_branch"]
        cls.layers = cls.report["turf_layer_hits"]
        cls.groups = cls.report["group_hits"]
        cls.samples = cls.report["samples"]

    def test_sources_match_committed_files(self):
        self.assertEqual(self.report["visual_glb"]["sha256"], sha256(GLB))
        self.assertEqual(self.report["centerline_json"]["sha256"], sha256(CENTERLINE))

    def test_all_samples_hit_turf(self):
        self.assertEqual(self.overall["samples"], 2311)
        self.assertEqual(self.overall["hits"], 2311)
        self.assertEqual(self.overall["hit_rate"], 1.0)
        self.assertEqual(len(self.samples), 2311)
        self.assertTrue(all(sample["hit"] for sample in self.samples))

    def test_branch_coverage(self):
        self.assertEqual(self.branches["main"]["samples"], 1001)
        self.assertEqual(self.branches["main"]["hits"], 1001)
        self.assertEqual(self.branches["overrun"]["samples"], 1310)
        self.assertEqual(self.branches["overrun"]["hits"], 1310)

    def test_turf_layers_are_disjoint_and_cover_all(self):
        self.assertEqual(self.layers["turf_lm00"]["hits"], 1428)
        self.assertEqual(self.layers["turf_lm01"]["hits"], 883)
        self.assertEqual(self.layers["overlap_hits"], 0)
        self.assertEqual(self.layers["union_hits"], 2311)
        self.assertEqual(
            sum(1 for s in self.samples if s["surface_mesh"] == "turf_lm00"), 1428
        )
        self.assertEqual(
            sum(1 for s in self.samples if s["surface_mesh"] == "turf_lm01"), 883
        )

    def test_height_error_bounds(self):
        self.assertLess(self.overall["max_abs_m"], 0.25)
        self.assertLess(self.branches["main"]["max_abs_m"], 0.15)
        self.assertLess(self.branches["overrun"]["max_abs_m"], 0.25)
        self.assertLess(self.overall["mean_abs_m"], 0.05)

    def test_non_turf_groups_have_no_hits(self):
        for name in ("base_lm", "dirt_lm", "terrain_base"):
            self.assertEqual(self.groups[name]["hits"], 0, name)

    def test_markdown_summary_exists_and_contains_counts(self):
        text = MARKDOWN.read_text()
        self.assertIn("2311 / 2311", text)
        self.assertIn("1001/1001", text)
        self.assertIn("1310/1310", text)


if __name__ == "__main__":
    unittest.main()