#!/usr/bin/env python3
"""Explicit opt-in loader for the JP minimal trusted-course manifest.

No guide geometry, visual mesh or built-in STUB is used as a fallback. Physical
slope units and metric lane scales remain candidates; source hashes are checked
before a course can be constructed.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from .course import Course


SCHEMA = "jp-minimal-trusted-course-v1"
TRACK_ROOT = Path(__file__).resolve().parents[1]


class TrustedCourseError(ValueError):
    """The trusted input is missing, inconsistent or not from the pinned snapshot."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_file(record: dict[str, Any], track_root: Path, label: str) -> None:
    path = track_root / record["path"]
    if not path.is_file():
        raise TrustedCourseError(f"Missing {label}: {path}")
    if path.stat().st_size != record["bytes"] or _sha256(path) != record["sha256"]:
        raise TrustedCourseError(f"Source hash/size mismatch for {label}: {path}")


def _check_interval(row: dict[str, Any], distance: float, label: str) -> None:
    start, end = row["from_m"], row["to_m"]
    if not (0 <= start < end <= distance):
        raise TrustedCourseError(f"Invalid {label} interval: {start}..{end}, distance={distance}")


def validate_manifest(manifest: dict[str, Any], track_root: Path = TRACK_ROOT) -> dict[str, int]:
    if manifest.get("schema") != SCHEMA:
        raise TrustedCourseError(f"Unsupported schema: {manifest.get('schema')}")
    for label, record in manifest["source_files"].items():
        _check_file(record, track_root, label)

    courses = manifest.get("courses", [])
    ids = [int(row["course_id"]) for row in courses]
    if len(ids) != len(set(ids)):
        raise TrustedCourseError("Duplicate course_id in trusted manifest")
    segment_count = 0
    centerline_count = 0
    for course in courses:
        course_id = int(course["course_id"])
        identity = course["identity"]
        if int(identity["id"]) != course_id or identity["distance"] <= 0:
            raise TrustedCourseError(f"Invalid identity for {course_id}")
        distance = float(identity["distance"])
        official = course["official_segments"]
        for corner in official["corners"]:
            _check_interval(corner, distance, f"corner {course_id}")
            if corner["length_m"] != corner["to_m"] - corner["from_m"]:
                raise TrustedCourseError(f"Corner length mismatch for {course_id}")
        for straight in official["straights"]:
            _check_interval(straight, distance, f"straight {course_id}")
            if straight["source_param_type"] != 2:
                raise TrustedCourseError(f"Straight provenance mismatch for {course_id}")
        if not official["straights"] or official["straights"][-1]["to_m"] != distance:
            raise TrustedCourseError(f"Final straight does not finish at Distance for {course_id}")
        for slope in official["slopes"]:
            _check_interval(slope, distance, f"slope {course_id}")
            raw = slope["slope_raw"]
            if slope["unit_status"] != "candidate_not_official_unit":
                raise TrustedCourseError(f"Slope candidate was improperly promoted for {course_id}")
            if slope["slope_percent_candidate"] != raw / 10000:
                raise TrustedCourseError(f"Slope candidate calculation mismatch for {course_id}")
            if (raw > 0) != (slope["direction"] == "up"):
                raise TrustedCourseError(f"Slope direction mismatch for {course_id}")
        segment_count += sum(len(official[kind]) for kind in ("corners", "straights", "slopes"))
        if not any(row["param_type"] == 0 for row in official["raw_course_params"]):
            raise TrustedCourseError(f"Missing raw corner params for {course_id}")
        if not any(row["param_type"] == 2 for row in official["raw_course_params"]):
            raise TrustedCourseError(f"Missing raw straight params for {course_id}")

        candidates = course["candidates"]
        if candidates["lane_max_raw"] != identity["float_lane_max"]:
            raise TrustedCourseError(f"Raw lane width mismatch for {course_id}")
        if candidates["metres_per_lane_raw_unit"] is not None:
            raise TrustedCourseError(f"Metric lane scale was improperly promoted for {course_id}")

        mapping = course["centerline"]["mapping_722"]
        if int(mapping["course_id"]) != course_id:
            raise TrustedCourseError(f"CourseLane mapping mismatch for {course_id}")
        for kind in ("normal", "overrun"):
            lane = course["centerline"][kind]
            _check_file(lane["raw_json"], track_root, f"{kind} CourseLane {course_id}")
            if lane["sample_count"] != 1001 or lane["distance_internal"] <= 0:
                raise TrustedCourseError(f"Invalid {kind} CourseLane samples for {course_id}")
            if lane["resource_name"] != mapping[f"{kind}_resource"]:
                raise TrustedCourseError(f"{kind} resource name mismatch for {course_id}")
            centerline_count += 1
        if course["centerline"]["normal"]["distance_internal"] != distance:
            raise TrustedCourseError(f"Logical Distance mismatch for {course_id}")
    return {
        "course_count": len(courses),
        "segment_count": segment_count,
        "centerline_resource_count": centerline_count,
        "pinned_source_count": len(manifest["source_files"]),
    }


@lru_cache(maxsize=8)
def _validated_manifest(manifest_path: str, track_root: str) -> dict[str, Any]:
    path = Path(manifest_path)
    root = Path(track_root)
    with path.open("r", encoding="utf-8-sig") as handle:
        manifest = json.load(handle)
    manifest["_validation"] = validate_manifest(manifest, root)
    manifest["_manifest_path"] = str(path)
    manifest["_manifest_sha256"] = _sha256(path)
    return manifest


def load_trusted_course(
    manifest_path: str | os.PathLike[str],
    course_id: int,
    track_root: str | os.PathLike[str] = TRACK_ROOT,
) -> Course:
    root = Path(track_root).resolve()
    path = Path(manifest_path)
    if not path.is_absolute():
        path = root / path
    path = path.resolve()
    manifest = _validated_manifest(str(path), str(root))
    hit = next((row for row in manifest["courses"] if int(row["course_id"]) == int(course_id)), None)
    if hit is None:
        raise TrustedCourseError(f"Course {course_id} is not present in {path.name}; refusing fallback")

    identity = hit["identity"]
    official = hit["official_segments"]
    segments = []
    for row in official["corners"]:
        segments.append({"name": f"コーナー{row['corner_no']}", "from_m": row["from_m"], "to_m": row["to_m"]})
    for row in official["straights"]:
        segments.append({"name": f"直線{row['front_type']}", "from_m": row["from_m"], "to_m": row["to_m"]})
    for row in official["slopes"]:
        segments.append({
            "name": "上り坂" if row["direction"] == "up" else "下り坂",
            "from_m": row["from_m"],
            "to_m": row["to_m"],
            "slope_raw": row["slope_raw"],
            "slope_percent": row["slope_percent_candidate"],
            "unit_status": row["unit_status"],
        })
    raw = {
        "course_id": int(course_id),
        "race_track_id": identity["race_track_id"],
        "turn": identity["turn"],
        "tight_track": identity["tight_track"],
        "distance_m": identity["distance"],
        "title": hit["display"]["title"],
        "segments": segments,
        "identity": identity,
        "official_segments": official,
        "centerline": hit["centerline"],
    }
    course = Course(raw, f"trusted:{SCHEMA}:{course_id}")
    course.lane_max_raw = identity["float_lane_max"]
    course.centerline = hit["centerline"]
    course.trust = {
        "schema": SCHEMA,
        "manifest_path": str(path),
        "manifest_sha256": manifest["_manifest_sha256"],
        "validation": manifest["_validation"],
        "slope_percent_status": "candidate_not_promoted",
        "metric_lane_scale_status": "unresolved",
    }
    return course
