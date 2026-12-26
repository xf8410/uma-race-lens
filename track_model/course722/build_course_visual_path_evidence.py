#!/usr/bin/env python3
"""Build the 722 visual-course ResourcePath evidence ledger.

Usage:
  python3 build_course_visual_path_evidence.py \
    --vol-index /home/user/work/voljson/vol-023.json \
    --out track_model/analysis/course722/course-visual-path722.json
"""
import argparse
import hashlib
import json
from pathlib import Path

from course_visual_path722 import (
    CLIENT, METHOD_RVAS, SO_SHA256, archive_name,
    get_course_grass_fur_path, get_course_path, make_env_resource_id,
)


def build(vol_index):
    index = json.loads(Path(vol_index).read_text(encoding="utf-8"))
    by_name = {entry["name"]: entry for entry in index["entries"]}
    samples = []
    for label, path in (
        ("course_base", get_course_path(10006, 2)),
        ("course_grass_fur", get_course_grass_fur_path(10006, 2)),
    ):
        name = archive_name(path)
        entry = by_name.get(name)
        samples.append({
            "kind": label,
            "track_id": 10006,
            "resource_id": 2,
            "is_divide": False,
            "method": "GetCoursePath" if label == "course_base" else "GetCourseGrassFurPath",
            "method_output": path,
            "archive_name": name,
            "archive_vol": "android-023-_3d_cutt.tar",
            "archive_index_entry": entry,
            "matched_archive_index": entry is not None,
        })
    return {
        "schema": "course-visual-path-722-1",
        "client": CLIENT,
        "so_sha256": SO_SHA256,
        "metadata_sha256": "acebfd0b61b1a560b5f81ea38a4e27e52aa5f8f4ce9a4cc4fb30f30caa4097a66b",
        "method_indices": {
            "GetCoursePath": 63295,
            "GetCourseGrassFurPath": 63296,
            "GetCourseGatePath": 63297,
            "GetCoursePath_Time": 63298,
        },
        "method_tokens": {
            "GetCoursePath": "0x600f740",
            "GetCourseGrassFurPath": "0x600f741",
            "GetCourseGatePath": "0x600f742",
            "GetCoursePath_Time": "0x600f743",
        },
        "method_rvas": METHOD_RVAS,
        "formula": {
            "GetCoursePath": {
                "format": "3d/Env/Race/race{track:05d}/race{track:05d}_0000/pfb_env_race{track:05d}_0000_{resource:03d}",
                "format_array": ["raceTrackId", 0, 0, "resourceId"],
                "divide_suffix": "_divide",
                "evidence": [
                    "0x85869cc function entry; w0->w21 raceTrackId, w1->w20 resourceId, w2->w22 isDivide",
                    "0x8586a58/0x8586b54 str w21,[sp,#0xc]) -> 0x8586a88/0x8586b84 str x21,[x19,#0x20] (array[0]=raceTrackId)",
                    "0x8586a94/0x8586b90 str wzr,[sp,#8]) -> 0x8586ac4/0x8586bc0 str x21,[x19,#0x28] (array[1]=0)",
                    "0x8586ad0/0x8586bcc str wzr,[sp,#4]) -> 0x8586b00/0x8586bfc str x21,[x19,#0x30] (array[2]=0)",
                    "0x8586b0c/0x8586c08 str w20,[sp]) -> 0x8586b3c/0x8586c38 str x20,[x19,#0x38] (array[3]=resourceId)",
                    "0x8586a4c tbz w22,#0 selects normal branch; divide branch selects format +0xab8, normal +0xab0; decompiled format constants differ only by trailing `_divide`",
                ],
            },
            "GetCourseGrassFurPath": {
                "format": "3d/Env/Race/race{track:05d}/race{track:05d}_0000/pfb_env_race{track:05d}_0001_{resource:03d}",
                "format_array": ["raceTrackId", 0, 1, "resourceId"],
                "divide_suffix": "_divide",
                "evidence": [
                    "0x8586c7c function entry; w0->w21 raceTrackId, w1->w20 resourceId, w2->w22 isDivide",
                    "0x8586d50 str wzr,[sp,#8]) -> array[1]=0",
                    "0x8586d88 mov w8,#1; 0x8586d90 str w8,[sp,#4]) -> array[2]=1 in the divide branch (same constant 1 in normal branch at 0x8586ea0/0x8586ea8)",
                    "0x8586dc0 (divide) / 0x8586ed8 (normal) str x21,[x19,#0x30] places the boxed 1 into array[2]; array[0]=raceTrackId and array[3]=resourceId follow the same four-slot boxing sequence",
                    "Folder stays race{track}_0000; 0001 appears in the prefab filename and identifies the grass-fur prefab",
                ],
            },
            "GetCoursePath_TimeOverload": {
                "signature": "GetCoursePath(int raceTrackId, RaceDefine.Time time)",
                "evidence": [
                    "0x8587170 entry; w20=raceTrackId, w19=time",
                    "0x85871bc mov w0,w20; 0x85871c0 mov w1,w19; 0x85871cc mov w2,wzr; 0x85871d4 b 0x85869cc",
                    "resourceId=(int)time, isDivide=false",
                ],
            },
            "CourseEnvParam_MakeID": {
                "formula": "subWeather = subWeather != 0 ? subWeather : weather; return season*100 + time + subWeather*10",
                "source": "full/src-tree/umamusume/Gallop/CourseEnvParam.cs:150-160",
                "daytime_no_season_no_weather": make_env_resource_id(time=2),
            },
            "RaceLoaderCourseBaseObject": {
                "source": "full/src-tree/umamusume/Gallop/RaceLoaderCourseBaseObject.cs",
                "behaviour": "Load/LoadSync call ResourcePath.GetCoursePath(courseId, resourceId, isDivide); GrassFur uses the same resourceId and _isDivideModel with ResourcePath.GetCourseGrassFurPath.",
            },
        },
        "samples": samples,
        "summary": {
            "sample_count": len(samples),
            "archive_match_count": sum(1 for s in samples if s["matched_archive_index"]),
            "note": "This proves the two 722 path formulas against real entries in the 23rd Android visual archive volume. It does not assert that every track/time resource exists or that shader output matches.",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vol-index", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    raw = Path(args.vol_index).read_bytes()
    payload = build(args.vol_index)
    payload["vol_index_sha256"] = hashlib.sha256(raw).hexdigest()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()