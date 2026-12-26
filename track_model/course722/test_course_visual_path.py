#!/usr/bin/env python3
"""Tests for 722 visual-course ResourcePath formulas and archive evidence."""
import json
import unittest
from pathlib import Path

from course_visual_path722 import (
    archive_name,
    get_course_grass_fur_path,
    get_course_path,
    make_env_resource_id,
)

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "track_model" / "analysis" / "course722" / "course-visual-path722.json"


class CourseVisualPath722Test(unittest.TestCase):
    def test_daytime_course_base_path_matches_archive(self):
        path = get_course_path(10006, 2)
        self.assertEqual(
            path,
            "3d/Env/Race/race10006/race10006_0000/pfb_env_race10006_0000_002",
        )
        self.assertEqual(
            archive_name(path),
            "3d/env/race/race10006/race10006_0000/pfb_env_race10006_0000_002",
        )

    def test_daytime_grass_fur_path_matches_archive(self):
        path = get_course_grass_fur_path(10006, 2)
        self.assertEqual(
            path,
            "3d/Env/Race/race10006/race10006_0000/pfb_env_race10006_0001_002",
        )
        self.assertEqual(
            archive_name(path),
            "3d/env/race/race10006/race10006_0000/pfb_env_race10006_0001_002",
        )

    def test_divide_suffix(self):
        self.assertTrue(get_course_path(10006, 2, True).endswith("_0000_002_divide"))
        self.assertTrue(
            get_course_grass_fur_path(10006, 2, True).endswith("_0001_002_divide")
        )

    def test_course_env_make_id(self):
        self.assertEqual(make_env_resource_id(), 2)
        self.assertEqual(make_env_resource_id(time=2), 2)
        self.assertEqual(make_env_resource_id(season=1, weather=0, time=2), 102)
        self.assertEqual(make_env_resource_id(season=2, weather=1, time=2), 212)
        self.assertEqual(make_env_resource_id(season=0, weather=3, time=2), 32)

    def test_evidence_ledger_hashes_and_sizes(self):
        doc = json.loads(EVIDENCE.read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "course-visual-path-722-1")
        self.assertEqual(doc["summary"]["archive_match_count"], 2)
        self.assertEqual(doc["method_rvas"]["ResourcePath.GetCoursePath"], "0x85869cc")
        self.assertEqual(doc["method_rvas"]["ResourcePath.GetCourseGrassFurPath"], "0x8586c7c")
        self.assertEqual(
            doc["formula"]["GetCourseGrassFurPath"]["format_array"],
            ["raceTrackId", 0, 1, "resourceId"],
        )
        for sample in doc["samples"]:
            entry = sample["archive_index_entry"]
            self.assertTrue(sample["matched_archive_index"])
            self.assertEqual(entry["name"], sample["archive_name"])
            if sample["kind"] == "course_base":
                self.assertEqual(entry["size"], 3641430)
                self.assertEqual(
                    entry["sha256"],
                    "c985b684d670d88b36f163ffebd191e10eda390ca4ee1f19c7e2d3561ef9f092",
                )
            else:
                self.assertEqual(entry["size"], 42387)
                self.assertEqual(
                    entry["sha256"],
                    "12f685973fe5cdc5e867e1f5aff94e6bf89e0b3c31a48ab203afaf89bfe314ac",
                )


if __name__ == "__main__":
    unittest.main()