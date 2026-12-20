"""Conservative entry point: filter empty comparisons and third-source disagreements."""
import argparse
import json
from pathlib import Path
import lens
from crosscheck import compare, courses


def missing(skill):
    return any(not values for p in skill['effectPatterns'] for g in p['conditions'] for values in g.values())


def inspect(data, third, sid, cid, runners=9):
    issues = compare(data, third)['comparison_differences']
    blocked = [k for k, ids in issues.items() if cid in ids]
    if cid not in third:
        blocked.append('missing_third')
    if missing(data['skills'][sid]):
        blocked.append('incomplete_condition')
    if blocked:
        return dict(skill=sid, course=cid, blocked=blocked)
    return lens.report(data, sid, cid, runners)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--runners', type=int, default=9)
    p.add_argument('--course', default='10602')
    p.add_argument('--skill', default='200681')
    p.add_argument('--find')
    a = p.parse_args()
    try:
        d = lens.load(a.data)
        if a.find:
            result = [r for r in lens.search(d, a.find) if not missing(d['skills'][r[0]])]
        else:
            result = inspect(d, courses(a.data), a.skill, a.course, a.runners)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        p.error(str(exc))
