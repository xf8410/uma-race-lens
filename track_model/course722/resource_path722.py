#!/usr/bin/env python3
"""JP Android 722 ResourcePath race-lane names and master course mapping.

Recovered from libil2cpp_722.so (SHA256 beb7a385...e271):
  ResourcePath.GetLanePath       RVA 0x8589510
  ResourcePath.GetRoundLanePath  RVA 0x85897f8
RaceType overloads map raceType == 3 to StoryRace (pathType=1), otherwise 0.
"""
import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

GROUND_NAMES = {1: "Turf", 2: "Dirt"}
AROUND_NAMES = {1: "None", 2: "Inner", 3: "Outer", 4: "OuterToInner"}
PATH_TYPE_NAMES = {0: "NormalRace", 1: "StoryRace"}
NAME_RE = re.compile(r"^an_pos_race(\d{4,5})_(00|01)_(\d{4})_(\d{2})_(\d)_(\d)$")


def path_type_for_race_type(race_type):
    return 1 if race_type == 3 else 0


def get_lane_path(track_id, distance, ground, around, path_type=0):
    if ground not in GROUND_NAMES or around not in AROUND_NAMES or path_type not in PATH_TYPE_NAMES:
        raise ValueError((ground, around, path_type))
    return f"an_pos_race{track_id:04d}_00_{distance:04d}_{ground - 1:02d}_{around - 1}_{path_type}"


def get_round_lane_path(track_id, ground, path_type=0):
    if ground not in GROUND_NAMES or path_type not in PATH_TYPE_NAMES:
        raise ValueError((ground, path_type))
    return f"an_pos_race{track_id:04d}_01_0000_{ground - 1:02d}_0_{path_type}"


def decode_resource_name(name):
    match = NAME_RE.match(name)
    if not match:
        raise ValueError(name)
    track, kind, distance, ground_minus_one, around_minus_one, path_type = match.groups()
    result = {
        "name": name,
        "track_id": int(track),
        "kind": "normal" if kind == "00" else "overrun",
        "ground": int(ground_minus_one) + 1,
        "ground_name": GROUND_NAMES.get(int(ground_minus_one) + 1),
        "path_type": int(path_type),
        "path_type_name": PATH_TYPE_NAMES.get(int(path_type)),
    }
    if result["kind"] == "normal":
        result.update(distance=int(distance), around=int(around_minus_one) + 1,
                      around_name=AROUND_NAMES.get(int(around_minus_one) + 1))
    else:
        result.update(distance=None, around=None, around_name=None,
                      encoded_distance=int(distance), encoded_around_minus_one=int(around_minus_one))
    return result


def build_course_map(master_db, resource_index):
    raw = Path(master_db).read_bytes()
    db = sqlite3.connect(f"file:{Path(master_db).resolve()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(
        "SELECT id, race_track_id, distance, ground, inout FROM race_course_set ORDER BY id")]
    db.close()
    index_raw = Path(resource_index).read_bytes()
    index_doc = json.loads(index_raw)
    names = {entry["name"] for entry in index_doc["entries"]}
    courses = []
    for row in rows:
        normal = get_lane_path(row["race_track_id"], row["distance"], row["ground"], row["inout"])
        overrun = get_round_lane_path(row["race_track_id"], row["ground"])
        courses.append({
            "course_id": row["id"], "track_id": row["race_track_id"],
            "distance": row["distance"], "ground": row["ground"],
            "ground_name": GROUND_NAMES[row["ground"]], "around": row["inout"],
            "around_name": AROUND_NAMES[row["inout"]],
            "normal_resource": normal, "normal_resource_in_index": normal in names,
            "overrun_resource": overrun, "overrun_resource_in_index": overrun in names,
        })
    missing = [c["course_id"] for c in courses if not c["normal_resource_in_index"]]
    return {
        "schema": "course-resource-map-722-1",
        "evidence": {
            "client": "JP Android versionCode 722 / 2.34.0",
            "so_sha256": "beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271",
            "GetLanePath_rva": "0x8589510", "GetRoundLanePath_rva": "0x85897f8",
            "master_sha256": hashlib.sha256(raw).hexdigest(),
            "resource_index_name": Path(resource_index).name,
            "resource_index_sha256": hashlib.sha256(index_raw).hexdigest(),
            "resource_index_count": len(names),
        },
        "summary": {
            "course_set_count": len(courses),
            "normal_resource_match_count": len(courses) - len(missing),
            "normal_resource_missing_count": len(missing),
            "normal_resource_missing_course_ids": missing,
            "note": "Missing index entries are resource-snapshot coverage gaps, not ambiguous path mappings. Master version is recorded by hash and is not asserted to be client 722.",
        },
        "courses": courses,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--master-db", required=True)
    ap.add_argument("--resource-index", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    payload = build_course_map(args.master_db, args.resource_index)
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
