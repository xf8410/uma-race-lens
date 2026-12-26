#!/usr/bin/env python3
"""Acceptance checks for the Blender preview stills of the Tokyo visual course."""
import hashlib
import json
import struct
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREVIEW = ROOT / "track_model" / "analysis" / "course722" / "tokyo1600-visual" / "preview"
MANIFEST = PREVIEW / "preview.json"


class CoursePreview722Test(unittest.TestCase):
    def test_manifest_images_exist_and_match_hashes(self):
        doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "course-visual-preview-722-1")
        self.assertEqual(len(doc["images"]), 2)
        for item in doc["images"]:
            path = PREVIEW / item["file"]
            data = path.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual((width, height), (1280, 720))
            self.assertEqual(len(data), item["bytes"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])

    def test_camera_uses_expected_centerline_conversion(self):
        doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
        centerline = ROOT / "track_model" / "analysis" / "course722" / "tokyo1600-overrun" / "an_pos_race10006_00_1600_00_0_0.centerline.json"
        samples = json.loads(centerline.read_text(encoding="utf-8"))["samples"]
        p0 = samples[0]["position"]
        p25 = samples[25]["position"]
        eye = doc["camera"]["start"]["eye_blender"]
        target = doc["camera"]["start"]["target_blender"]
        self.assertAlmostEqual(eye[0], p0[0], places=6)
        self.assertAlmostEqual(eye[1], -p0[2], places=6)
        self.assertAlmostEqual(eye[2], p0[1] + 3.0, places=6)
        self.assertAlmostEqual(target[0], p25[0], places=6)
        self.assertAlmostEqual(target[1], -p25[2], places=6)
        self.assertAlmostEqual(target[2], p25[1] + 0.6, places=6)

    def test_preview_records_shader_limitation(self):
        doc = json.loads(MANIFEST.read_text(encoding="utf-8"))
        joined = " ".join(doc["limitations"] + doc["observations"])
        self.assertIn("not an official shader render", joined)
        self.assertIn("alpha MASK approximation", joined)


if __name__ == "__main__":
    unittest.main()