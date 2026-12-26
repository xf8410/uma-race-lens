#!/usr/bin/env python3
"""Validate the committed Tokyo 722 official visual-course GLB snapshot."""
import hashlib
import json
import unittest
from pathlib import Path

import trimesh

ROOT = Path(__file__).resolve().parents[1] / "analysis" / "course722" / "tokyo1600-visual"
GLB = ROOT / "tokyo-course-daytime.glb"
REPORT = ROOT / "tokyo-course-daytime.validation.json"
SOURCES = ROOT / "sources.json"


class CourseVisualTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())
        cls.sources = json.loads(SOURCES.read_text())
        cls.scene = trimesh.load(str(GLB), force="scene", process=False)

    def test_glb_sha256_matches_report(self):
        digest = hashlib.sha256(GLB.read_bytes()).hexdigest()
        self.assertEqual(digest, self.report["output_sha256"])
        self.assertEqual(GLB.stat().st_size, self.report["output_size"])

    def test_counts_and_glb_load(self):
        counts = self.report["counts"]
        self.assertEqual(counts["transforms"], 92)
        self.assertEqual(counts["mesh_renderers"], 59)
        self.assertEqual(counts["exported_mesh_parts"], 59)
        self.assertEqual(counts["vertices"], 219220)
        self.assertEqual(counts["triangles"], 178164)
        self.assertEqual(counts["materials"], 11)
        self.assertEqual(counts["textures"], 5)
        self.assertEqual(len(self.scene.geometry), 59)
        self.assertEqual(len(self.report["parts"]), 59)

    def test_required_visual_meshes_and_materials_are_present(self):
        names = {part["mesh_name"] for part in self.report["parts"]}
        for name in ("base_lm00", "base_lm01", "turf_lm00", "turf_lm01", "dirt_lm00", "dirt_lm01", "fence01", "fence08", "halon_base"):
            self.assertIn(name, names)
        materials = set(self.report["materials"])
        self.assertIn("mtl_env_race10006_0000_002_turf00_lm00", materials)
        self.assertIn("mtl_env_race10006_0000_002_turf00_lm01", materials)
        self.assertEqual(len(materials), 11)

    def test_external_refs_resolved(self):
        self.assertEqual(self.report["unresolved_optional_shader_or_lightmap_references"], [])

    def test_source_manifest_hashes(self):
        self.assertEqual(len(self.sources["entries"]), 10)
        self.assertEqual({e["volume"] for e in self.sources["entries"]}, {23, 26})
        self.assertEqual(len({e["hash"] for e in self.sources["entries"]}), 10)
        self.assertTrue(all(len(e["decrypted_sha256"]) == 64 for e in self.sources["entries"]))


if __name__ == "__main__":
    unittest.main()