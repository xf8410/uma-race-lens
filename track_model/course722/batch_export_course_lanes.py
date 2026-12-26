#!/usr/bin/env python3
"""Batch-export every positive-Distance official main lane with its exact over-run.

Outputs logical-centerline GLB and compact validation JSON. Full normalized raw
CourseLaneAnim JSON remains in data/course-official/raw-json/an_pos/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from export_course_lane_anim import (
    CourseLane, F32, LANE_FRAME_NUM, load_source, make_glb,
    overrun_continuity, quaternion_angle_degrees, sample,
)
from resource_path722 import decode_resource_name, get_lane_path


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def turn_name(turn: int) -> str:
    # 722 _InitRotationFix `tst w20,#1`: odd=right, even=identity.
    if turn == 1:
        return 'right'
    if turn == 2:
        return 'left'
    if turn == 4:
        return 'straight'
    raise ValueError(f'unhandled race_course_set.turn={turn}')


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    repo = script_dir.parents[1]
    ap = argparse.ArgumentParser()
    ap.add_argument('--index', type=Path,
                    default=repo / 'track_model/data/course-official/an_pos-index.json')
    ap.add_argument('--raw-dir', type=Path,
                    default=repo / 'track_model/data/course-official/raw-json/an_pos')
    ap.add_argument('--master-db', type=Path, required=True)
    ap.add_argument('--out-dir', type=Path,
                    default=repo / 'track_model/analysis/course722/all-courses')
    ap.add_argument('--summary', type=Path,
                    default=repo / 'track_model/analysis/course722/course-lane-batch-export.json')
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    index_raw = args.index.read_bytes()
    index = json.loads(index_raw)
    master_raw = args.master_db.read_bytes()
    db = sqlite3.connect(f'file:{args.master_db.resolve()}?mode=ro', uri=True)
    rows = db.execute('SELECT id,race_track_id,distance,ground,inout,turn FROM race_course_set').fetchall()
    db.close()
    resource_courses = {}
    track_turns = {}
    for course_id, track, distance, ground, around, turn in rows:
        resource = get_lane_path(track, distance, ground, around)
        resource_courses.setdefault(resource, []).append({'course_id': course_id, 'turn': turn})
        if turn != 4:
            track_turns.setdefault(track, set()).add(turn)

    entries = index['entries']
    overruns = {}
    for entry in entries:
        decoded = decode_resource_name(entry['name'])
        if decoded['kind'] == 'overrun' and entry['Distance'] > 0:
            key = (decoded['track_id'], decoded['ground'], decoded['path_type'])
            if key in overruns:
                raise RuntimeError(f'duplicate over-run key: {key}')
            overruns[key] = entry

    exported = []
    skipped = []
    for entry in entries:
        decoded = decode_resource_name(entry['name'])
        name = entry['name']
        if decoded['kind'] != 'normal':
            continue
        if entry['Distance'] <= 0:
            skipped.append({'name': name, 'reason': 'Distance=0 legacy resource; not exported as a race lane'})
            continue
        courses = resource_courses.get(name, [])
        turns = sorted({c['turn'] for c in courses})
        if turns:
            if len(turns) != 1:
                raise RuntimeError(f'ambiguous turns for {name}: {turns}')
            turn = turns[0]
            turn_evidence = 'race_course_set exact resource mapping'
        else:
            defaults = sorted(track_turns.get(decoded['track_id'], []))
            if len(defaults) != 1:
                raise RuntimeError(f'no unique track turn for {name}: {defaults}')
            turn = defaults[0]
            turn_evidence = 'unique non-straight turn for this track in race_course_set; resource has no course_id row'
        course_turn = turn_name(turn)
        key = (decoded['track_id'], decoded['ground'], decoded['path_type'])
        over_entry = overruns.get(key)
        if over_entry is None:
            raise RuntimeError(f'missing exact over-run for {name}: {key}')
        main_path = args.raw_dir / f'{name}.json'
        over_path = args.raw_dir / f"{over_entry['name']}.json"
        main_raw, main_doc, data, points, rotations = load_source(main_path)
        over_raw, over_doc, over_data, over_points, over_rotations = load_source(over_path)
        distance = int(data['Distance'])
        over_distance = int(over_data['Distance'])
        lane = CourseLane(points, rotations, distance, course_turn,
                          overrun=(over_points, over_rotations, over_distance))
        end_distance = F32(distance + over_distance)
        distances = [F32(F32(distance) * F32(F32(i) / LANE_FRAME_NUM)) for i in range(1001)]
        step = F32(F32(distance) / LANE_FRAME_NUM)
        count = int(math.ceil(F32(end_distance - F32(distance)) / step))
        distances.extend(F32(min(F32(distance + F32(j * step)), end_distance)) for j in range(1, count + 1))
        samples = [{'index': i, 'distance_m': d, **lane.transform_details(d)}
                   for i, d in enumerate(distances)]
        continuity = overrun_continuity(lane)
        if not continuity['overrun_periodic_sample_check']:
            raise RuntimeError(f'periodic check failed: {name}')
        if not continuity['overrun_integer_position_keys_exact']:
            raise RuntimeError(f'over-run integer keys failed: {name}')
        if not all(sample(points, rotations, i)[0] == [F32(x) for x in points[i]] for i in range(1001)):
            raise RuntimeError(f'main integer keys failed: {name}')
        arc = sum(math.dist(a['position'], b['position']) for a, b in zip(samples, samples[1:]))
        max_qerr = max(abs(sum(x * x for x in s['rotation_xyzw']) - 1.0) for s in samples)
        glb = make_glb(samples, name)
        glb_path = args.out_dir / f'{name}.glb'
        glb_path.write_bytes(glb)
        record = {
            'name': name,
            'track_id': decoded['track_id'],
            'ground': decoded['ground'],
            'around': decoded['around'],
            'path_type': decoded['path_type'],
            'encoded_distance_m': decoded['distance'],
            'internal_Distance_m': distance,
            'encoded_distance_matches_internal': decoded['distance'] == distance,
            'course_ids': [c['course_id'] for c in courses],
            'race_course_set_turn_values': turns,
            'course_turn': course_turn,
            'turn_evidence': turn_evidence,
            'main_raw_sha256': sha256_bytes(main_raw),
            'overrun_name': over_entry['name'],
            'overrun_raw_sha256': sha256_bytes(over_raw),
            'overrun_Distance_m': over_distance,
            'export_end_distance_m': end_distance,
            'sample_count': len(samples),
            'main_sample_count': 1001,
            'overrun_sample_count': len(samples) - 1000,
            'polyline_arc_length_m': arc,
            'max_sample_quaternion_norm_error': max_qerr,
            'main_integer_position_keys_exact': True,
            'overrun_integer_position_keys_exact': True,
            'overrun_periodic_sample_check': True,
            'overrun_continuity': continuity,
            'glb': str(glb_path.relative_to(repo)),
            'glb_size': len(glb),
            'glb_sha256': sha256_bytes(glb),
            'limitations': ['Logical centerline only; no road mesh, width, terrain, fence or materials'],
        }
        validation_path = args.out_dir / f'{name}.validation.json'
        validation_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
        record['validation_json'] = str(validation_path.relative_to(repo))
        record['validation_sha256'] = sha256_bytes(validation_path.read_bytes())
        exported.append(record)
        print(f"OK {name} D={distance} OD={over_distance} samples={len(samples)} seam={continuity['main_to_overrun_position_gap_m']:.6f}")

    used_overruns = {r['overrun_name'] for r in exported}
    standalone_overruns = []
    for key, over_entry in sorted(overruns.items()):
        name = over_entry['name']
        if name in used_overruns:
            continue
        decoded = decode_resource_name(name)
        defaults = sorted(track_turns.get(decoded['track_id'], []))
        if len(defaults) != 1:
            raise RuntimeError(f'no unique track turn for standalone over-run {name}: {defaults}')
        turn = defaults[0]
        course_turn = turn_name(turn)
        over_path = args.raw_dir / f'{name}.json'
        over_raw, over_doc, over_data, points, rotations = load_source(over_path)
        distance = int(over_data['Distance'])
        lane = CourseLane(points, rotations, distance, course_turn)
        distances = [F32(F32(distance) * F32(F32(i) / LANE_FRAME_NUM)) for i in range(1001)]
        samples = [{'index': i, 'distance_m': d, **lane.transform_details(d)}
                   for i, d in enumerate(distances)]
        glb = make_glb(samples, name)
        glb_path = args.out_dir / f'{name}.glb'
        glb_path.write_bytes(glb)
        start = lane.get_lane_transform(0)
        end = lane.get_lane_transform(distance)
        record = {
            'name': name,
            'kind': 'standalone_overrun_without_matching_positive_distance_main_resource',
            'track_id': decoded['track_id'],
            'ground': decoded['ground'],
            'path_type': decoded['path_type'],
            'internal_Distance_m': distance,
            'course_turn': course_turn,
            'turn_evidence': 'unique non-straight turn for this track in race_course_set; over-run has no course_id row',
            'raw_sha256': sha256_bytes(over_raw),
            'sample_count': len(samples),
            'integer_position_keys_exact': all(sample(points, rotations, i)[0] == [F32(x) for x in points[i]] for i in range(1001)),
            'endpoint_position_gap_m': math.dist(start[0], end[0]),
            'endpoint_rotation_gap_deg': quaternion_angle_degrees(start[1], end[1]),
            'glb': str(glb_path.relative_to(repo)),
            'glb_size': len(glb),
            'glb_sha256': sha256_bytes(glb),
            'limitations': ['Standalone logical over-run centerline; no positive-Distance main resource has the same track/ground/pathType key'],
        }
        if not record['integer_position_keys_exact']:
            raise RuntimeError(f'standalone integer keys failed: {name}')
        validation_path = args.out_dir / f'{name}.validation.json'
        validation_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n')
        record['validation_json'] = str(validation_path.relative_to(repo))
        record['validation_sha256'] = sha256_bytes(validation_path.read_bytes())
        standalone_overruns.append(record)
        print(f'OK standalone {name} D={distance} samples={len(samples)}')

    summary = {
        'schema': 'course-lane-batch-export-1',
        'evidence': {
            'client': 'JP Android versionCode 722 / 2.34.0',
            'so_sha256': 'beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271',
            'index_sha256': sha256_bytes(index_raw),
            'master_sha256': sha256_bytes(master_raw),
            'master_version_note': 'Master exact client version is unknown; it supplies course_id and turn mapping only, not a claim of 722 identity.',
            'rotation_fix': '_InitRotationFix RVA 0x8cb2e9c: tst turn,#1; odd=180-degree Y, even=identity (left=2, straight=4)',
        },
        'summary': {
            'index_entries': len(entries),
            'positive_distance_main_lanes': len(exported),
            'positive_distance_overrun_lanes': len(overruns),
            'combined_glb_count': len(exported),
            'standalone_overrun_glb_count': len(standalone_overruns),
            'total_glb_count': len(exported) + len(standalone_overruns),
            'exact_overrun_pair_count': len(exported),
            'overrun_used_by_main_count': len(used_overruns),
            'standalone_overrun_count': len(standalone_overruns),
            'positive_distance_resources_covered': len(exported) + len(overruns),
            'zero_distance_skipped_count': len(skipped),
            'main_to_overrun_position_exact_count': sum(r['overrun_continuity']['main_to_overrun_position_exact'] for r in exported),
            'main_to_overrun_position_nonzero_count': sum(not r['overrun_continuity']['main_to_overrun_position_exact'] for r in exported),
            'max_main_to_overrun_position_gap_m': max(r['overrun_continuity']['main_to_overrun_position_gap_m'] for r in exported),
            'max_overrun_endpoint_position_gap_m': max(r['overrun_continuity']['overrun_endpoint_position_gap_m'] for r in exported),
            'total_glb_bytes': sum(r['glb_size'] for r in exported + standalone_overruns),
            'internal_distance_differs_from_filename': [r['name'] for r in exported if not r['encoded_distance_matches_internal']],
        },
        'skipped': skipped,
        'entries': exported,
        'standalone_overruns': standalone_overruns,
    }
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(summary['summary'], ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
