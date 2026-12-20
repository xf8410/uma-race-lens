"""Race Lens: inspect two pinned community snapshots. No client access."""
import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

PS = 'xf8410/uma-ps/4e02589a7480749a8f0bc911d87e94f736abe5f5'
REF = 'alpha123/uma-skill-tools/8b3f5e27e939e77431679876403d3fb2f0709e2a'
FILES = {
    'courses': (PS, 'bd776ff65e81a615132196aebdb7bced09cf06b25f5c4563eaa3362e5fcd74f2'),
    'skills': (PS, '12e84b5b69621db7702ba117740cd3e478157b237790d3643bd7866cd17bd63c'),
    'course_data': (REF, '90a288bb89beaa7ac26252bfb0fdeb7b8f4add5ee9f686987051ec74c4a85c95'),
    'skill_data': (REF, 'a6ff8655cf64558334a0f1293da4212094f47519cb34dc93fa875d7ffe24b046'),
}


def load(folder, fetch=False):
    data = {}
    for name, (source, expected) in FILES.items():
        path = folder / (name + '.json')
        download = fetch and not path.exists()
        if download:
            url = f'https://raw.githubusercontent.com/{source}/data/{path.name}'
            with urlopen(url, timeout=60) as res:
                raw = res.read(4_000_000)
        else:
            raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f'{name}: 内容与锁定版本不符，请分开核验新版本')
        rows = json.loads(raw)
        if isinstance(rows, list):
            index = {str(r['id']): r for r in rows}
            if len(index) != len(rows):
                raise ValueError(f'{name}: duplicate id')
            rows = index
        data[name] = rows
        if download:
            folder.mkdir(exist_ok=True, parents=True)
            with path.open('xb') as out:
                out.write(raw)
    return data


def conflicts(a, b):
    fields = {
        'distance': (a['distance'], b['distance']),
        'surface': (a['ground'], {1: 'turf', 2: 'dirt'}.get(b['surface'])),
        'corners': (a['corners'], [[v['start'], v['start'] + v['length']] for v in b['corners']]),
        'slopes': ([(v['start'], v['length'], round(v['slope'] * 10000)) for v in a['slopes']],
                   [(v['start'], v['length'], v['slope']) for v in b['slopes']]),
    }
    return [k for k, (x, y) in fields.items() if x != y]


def audit(data):
    c, s, ref, other = (data[key] for key in FILES)
    ids = sorted(c.keys() & ref.keys())
    shared = sorted(s.keys() & other.keys())
    diffs = {i: conflicts(c[i], ref[i]) for i in ids}
    return dict(courses=len(c), reference_courses=len(ref), shared_courses=len(ids),
                field_conflicts=dict(Counter(f for row in diffs.values() for f in row)),
                disputed={k: v for k, v in diffs.items() if v},
                skills=len(s), reference_skills=len(other), shared_skills=len(shared),
                rarity_counts=dict(Counter(row['rarity'] for row in s.values())),
                rarity_conflicts=[i for i in shared if s[i]['rarity'] != other[i]['rarity']])


def expression(group):
    return '&'.join(k + item['sign'] + str(item['value'])
                    for k, items in group.items() for item in items)


def normalize(text):
    terms = [term.strip() for term in text.split('&')]
    if not all(re.fullmatch(r'[a-z_0-9]+(?:==|!=|>=|<=|>|<)-?\d+', term) for term in terms):
        raise ValueError('只支持用 & 连接的整数比较')
    return sorted(terms)


def excluded(skill):
    # Conservative denylist for this snapshot; not every negative effect is purple.
    return (skill['gradeValue'] < 0 or skill['groupRate'] < 0 or
            skill['iconId'] in {10014, 10024, 10034, 10044, 10054, 20014, 20024, 20044, 20064})


def search(data, text):
    terms = normalize(text)
    return [(i, s['skillName'], s['rarity']) for i, s in data['skills'].items()
            if not excluded(s) and any(sorted(expression(g).split('&')) == terms
                   for p in s['effectPatterns'] for g in p['conditions'])]


def window(text, course, runners):
    """Geometric candidates only. Unknown constraints never count as true."""
    if not 1 <= runners <= 18:
        raise ValueError('人数应在 1–18 之间')
    d = course['distance']
    edges = (0, d / 6, 2 * d / 3, 5 * d / 6, d)
    ranges = [(0, d)]
    dynamic, unknown = [], []
    random = False
    for term in normalize(text):
        if m := re.fullmatch(r'distance_type==([1-4])', term):
            if int(m[1]) != course['distanceType']:
                ranges = []
        elif m := re.fullmatch(r'phase(_laterhalf_random|_firsthalf_random|_random)?(==|>=)([0-3])', term):
            kind, op, i = m[1], m[2], int(m[3])
            if kind and op != '==':
                unknown.append(term)
                continue
            random |= bool(kind)
            lo, hi = edges[i], edges[i+1] if op == '==' else d
            if kind == '_laterhalf_random':
                lo = (lo + hi) / 2
            if kind == '_firsthalf_random':
                hi = (lo + hi) / 2
            ranges = [(max(a, lo), min(b, hi)) for a, b in ranges if max(a, lo) < min(b, hi)]
        elif term in ('corner!=0', 'corner==0'):
            spans = ([(v['start'], v['start'] + v['length']) for v in course['corners']]
                     if term == 'corner!=0' else [(v['start'], v['end']) for v in course['straights']])
            if any(not 0 <= a < b <= d for a, b in spans):
                raise ValueError('赛段超出赛道边界')
            ranges = [(max(a, x), min(b, y)) for a, b in ranges for x, y in spans
                      if max(a, x) < min(b, y)]
        elif m := re.fullmatch(r'order_rate<=(\d{1,2}|100)', term):
            dynamic.append('名次≤' + str((runners * int(m[1]) + 50) // 100))
        elif re.fullmatch(r'order(?:==|<=|>=|<|>)\d+', term):
            dynamic.append(term)
        else:
            unknown.append(term)
    return dict(candidate_m=None if unknown else [[round(a, 3), round(b, 3)] for a, b in ranges],
                random_position=random, dynamic=dynamic, unsupported=unknown)


def report(data, sid, cid, runners):
    s = data['skills'][sid]
    if excluded(s):
        return dict(skill=sid, blocked=['purple_or_review'], evidence=[PS])
    c = data['courses'][cid]
    ref = data['course_data'].get(cid)
    issues = conflicts(c, ref) if ref else ['missing_reference']
    out = dict(skill=sid, name=s['skillName'], rarity=s['rarity'], group=s['groupId'],
               members=[(k, v['skillName'], v['rarity']) for k, v in data['skills'].items()
                        if v['groupId'] == s['groupId'] and not excluded(v)], pt=s.get('needSkillPoint'),
               course=cid, distance=c['distance'], conflicts=issues, runners=runners,
               patterns=s['effectPatterns'], evidence=[PS, REF])
    if issues:
        return out
    p = s['effectPatterns']
    if (len(p) != 1 or len(p[0]['conditions']) != 1 or p[0].get('preconditions')
            or s.get('precondition1') or s.get('precondition2')):
        return dict(out, unsupported='多分支或前置条件，暂不推断')
    text = expression(p[0]['conditions'][0])
    alt = data['skill_data'].get(sid, {}).get('alternatives', [])
    if (not text or len(alt) != 1 or alt[0]['precondition'] or
            sorted(text.split('&')) != sorted(alt[0]['condition'].split('&')) or
            s['rarity'] != data['skill_data'][sid]['rarity']):
        return dict(out, unsupported='条件或稀有度未获双表确认')
    return dict(out, condition=text, **window(text, ref, runners))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('local'))
    parser.add_argument('--fetch', action='store_true', help='下载缺少的公开快照并校验')
    parser.add_argument('--skill', help='技能 ID')
    parser.add_argument('--course', default='10602')
    parser.add_argument('--runners', type=int, default=9)
    parser.add_argument('--find', help='查找精确匹配的条件分支，不等价于完整技能')
    args = parser.parse_args()
    try:
        data = load(args.data, args.fetch)
        result = (search(data, args.find) if args.find else
                  report(data, args.skill, args.course, args.runners) if args.skill else audit(data))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
