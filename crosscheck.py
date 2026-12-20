"""Compare a U-tools snapshot with two existing exports by course ID."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from lens import audit, load

SNAP = 'uma-shiyanshi/uma-saidao-shuju/e3f172b6b34057ddc6d1c926ab02d495d1310cae'
SHA = 'c94977b131f194c0391a3f5ae31aced53b709689cb507f9fd826dad4d5da22be'


def courses(folder, fetch=False):
    path = folder / 'utools_courses_20260911.json'
    download = fetch and not path.exists()
    if download:
        with urlopen(f'https://raw.githubusercontent.com/{SNAP}/raw/{path.name}', timeout=60) as r:
            raw = r.read(2_000_000)
    else:
        raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError('U-tools snapshot mismatch')
    rows = json.loads(raw)['courses']
    result = {str(c['course_id']): c for c in rows}
    if len(result) != len(rows):
        raise ValueError('Duplicate course ID')
    if download:
        folder.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as out:
            out.write(raw)
    return result


def compare(data, third):
    ref = data['course_data']
    shared = sorted(ref.keys() & third.keys())
    by_field = {k: [] for k in ('distance', 'surface', 'class', 'corners', 'slopes', 'phase')}
    for k in shared:
        a, b = ref[k], third[k]
        d = a['distance']
        segments = b['segments']
        ends = {p['name']: p['to_m'] for p in b['phases']}
        # U-tools displays whole metres. Compare only slope boundaries and sign, not grade.
        matches = {
            'distance': d == b['distance_m'],
            'surface': {1: '芝', 2: 'ダート'}[a['surface']] == b['surface'],
            'class': {1: '短距離', 2: 'マイル', 3: '中距離', 4: '長距離'}[a['distanceType']] == b['distance_class'],
            'corners': [(v['start'], v['start'] + v['length']) for v in a['corners']] ==
                       [(v['from_m'], v['to_m']) for v in segments if v['name'].startswith('コーナー')],
            'slopes': [(v['start'], v['start'] + v['length'], v['slope'] > 0) for v in a['slopes']] ==
                      [(v['from_m'], v['to_m'], v['name'] == '上り坂') for v in segments if v['name'] in ('上り坂', '下り坂')],
            'phase': all(name in ends and abs(ends[name] - end) <= 0.51 for name, end in
                         [('序盤', d/6), ('中盤', 2*d/3), ('終盤', 5*d/6), ('ラストスパート', d)]),
        }
        for field, ok in matches.items():
            if not ok:
                by_field[field].append(k)
    disputed = audit(data)['disputed']
    return dict(source=SNAP, courses=len(third), races=len({r['race_id'] for c in third.values() for r in c['races']}),
                shared=len(shared), comparison_differences=by_field,
                surfaces_for_ps_disputes=dict(Counter(third[k]['surface'] if k in third else 'missing'
                                                     for k, v in disputed.items() if 'surface' in v)))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--fetch', action='store_true')
    args = p.parse_args()
    print(json.dumps(compare(load(args.data, args.fetch), courses(args.data, args.fetch)), ensure_ascii=False, indent=2))
