"""Offline three-source skill check. Keep dynamic conditions separate from geometry."""
import argparse
import json
from pathlib import Path
import re
import lens
from crosscheck import SNAP, compare, courses

STYLES = {1: '逃', 2: '先行', 3: '差', 4: '追', 5: '大逃'}


def missing(skill):
    return any(not values for p in skill['effectPatterns'] for g in p['conditions'] for values in g.values())


def apply_style(row, course, runners, style):
    if style is not None and style not in STYLES:
        raise ValueError('跑法必须为 1–5')
    if not row.get('condition'):
        return row
    terms = lens.normalize(row['condition'])
    styles = [t for t in terms if re.fullmatch(r'running_style==[1-5]', t)]
    if styles:
        if len(styles) != 1:
            return dict(row, candidate_m=None, blocked=['multiple_styles'])
        required = int(styles[0][-1])
        row = dict(row, required_style=required, style=style)
        if style is None:
            return dict(row, needs=['running_style'])
        # Same family in the pinned alpha123 reference, not a claim about all game versions.
        row['style_match'] = style == required or {style, required} == {1, 5}
        terms.remove(styles[0])
        if not terms:
            return dict(row, unsupported=[], candidate_m=None, timing='no_position_condition')
        row.update(lens.window('&'.join(terms), course, runners))
        if not row['style_match'] and not row['unsupported']:
            row['candidate_m'] = []
    if row.get('candidate_m') is not None:
        row = dict(row, candidate_interval='[start,end)')
        if row['random_position']:
            row['sample_policy'] = 'reference: 10 m random window; not sampled here'
    return row


def inspect(data, third, sid, cid, runners=9, style=None):
    if not 1 <= runners <= 18:
        raise ValueError('人数应在 1–18 之间')
    if lens.excluded(data['skills'][sid]):
        return dict(skill=sid, blocked=['purple_or_review'], evidence=[lens.PS])
    evidence = [lens.PS, lens.REF, SNAP]
    issues = compare(data, third)['comparison_differences']
    blocked = [k for k, ids in issues.items() if cid in ids]
    if cid not in data['courses']:
        blocked.append('missing_primary')
    if cid not in third:
        blocked.append('missing_third')
    if missing(data['skills'][sid]):
        blocked.append('incomplete_condition')
    if blocked:
        return dict(skill=sid, course=cid, blocked=blocked, evidence=evidence)
    row = lens.report(data, sid, cid, runners)
    row['evidence'] = evidence
    return apply_style(row, data['course_data'].get(cid), runners, style)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--runners', type=int, default=9)
    p.add_argument('--course', default='10602')
    p.add_argument('--skill', default='200681')
    p.add_argument('--style', type=int, choices=STYLES, help=str(STYLES))
    p.add_argument('--find')
    a = p.parse_args()
    try:
        d = lens.load(a.data)
        if a.find:
            result = [r for r in lens.search(d, a.find) if not missing(d['skills'][r[0]])]
        else:
            result = inspect(d, courses(a.data), a.skill, a.course, a.runners, a.style)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        p.error(str(exc))
