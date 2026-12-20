"""Repeatable offline comparison. Only measures parser coverage, not accuracy."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import check
import lens


def evaluate(root):
    data, third = lens.load(root), check.courses(root)
    cid, count = '10602', 9
    issues = check.compare(data, third)['comparison_differences']
    if cid not in third or any(cid in ids for ids in issues.values()) or cid in lens.audit(data)['disputed']:
        raise ValueError('Benchmark course needs review')
    stats = Counter(total=len(data['skills']))
    for sid, skill in data['skills'].items():
        if lens.excluded(skill):
            stats['excluded'] += 1
            continue
        if check.missing(skill):
            stats['empty_condition'] += 1
            continue
        raw = lens.report(data, sid, cid, count)
        def run(style):
            return check.apply_style(raw, data['course_data'][cid], count, style)
        if raw.get('candidate_m') is not None:
            stats['baseline'] += 1
            for style in [None, *check.STYLES]:
                if run(style)['candidate_m'] != raw['candidate_m']:
                    raise ValueError(f'{sid}: baseline changed')
            continue
        unknown = run(None)
        if unknown.get('candidate_m') is not None:
            raise ValueError(f'{sid}: inferred without input')
        if not unknown.get('needs'):
            continue
        required = unknown['required_style']
        matched = run(required)
        if matched.get('timing') == 'no_position_condition':
            stats['style_only'] += 1
        elif matched.get('candidate_m') is not None:
            stats['additional_position_checks'] += 1
            if matched['candidate_m']:
                stats['additional_nonempty'] += 1
            for style in check.STYLES:
                result = run(style)
                if not result['style_match'] and result['candidate_m'] != []:
                    raise ValueError(f'{sid}: mismatch admitted')
    stats['position_checks'] = stats['baseline'] + stats['additional_position_checks']
    return dict(course=cid, runners=count, scenario='matching style per skill', counts=dict(stats))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=Path('local'))
    print(json.dumps(evaluate(parser.parse_args().data), indent=2))
