#!/usr/bin/env python3
"""Build the two-course JP minimal trusted manifest from local official exports."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


TRACK_ROOT = Path(__file__).resolve().parents[1]
COURSE_IDS = (10602, 10809)
SCHEMA = "jp-minimal-trusted-course-v1"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative(path: Path) -> str:
    return path.relative_to(TRACK_ROOT).as_posix()


def source_info(path: Path) -> dict[str, Any]:
    return {"path": relative(path), "bytes": path.stat().st_size, "sha256": sha256(path)}


def straights(course: dict[str, Any]) -> list[dict[str, int]]:
    result = []
    pending: dict[str, int] | None = None
    marks = sorted(course["segment_marks_type2"], key=lambda row: row["distance"])
    for mark in marks:
        kind, front_type = mark["values"][:2]
        if kind == 1:
            if pending is not None:
                raise ValueError(f"Nested straight in {course['course_id']}")
            pending = {"start": mark["distance"], "front_type": front_type}
        elif kind == 2:
            if pending is None:
                raise ValueError(f"Unpaired straight end in {course['course_id']}")
            result.append({
                "from_m": pending["start"],
                "to_m": mark["distance"],
                "front_type": pending["front_type"],
                "source_param_type": 2,
            })
            pending = None
    if pending is not None:
        raise ValueError(f"Unfinished straight in {course['course_id']}")
    return result


def lane_info(resource_name: str) -> dict[str, Any]:
    path = TRACK_ROOT / "data" / "course-official" / "raw-json" / "an_pos" / f"{resource_name}.json"
    raw = load_json(path)
    objects = [row["data"] for row in raw["objects"] if row.get("data", {}).get("m_Name") == resource_name]
    if len(objects) != 1:
        raise ValueError(f"Expected one {resource_name} object, found {len(objects)}")
    data = objects[0]
    count = len(data["key"]["valueX"])
    if count != 1001 or any(len(data["key"][f"value{axis}"]) != count for axis in "XYZ"):
        raise ValueError(f"Invalid XYZ sample count for {resource_name}")
    return {
        "resource_name": resource_name,
        "raw_json": source_info(path),
        "distance_internal": data["Distance"],
        "sample_count": count,
        "length_animation_seconds_raw": data["length"],
        "official_source": raw["source"],
    }


def main() -> None:
    data = TRACK_ROOT / "data"
    master_path = data / "master-cdn" / "race_course_set.json"
    segments_path = data / "course-official" / "course-segments.json"
    resource_map_path = TRACK_ROOT / "analysis" / "course722" / "course-resource-map722.json"
    guide_path = data / "courses.json"

    master = {int(row["id"]): row for row in load_json(master_path)}
    official = {int(row["course_id"]): row for row in load_json(segments_path)["courses"]}
    resources = {int(row["course_id"]): row for row in load_json(resource_map_path)["courses"]}
    guide = {int(row["course_id"]): row for row in load_json(guide_path)["courses"]}

    manifest = {
        "schema": SCHEMA,
        "scope": "JP only; two courses; P0/P1 data trust; no physical mechanism promotion",
        "client_geometry_evidence": "JP Android versionCode 722 / 2.34.0; master version identified by SHA only",
        "source_files": {
            "master": source_info(master_path),
            "official_segments": source_info(segments_path),
            "resource_map_722": source_info(resource_map_path),
            "guide_display_only": source_info(guide_path),
        },
        "policies": {
            "guide": "display title and human-readable venue only; never override official segments",
            "distance": "logical Distance and sampled polyline arc length are different quantities",
            "slope_percent": "slope_raw/10000 is a candidate, not an official unit conclusion",
            "lane_width": "float_lane_max is preserved raw; no universal metres-per-raw-unit is asserted",
            "missing_data": "fail explicitly; no silent guide, visual-geometry or built-in STUB fallback",
        },
        "courses": [],
    }

    for course_id in COURSE_IDS:
        identity = master[course_id]
        official_row = official[course_id]
        resource = resources[course_id]
        display = guide[course_id]
        if official_row["race_course_set"] != identity:
            raise ValueError(f"Master identity mismatch for {course_id}")
        if resource["distance"] != identity["distance"] or resource["track_id"] != identity["race_track_id"]:
            raise ValueError(f"Resource identity mismatch for {course_id}")
        if not resource["normal_resource_in_index"] or not resource["overrun_resource_in_index"]:
            raise ValueError(f"Missing CourseLane resource for {course_id}")
        normal = lane_info(resource["normal_resource"])
        overrun = lane_info(resource["overrun_resource"])
        if normal["distance_internal"] != identity["distance"]:
            raise ValueError(f"Normal Distance mismatch for {course_id}")

        slopes = []
        for row in official_row["slopes"]:
            slopes.append({
                "from_m": row["from_m"],
                "to_m": row["to_m"],
                "slope_raw": row["slope_raw"],
                "direction": row["direction"],
                "slope_percent_candidate": row["slope_percent_candidate"],
                "unit_status": "candidate_not_official_unit",
                "source_param_type": 11,
            })
        manifest["courses"].append({
            "course_id": course_id,
            "identity": identity,
            "display": {
                "title": display["title"],
                "venue": display["venue"],
                "surface": display["surface"],
                "rotation": display["rotation"],
                "source": "courses.json display only",
            },
            "official_segments": {
                "corners": official_row["corners"],
                "straights": straights(official_row),
                "slopes": slopes,
                "other_params": official_row["other_params"],
                "raw_course_params": official_row["raw_course_params"],
            },
            "centerline": {
                "mapping_722": resource,
                "normal": normal,
                "overrun": overrun,
                "coordinate_policy": "official samples retained; no forced scaling to logical Distance",
            },
            "candidates": {
                "slope_percent_formula": "slope_raw / 10000",
                "slope_percent_status": "candidate_not_promoted",
                "lane_max_raw": identity["float_lane_max"],
                "metres_per_lane_raw_unit": None,
                "lane_scale_status": "unresolved; engine proxy values are not official course data",
            },
        })

    out = data / "course-trust" / "minimal-jp-two-course-20270102.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(out),
        "bytes": out.stat().st_size,
        "sha256": sha256(out),
        "course_ids": COURSE_IDS,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
