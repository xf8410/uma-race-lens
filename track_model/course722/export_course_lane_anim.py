#!/usr/bin/env python3
"""Export official CourseLaneAnim samples using formulas verified on JP Android 722.

Evidence: libil2cpp_722.so SHA256 beb7a385...e271
  Distance2Time RVA 0x8e3b004: distance / Distance * 1000.0
  GetPosition    RVA 0x8e3ac9c: adjacent XYZ vector lerp
  GetRotation    RVA 0x8e3ab0c: System.Numerics Quaternion.Lerp

  CourseLane._InitRotationFix RVA 0x8cb2e9c: rawRotation * rotationFix
  CourseLane.GetLaneTransform   RVA 0x8cb3400: main/over-run/goal branches
  CourseLane._InitGoal          RVA 0x8cb3060: goal position/direction/rotation
  ResourcePath.GetLanePath      RVA 0x8589510: suffix = ground-1, around-1, pathType

This exports the logical centerline and in-course CourseLane rotation. Visual
road meshes, width, terrain, fences and materials remain outside this exporter.
"""
import argparse
import hashlib
import json
import math
import struct
from pathlib import Path

from resource_path722 import decode_resource_name, get_lane_path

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
    # _InitRotationFix RVA 0x8cb2e9c uses `tst w20,#1`: odd turn selects the
    # 180-degree Y quaternion; even turn (left=2 and straight=4) selects identity.
    if course_turn in ("left", "straight"):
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


def fmodf(a, b):
    """The imported C fmodf used by 722 GetLaneTransform, rounded to binary32."""
    return F32(math.fmod(F32(a), F32(b)))


def quaternion_angle_degrees(a, b):
    dot = min(1.0, abs(sum(x * y for x, y in zip(a, b))))
    return math.degrees(2.0 * math.acos(dot))


def overrun_continuity(lane):
    if lane.overrun is None:
        return None
    over_points, over_rotations, over_distance = lane.overrun
    main_end = lane.get_lane_transform(lane.distance)
    over_start = lane._sample_anim(over_points, over_rotations, 0, over_distance)[:2]
    over_end = lane._sample_anim(over_points, over_rotations, over_distance, over_distance)[:2]
    periodic = lane.get_lane_transform(F32(lane.distance + over_distance))
    return {
        "main_end_position": main_end[0], "overrun_start_position": over_start[0],
        "main_to_overrun_position_gap_m": math.dist(main_end[0], over_start[0]),
        "main_to_overrun_position_exact": main_end[0] == over_start[0],
        "main_to_overrun_rotation_gap_deg": quaternion_angle_degrees(main_end[1], over_start[1]),
        "overrun_endpoint_position_gap_m": math.dist(over_start[0], over_end[0]),
        "overrun_endpoint_rotation_gap_deg": quaternion_angle_degrees(over_start[1], over_end[1]),
        "overrun_periodic_sample_check": periodic == over_start,
        "overrun_integer_position_keys_exact": all(
            sample(over_points, over_rotations, i)[0] == [F32(x) for x in over_points[i]]
            for i in range(1001)),
    }


class CourseLane:
    """CourseLane main, over-run and goal fallback transforms from 722 ARM64."""

    def __init__(self, points, rotations, distance, course_turn, overrun=None):
        self.points, self.rotations = points, rotations
        self.distance = int(distance)
        self.course_turn = course_turn
        self.fix = rotation_fix(course_turn)
        self.overrun = overrun  # (points, rotations, Distance), or None
        # _InitGoal samples D-10 and D. At D, GetLaneTransform still uses the
        # main curve because its ARM64 branch is main.Distance >= distance.
        previous, _ = self.get_lane_transform(F32(self.distance - 10))
        self.goal_pos, self.goal_rot = self.get_lane_transform(self.distance)
        self.goal_dir = [F32(F32(self.goal_pos[i] - previous[i]) * F32(0.1)) for i in range(3)]

    def _sample_anim(self, points, rotations, distance, course_distance):
        frame = distance_to_time(distance, course_distance)
        position, raw_rotation = sample(points, rotations, frame)
        return position, quaternion_multiply(raw_rotation, self.fix), frame

    def transform_details(self, distance):
        distance = F32(distance)
        if distance <= F32(self.distance):
            p, q, frame = self._sample_anim(self.points, self.rotations, distance, self.distance)
            # Return the true raw curve rotation directly; no inverse-fix approximation.
            _, raw_q = sample(self.points, self.rotations, frame)
            return {"position": p, "rotation_xyzw": q, "raw_rotation_xyzw": raw_q,
                    "frame": frame, "branch": "main", "overrun_distance_m": None}
        remaining = F32(distance - F32(self.distance))
        if self.overrun is not None:
            over_points, over_rotations, over_distance = self.overrun
            wrapped = fmodf(remaining, over_distance)
            p, q, frame = self._sample_anim(over_points, over_rotations, wrapped, over_distance)
            _, raw_q = sample(over_points, over_rotations, frame)
            return {"position": p, "rotation_xyzw": q, "raw_rotation_xyzw": raw_q,
                    "frame": frame, "branch": "overrun", "overrun_distance_m": wrapped}
        position = [F32(self.goal_pos[i] + F32(self.goal_dir[i] * remaining)) for i in range(3)]
        return {"position": position, "rotation_xyzw": [F32(x) for x in self.goal_rot],
                "raw_rotation_xyzw": None, "frame": None, "branch": "goal_fallback",
                "overrun_distance_m": remaining}

    def get_lane_transform(self, distance):
        detail = self.transform_details(distance)
        return detail["position"], detail["rotation_xyzw"]


def load_course_lane(main_source, course_turn, overrun_source=None):
    raw, doc, data, points, rotations = load_source(main_source)
    overrun = None
    overrun_loaded = None
    if overrun_source:
        over_raw, over_doc, over_data, over_points, over_rotations = load_source(overrun_source)
        overrun = (over_points, over_rotations, int(over_data["Distance"]))
        overrun_loaded = (over_raw, over_doc, over_data)
    return (raw, doc, data, points, rotations), CourseLane(points, rotations, data["Distance"], course_turn, overrun), overrun_loaded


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
    ap.add_argument("--course-id", type=int)
    ap.add_argument("--course-id-candidates", nargs="*", type=int, default=[],
                    help="Legacy track+distance candidates; prefer --course-id with --master-db")
    ap.add_argument("--master-db", help="Verify --course-id against race_course_set")
    ap.add_argument("--course-turn", choices=("left", "right", "straight"), required=True)
    ap.add_argument("--overrun-source", help="Optional raw CourseOverRunLaneAnim JSON")
    ap.add_argument("--end-distance", type=float, help="Export beyond Distance; default is Distance")
    args = ap.parse_args()
    (raw, doc, data, points, rotations), lane, overrun_loaded = load_course_lane(
        args.source, args.course_turn, args.overrun_source)
    source_name = doc.get("objects", [{}])[0].get("path", Path(args.source).stem) if "objects" in doc else Path(args.source).stem
    distance = int(data["Distance"])
    if distance <= 0:
        raise ValueError("Distance must be positive")
    resource_name = data.get("name") or data.get("m_Name") or Path(args.source).stem
    decoded = decode_resource_name(resource_name)
    course_id_verified = False
    master_verification = None
    if args.master_db:
        if args.course_id is None:
            raise ValueError("--master-db requires --course-id")
        import sqlite3
        master_raw = Path(args.master_db).read_bytes()
        db = sqlite3.connect(f"file:{Path(args.master_db).resolve()}?mode=ro", uri=True)
        row = db.execute("SELECT race_track_id, distance, ground, inout FROM race_course_set WHERE id=?",
                         (args.course_id,)).fetchone()
        db.close()
        if row is None:
            raise ValueError(f"course_id {args.course_id} not in race_course_set")
        expected = get_lane_path(*row)
        course_id_verified = expected == resource_name
        master_verification = {"sha256": hashlib.sha256(master_raw).hexdigest(),
                               "expected_resource": expected, "matches": course_id_verified}
        if not course_id_verified:
            raise ValueError(f"course {args.course_id} expects {expected}, got {resource_name}")
    end_distance = F32(args.end_distance) if args.end_distance is not None else F32(distance)
    if end_distance < distance:
        raise ValueError("--end-distance must be >= Distance")
    distances = [F32(F32(distance) * F32(F32(i) / LANE_FRAME_NUM)) for i in range(1001)]
    if end_distance > distance:
        step = F32(F32(distance) / LANE_FRAME_NUM)
        count = int(math.ceil(F32(end_distance - F32(distance)) / step))
        distances.extend(F32(min(F32(distance + F32(j * step)), end_distance)) for j in range(1, count + 1))
    samples = []
    for i, d in enumerate(distances):
        detail = lane.transform_details(d)
        samples.append({"index": i, "distance_m": d, **detail})
    arc = sum(math.dist(a["position"], b["position"]) for a, b in zip(samples, samples[1:]))
    max_qerr = max(abs(sum(x * x for x in s["rotation_xyzw"]) - 1.0) for s in samples)
    goal_lane = lane if lane.overrun is None else CourseLane(points, rotations, distance, args.course_turn)
    goal_check_pos, goal_check_rot = goal_lane.get_lane_transform(F32(distance + 10))
    expected_goal = [F32(goal_lane.goal_pos[i] + F32(goal_lane.goal_dir[i] * F32(10))) for i in range(3)]
    goal_check = goal_check_pos == expected_goal and goal_check_rot == goal_lane.goal_rot
    continuity = overrun_continuity(lane)
    payload = {
        "schema": "course-lane-anim-722-3",
        "source": {"name": source_name, "sha256": hashlib.sha256(raw).hexdigest(), "client": "JP Android versionCode 722 / 2.34.0", "method_rvas": {"Distance2Time": "0x8e3b004", "GetPosition": "0x8e3ac9c", "GetRotation": "0x8e3ab0c", "CourseLane._InitRotationFix": "0x8cb2e9c", "CourseLane._InitGoal": "0x8cb3060", "CourseLane.GetLaneTransform": "0x8cb3400", "ResourcePath.GetLanePath": "0x8589510", "ResourcePath.GetRoundLanePath": "0x85897f8", "StaticVariableDefine.Race.CourseLane.cctor": "0xa476294"}},
        "track_id": decoded["track_id"], "resource_name": resource_name, "distance_m": distance, "length_field": data.get("length"),
        "resource_semantics": decoded, "course_id": args.course_id,
        "course_id_verified_against_master": course_id_verified, "master_verification": master_verification,
        "course_id_candidates_by_track_distance_only_legacy": args.course_id_candidates,
        "coordinate_system": "Unity raw XYZ positions; rotation_xyzw is in-course CourseLane rotation after the fixed turn correction",
        "course_turn": args.course_turn, "rotation_fix_xyzw": lane.fix,
        "interpolation": {"distance_to_frame": "distance / Distance * 1000 (binary32)", "position": "adjacent XYZ lerp", "raw_rotation": "System.Numerics.Quaternion.Lerp, shortest hemisphere + normalize", "lane_rotation": "raw_rotation * rotation_fix; right=(0,180,0) Euler, left=identity", "overrun": "for distance > Distance: fmodf(distance-Distance, Overrun.Distance), then sample overrun and apply the same rotation fix", "goal_fallback": "goalPos + goalDir * (distance-Distance), goalRot; goalDir=(position(D)-position(D-10))*0.1"},
        "goal": {"position": lane.goal_pos, "direction": lane.goal_dir, "rotation_xyzw": lane.goal_rot},
        "overrun_source": None if overrun_loaded is None else {"name": overrun_loaded[2].get("name") or overrun_loaded[2].get("m_Name"), "sha256": hashlib.sha256(overrun_loaded[0]).hexdigest(), "distance_m": int(overrun_loaded[2]["Distance"])},
        "overrun_continuity": continuity,
        "export_end_distance_m": end_distance,
        "limitations": ["Logical centerline only; no road mesh, width, terrain, fence or materials"] + ([] if overrun_loaded else ["No over-run raw JSON was supplied; over-run curve output is unavailable, while the no-curve goal fallback is implemented"]),
        "samples": samples,
    }
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = resource_name or Path(args.source).stem
    (out / f"{stem}.centerline.json").write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
    (out / f"{stem}.glb").write_bytes(make_glb(samples, stem))
    validation = {
        "source_sha256": payload["source"]["sha256"], "sample_count": len(samples), "distance_m": distance,
        "export_end_distance_m": end_distance, "first_frame": samples[0]["frame"], "last_main_frame": samples[1000]["frame"],
        "integer_position_keys_exact": all(sample(points, rotations, i)[0] == [F32(x) for x in points[i]] for i in range(1001)),
        "polyline_arc_length_m": arc, "arc_minus_Distance_m": arc - distance,
        "max_sample_quaternion_norm_error": max_qerr,
        "max_raw_quaternion_norm_error": max(abs(sum(x * x for x in s["raw_rotation_xyzw"]) - 1.0) for s in samples if s["raw_rotation_xyzw"] is not None),
        "midpoint_position_check": sample(points, rotations, 500.5)[0] == position_lerp(points[500], points[501], 0.5),
        "goal_fallback_check": goal_check,
        "in_course_world_rotation_complete": True, "world_rotation_complete": False,
        "overrun_transform_complete": True, "overrun_curve_source_loaded": overrun_loaded is not None,
        "overrun_continuity": continuity,
        "course_suffix_mapping_complete": True, "course_id_verified_against_master": course_id_verified,
    }
    (out / f"{stem}.validation.json").write_text(json.dumps(validation, indent=2) + "\n")
    print(json.dumps(validation, indent=2))


if __name__ == "__main__":
    main()
