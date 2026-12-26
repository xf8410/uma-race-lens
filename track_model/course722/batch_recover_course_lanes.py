#!/usr/bin/env python3
"""Recover every indexed CourseLaneAnim from an official race archive volume.

The input archive and manifest keys stay local. Committed output is normalized
CourseLaneAnim JSON plus a summary containing archive paths and SHA-256 values.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def run(command: list[str]) -> str:
    proc = subprocess.run(command, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=120)
    if proc.returncode:
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(command)}\n{proc.stdout}")
    return proc.stdout


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    repo = script_dir.parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument('--index', type=Path,
                        default=repo / 'track_model/data/course-official/an_pos-index.json')
    parser.add_argument('--volume-json', type=Path, required=True)
    parser.add_argument('--hash-key-map', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--abdecrypt', type=Path, required=True)
    parser.add_argument('--a2u-parse', type=Path, required=True)
    parser.add_argument('--common-strings', type=Path, required=True)
    parser.add_argument('--bundle-verify', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--release', default='assets-v1')
    parser.add_argument('--output', type=Path,
                        default=repo / 'track_model/data/course-official/raw-json/an_pos')
    parser.add_argument('--summary', type=Path,
                        default=repo / 'track_model/analysis/course722/course-lane-batch-recovery.json')
    args = parser.parse_args()

    index = json.loads(args.index.read_text())
    volume = json.loads(args.volume_json.read_text())
    hash_keys = json.loads(args.hash_key_map.read_text())
    volume_by_name = {e['name'].rsplit('/', 1)[-1]: e for e in volume['entries']}
    selected = index['entries']
    work = args.work.resolve()
    encrypted_dir = work / 'encrypted'
    decrypted_dir = work / 'decrypted'
    parsed_dir = work / 'a2u'
    for directory in (work, encrypted_dir, decrypted_dir, parsed_dir, args.output):
        directory.mkdir(parents=True, exist_ok=True)

    tasks = []
    with tarfile.open(args.archive, 'r:') as archive:
        members = {m.name: m for m in archive.getmembers() if m.isfile()}
        for entry in selected:
            name = entry['name']
            ve = volume_by_name.get(name)
            if ve is None:
                raise RuntimeError(f'missing from volume: {name}')
            key_record = hash_keys.get(ve['hash'])
            if key_record is None:
                raise RuntimeError(f'missing manifest key: {name}')
            archive_path = f"bundles/{ve['hash'][:2]}/{ve['hash']}"
            member = members.get(archive_path)
            if member is None:
                raise RuntimeError(f'missing tar member: {archive_path}')
            data = archive.extractfile(member).read()
            if len(data) != ve['size'] or sha256_bytes(data) != ve['sha256']:
                raise RuntimeError(f'encrypted archive mismatch: {name}')
            encrypted_path = encrypted_dir / f'{name}.bundle'
            encrypted_path.write_bytes(data)
            tasks.append({
                'name': name,
                'archive_path': archive_path,
                'encrypted_path': str(encrypted_path),
                'encrypted_size': len(data),
                'encrypted_sha256': ve['sha256'],
                'manifest_key': str(key_record['key']),
                'index_distance': entry['Distance'],
                'index_points': entry['points'],
            })

    # Keys are needed only by the local decryption helper and are never committed.
    tasks_path = work / 'decrypt-tasks.local.json'
    results_path = work / 'decrypt-results.json'
    tasks_path.write_text(json.dumps(tasks, indent=1) + '\n')
    run(['node', str(script_dir / 'batch_decrypt_course_lanes.js'),
         str(args.abdecrypt.resolve()), str(tasks_path), str(decrypted_dir), str(results_path)])
    decrypted_results = {r['name']: r for r in json.loads(results_path.read_text())}

    # a2u_parse.js predates configurable common-string paths. Make a local,
    # byte-for-byte copy except for its fallback table location; do not alter
    # the upstream tool itself.
    a2u_source = args.a2u_parse.read_text()
    marker = '  return {};\n'
    if a2u_source.count(marker) != 1:
        raise RuntimeError('a2u common-string fallback marker changed')
    common_expr = json.dumps(str(args.common_strings.resolve()))
    a2u_source = a2u_source.replace(
        marker, f'  return JSON.parse(fs.readFileSync({common_expr}, "utf8"));\n')
    local_a2u = work / 'a2u_parse.with-common.js'
    local_a2u.write_text(a2u_source)

    recovered = []
    for task in tasks:
        name = task['name']
        result = decrypted_results[name]
        decrypted_path = Path(result['decrypted_path'])
        run(['node', str(args.bundle_verify.resolve()), '--one', str(decrypted_path)])
        parsed_path = parsed_dir / f'{name}.json'
        run(['node', str(local_a2u), str(decrypted_path), '--json', str(parsed_path)])
        parsed = json.loads(parsed_path.read_text())
        matches = []
        for obj in parsed['objects']:
            value = obj.get('value')
            if (obj.get('classID') == 114 and isinstance(value, dict)
                    and value.get('m_Name') == name and 'Distance' in value
                    and isinstance(value.get('key'), dict)):
                matches.append(obj)
        if len(matches) != 1:
            raise RuntimeError(f'expected one CourseLaneAnim for {name}, got {len(matches)}')
        obj = matches[0]
        data = obj['value']
        xyz = data['key'].get('valueX', [])
        rotation = data['key'].get('rotation', [])
        if data['Distance'] != task['index_distance']:
            raise RuntimeError(f"Distance mismatch: {name}: {data['Distance']} != {task['index_distance']}")
        if len(xyz) != task['index_points'] or len(rotation) != task['index_points']:
            raise RuntimeError(f'point count mismatch: {name}')
        normalized = {
            'schema': 'uma-course-lane-anim-raw-1',
            'source': {
                'name': name,
                'official_archive_repo': volume['repo'],
                'release': args.release,
                'volume': f"android-{int(volume['volume']):03d}-{volume['category']}.tar",
                'archive_path': task['archive_path'],
                'encrypted_size': task['encrypted_size'],
                'encrypted_sha256': task['encrypted_sha256'],
                'decrypted_size': result['decrypted_size'],
                'decrypted_sha256': result['decrypted_sha256'],
                'unity_version': parsed['sf']['unityVersion'],
                'serialized_file_version': parsed['sf']['version'],
                'type_tree': 'present; decoded with a2u_parse.js and official common strings',
            },
            'objects': [{'classId': obj['classID'], 'pathID': obj['pathID'], 'data': data}],
        }
        output_path = args.output / f'{name}.json'
        output_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=1) + '\n')
        recovered.append({
            'name': name,
            'Distance': data['Distance'],
            'points': len(xyz),
            'rotation_points': len(rotation),
            'raw_json': str(output_path.relative_to(repo)),
            'raw_size': output_path.stat().st_size,
            'raw_sha256': sha256_file(output_path),
            **normalized['source'],
        })
        print(f"OK {name} Distance={data['Distance']} points={len(xyz)}")

    summary = {
        'schema': 'course-lane-batch-recovery-1',
        'source': {
            'client_geometry_index': 'legacy official-resource snapshot; runtime mapping verified separately on JP Android 722 / 2.34.0',
            'index': str(args.index.relative_to(repo)),
            'index_sha256': sha256_file(args.index),
            'archive_repo': volume['repo'],
            'release': args.release,
            'volume': f"android-{int(volume['volume']):03d}-{volume['category']}.tar",
            'volume_json_sha256': sha256_file(args.volume_json),
        },
        'summary': {
            'requested': len(selected),
            'recovered': len(recovered),
            'encrypted_sha256_verified': len(recovered),
            'unityfs_strict_verified': len(recovered),
            'type_tree_verified': len(recovered),
            'distance_and_points_verified': len(recovered),
            'total_raw_bytes': sum(r['raw_size'] for r in recovered),
        },
        'entries': recovered,
    }
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    # Do not leave the local key-bearing task file after successful recovery.
    tasks_path.unlink()
    print(json.dumps(summary['summary'], ensure_ascii=False))


if __name__ == '__main__':
    main()
