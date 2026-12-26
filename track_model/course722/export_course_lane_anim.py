#!/usr/bin/env python3
"""Export official CourseLaneAnim samples using formulas verified on JP Android 722.

Evidence: libil2cpp_722.so SHA256 beb7a385...e271
  Distance2Time RVA 0x8e3b004: distance / Distance * 1000.0
  GetPosition    RVA 0x8e3ac9c: adjacent XYZ vector lerp
  GetRotation    RVA 0x8e3ab0c: System.Numerics Quaternion.Lerp

This exports the CourseLaneAnim centerline and in-course CourseLane rotation.
CourseLane._InitRotationFix uses Euler (0,180,0) for right-turn courses and
(0,0,0) for left-turn courses. GetLaneTransform computes rawRotation * fix.
Over-run extrapolation and visual road meshes are outside this exporter.
"""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path

F32 = lambda x: struct.unpack("<f", struct.pack("<f", float(x)))[0]
LANE_FRAME_NUM = F32(1000.0)


def arr(container, name):
    value = container[name]
    return value.get("Array", value) if isinstance(value, dict) else value


def distance_to_time(distance, course_distance):
    # ARM64: scvtf(Distance), fdiv(distance, Distance), fmul(1000.0f).
    return F32(F32(F32(distance) / F32(course_distance)) * LANE_FRAME_NUM)


def position_lerp(a, b, t):
    # One of the two algebraically equivalent branches at 722 RVA 0x8e44e88.
    # All operations are rounded to binary32. Integer key positions are exact.
    t = F32(t)
    return [F32(F32(a[i]) + F32(F32(F32(b[i]) - F32(a[i])) * t)) for i in range(3)]


def quaternion_lerp(a, b, t):
    """System.Numerics.Quaternion.Lerp: shortest hemisphere, then normalize."""
    a = [F32(x) for x in a]
    b = [F32(x) for x in b]
    t = F32(t)
    dot = F32(a[0] * b[0])
    dot = F32(dot + F32(a[1] * b[1]))
    dot = F32(dot + F32(a[2] * b[2]))
    dot = F32(dot + F32(a[3] * b[3]))
    inv_t = F32(F32(1.0) - t)
    sign = F32(1.0) if dot >= 0 else F32(-1.0)
    q = [F32(F32(a[i] * inv_t) + F32(sign * F32(b[i] * t))) for i in range(4)]
    norm = F32(math.sqrt(F32(sum(F32(x * x) for x in q))))
    if norm == 0:
        raise ValueError("Quaternion.Lerp produced a zero quaternion")
    inv_norm = F32(F32(1.0) / norm)
    return [F32(x * inv_norm) for x in q]


def quaternion_multiply(a, b):
    """Unity quaternion product a*b, following 722 GetLaneTransform ARM64."""
    ax, ay, az, aw = [F32(x) for x in a]
    bx, by, bz, bw = [F32(x) for x in b]
    return [
        F32(F32(F32(F32(aw * bx) + F32(ax * bw)) + F32(ay * bz)) - F32(az * by)),
        F32(F32(F32(az * bx) + F32(F32(aw * by) + F32(ay * bw))) - F32(ax * bz)),
        F32(F32(F32(ax * by) + F32(F32(aw * bz) + F32(az * bw))) - F32(ay * bx)),
        F32(F32(F32(F32(aw * bw) - F32(ax * bx)) - F32(ay * by)) - F32(az * bz)),
    ]


def rotation_fix(course_turn):
    # StaticVariableDefine.Race.CourseLane::.cctor, 722 RVA 0xa476294.
    if course_turn == "left":
        return [F32(0), F32(0), F32(0), F32(1)]
    if course_turn == "right":
        half_angle = F32(F32(F32(180.0) * F32(0.01745329238474369)) * F32(0.5))
        return [F32(0), F32(math.sin(half_angle)), F32(0), F32(math.cos(half_angle))]
    raise ValueError(course_turn)


def load_source(path):
    raw = Path(path).read_bytes()
    doc = json.loads(raw)
    data = doc["objects"][0]["data"] if "objects" in doc else doc.get("data", doc)
    key = data["key"]
    points = list(zip(arr(key, "valueX"), arr(key, "valueY"), arr(key, "valueZ")))
    rotations = [tuple(q[c] for c in "xyzw") for q in arr(key, "rotation")]
    if not (len(points) == len(rotations) == 1001):
        raise ValueError(f"expected 1001 position/rotation keys, got {len(points)}/{len(rotations)}")
    return raw, doc, data, points, rotations


def sample(points, rotations, frame):
    frame = F32(frame)
    index = int(frame)  # normal export domain is [0,1000], matching trunc toward zero
    if index < 0 or index >= len(points):
        raise ValueError(f"frame outside export domain: {frame}")
    if index == len(points) - 1:
        return [F32(x) for x in points[-1]], [F32(x) for x in rotations[-1]]
    t = F32(frame - F32(index))
    return position_lerp(points[index], points[index + 1], t), quaternion_lerp(rotations[index], rotations[index + 1], t)


def make_glb(samples, source_name):
    # glTF is right-handed/Y-up. Reflect Unity X and conjugate raw rotations if
    # later adding oriented nodes. This GLB contains only converted XYZ lines.
    positions = [F32(v) for s in samples for v in (-s["position"][0], s["position"][1], s["position"][2])]
    indices = [i for i in range(len(samples) - 1) for i in (i, i + 1)]
    pbuf = struct.pack("<" + "f" * len(positions), *positions)
    ibuf = struct.pack("<" + "I" * len(indices), *indices)
    binary = pbuf + ibuf
    points = [positions[i:i + 3] for i in range(0, len(positions), 3)]
    doc = {
        "asset": {"version": "2.0", "generator": "uma-race-lens CourseLaneAnim 722 exporter"},
        "scene": 0, "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": source_name + " raw centerline (X reflected)"}],
        "meshes": [{"name": source_name, "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "mode": 1}]}],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pbuf), "target": 34962},
            {"buffer": 0, "byteOffset": len(pbuf), "byteLength": len(ibuf), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": len(samples), "type": "VEC3",
             "min": [min(p[i] for p in points) for i in range(3)],
             "max": [max(p[i] for p in points) for i in range(3)]},
            {"bufferView": 1, "componentType": 5125, "count": len(indices), "type": "SCALAR"},
        ],
        "extras": {"coordinateConversion": "Unity raw (x,y,z) -> glTF (-x,y,z); centerline only", "source": source_name},
    }
    js = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binary += b"\0" * ((-len(binary)) % 4)
    return struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binary)) + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--course-id-candidates", nargs="*", type=int, default=[])
    ap.add_argument("--course-turn", choices=("left", "right"), required=True)
    args = ap.parse_args()
    raw, doc, data, points, rotations = load_source(args.source)
    source_name = doc.get("objects", [{}])[0].get("path", Path(args.source).stem) if "objects" in doc else Path(args.source).stem
    distance = int(data["Distance"])
    if distance <= 0:
        raise ValueError("Distance must be positive")
    samples = []
    fix = rotation_fix(args.course_turn)
    for i in range(1001):
        d = F32(F32(distance) * F32(F32(i) / LANE_FRAME_NUM))
        frame = distance_to_time(d, distance)
        p, raw_q = sample(points, rotations, frame)
        q = quaternion_multiply(raw_q, fix)
        samples.append({"index": i, "distance_m": d, "frame": frame, "position": p, "raw_rotation_xyzw": raw_q, "rotation_xyzw": q})
    arc = sum(math.dist(a["position"], b["position"]) for a, b in zip(samples, samples[1:]))
    max_qerr = max(abs(sum(x * x for x in s["rotation_xyzw"]) - 1.0) for s in samples)
    payload = {
        "schema": "course-lane-anim-722-2",
        "source": {"name": source_name, "sha256": hashlib.sha256(raw).hexdigest(), "client": "JP Android versionCode 722 / 2.34.0", "method_rvas": {"Distance2Time": "0x8e3b004", "GetPosition": "0x8e3ac9c", "GetRotation": "0x8e3ab0c", "CourseLane._InitRotationFix": "0x8cb2e9c", "CourseLane.GetLaneTransform": "0x8cb3400", "StaticVariableDefine.Race.CourseLane.cctor": "0xa476294"}},
        "track_id": int(data["name"].split("race")[-1].split("_")[0]) if "race" in data.get("name", "") else None,
        "resource_name": data.get("name"), "distance_m": distance, "length_field": data.get("length"),
        "course_id_candidates_by_track_distance_only": args.course_id_candidates,
        "coordinate_system": "Unity raw XYZ positions; rotation_xyzw is in-course CourseLane rotation after the fixed turn correction",
        "course_turn": args.course_turn, "rotation_fix_xyzw": fix,
        "interpolation": {"distance_to_frame": "distance / Distance * 1000 (binary32)", "position": "adjacent XYZ lerp", "raw_rotation": "System.Numerics.Quaternion.Lerp, shortest hemisphere + normalize", "lane_rotation": "raw_rotation * rotation_fix; right=(0,180,0) Euler, left=identity"},
        "limitations": ["Logical centerline only; no road mesh, width, terrain, fence or materials", "Only the normal 0..Distance domain is exported; over-run goal/straight extrapolation is not included", "Course ID candidates are not a verified suffix-to-course mapping"],
        "samples": samples,
    }
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = data.get("name") or Path(args.source).stem
    (out / f"{stem}.centerline.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    (out / f"{stem}.glb").write_bytes(make_glb(samples, stem))
    validation = {
        "source_sha256": payload["source"]["sha256"], "sample_count": len(samples), "distance_m": distance,
        "first_frame": samples[0]["frame"], "last_frame": samples[-1]["frame"],
        "integer_position_keys_exact": all(sample(points, rotations, i)[0] == [F32(x) for x in points[i]] for i in range(1001)),
        "polyline_arc_length_m": arc, "arc_minus_Distance_m": arc - distance,
        "max_sample_quaternion_norm_error": max_qerr,
        "max_raw_quaternion_norm_error": max(abs(sum(x * x for x in s["raw_rotation_xyzw"]) - 1.0) for s in samples),
        "midpoint_position_check": sample(points, rotations, 500.5)[0] == position_lerp(points[500], points[501], 0.5),
        "in_course_world_rotation_complete": True, "world_rotation_complete": False,
        "overrun_transform_complete": False, "course_suffix_mapping_complete": False,
    }
    (out / f"{stem}.validation.json").write_text(json.dumps(validation, indent=2) + "\n")
    print(json.dumps(validation, indent=2))


if __name__ == "__main__":
    main()
