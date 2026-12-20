"""Local text or image query. Retrieval alone never chooses a skill ID."""
import argparse
import json
from pathlib import Path
from unicodedata import normalize

import check
import catalog
import lens


def from_crop(data, path, font, hint):
    import names
    from PIL import Image, ImageFont
    path = path.resolve(strict=True)
    if path.is_relative_to(Path(__file__).resolve().parent) or not path.is_file() or path.stat().st_size > 8_000_000:
        raise ValueError('crop must be small and outside the repository')
    try:
        with Image.open(path, formats=('JPEG', 'PNG', 'WEBP')) as im:
            if im.width * im.height > 4_000_000 or getattr(im, 'is_animated', False):
                raise ValueError('invalid crop')
            crop = im.convert('L')
    except Image.DecompressionBombError:
        raise ValueError('oversized crop') from None
    low, high = crop.getextrema()
    if low == high:
        raise ValueError('flat crop')
    index = names.fit(sorted(data), ImageFont.truetype(str(font), 30))
    return names.rank(index, crop, hint)


def query(data, third, course, runners, *, text=None, crop=None, font=None, hint='', confirm=None,
          style=None, items=None):
    if (text is None) == (crop is None) or not 1 <= runners <= 18:
        raise ValueError('invalid query')
    if not any(course in table for table in (data['courses'], data['course_data'], third)):
        raise ValueError('unknown course')
    if style is not None and style not in check.STYLES:
        raise ValueError('invalid course or style')
    if items is None:
        items = {k: dict(name=s['skillName'], excluded=lens.excluded(s), primary=s)
                 for k, s in data['skills'].items()}
    titles = {}
    for sid, item in items.items():
        if item['name'] and not item['excluded']:
            titles.setdefault(item['name'], []).append(sid)
    if crop is not None:
        if not font:
            raise ValueError('missing font')
        ranked = from_crop(titles, crop, font, hint)
        ids = [sid for name in ranked for sid in titles[name]]
    else:
        if font or hint:
            raise ValueError('font and hint require an image')
        key = normalize('NFKC', text.strip())
        ids = [key] if key in items else [sid for sid, x in items.items()
                                          if key and normalize('NFKC', x['name']) == key]
        if ids and all(items[i]['excluded'] for i in ids):
            return dict(status='excluded', reason='purple_or_review', options=[])
        ids = [i for i in ids if not items[i]['excluded']]
    if confirm is not None and confirm not in ids:
        raise ValueError('confirmation must be one of the returned IDs')
    options = [dict(id=i, name=items[i]['name'], kind=items[i].get('kind'),
                    rarity=items[i]['primary'].get('rarity'), group=items[i]['primary'].get('groupId'))
               for i in ids]
    if not ids:
        return dict(status='not_found', options=[])
    if confirm is None and (crop is not None or len(ids) != 1):
        return dict(status='confirm_id', options=options)
    sid = confirm or ids[0]
    info = catalog.profile(items[sid]) if 'source' in items[sid] else None
    if sid not in data['skills']:
        return dict(status='catalog_only', options=options, profile=info, activation_observed=None)
    result = check.inspect(data, third, sid, course, runners, style)
    if result.get('candidate_m') is None:
        status = 'undetermined'
    else:
        status = 'candidate' if result['candidate_m'] else 'not_applicable'
    return dict(status=status, options=options, profile=info, analysis=result, activation_observed=None)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--catalog', action='store_true', help='include verified catalog snapshots')
    p.add_argument('--course', required=True)
    p.add_argument('--runners', type=int, required=True, choices=range(1, 19))
    p.add_argument('--style', type=int, choices=check.STYLES)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument('--text', help='exact Japanese name or skill ID')
    source.add_argument('--crop', type=Path)
    p.add_argument('--font', type=Path)
    p.add_argument('--hint', default='')
    p.add_argument('--confirm', help='human-confirmed candidate ID')
    args = vars(p.parse_args())
    root = args.pop('data')
    try:
        data = lens.load(root)
        items = catalog.load(root, data) if args.pop('catalog') else None
        result = query(data, check.courses(root), items=items, **args)
    except ImportError:
        p.error('Image queries require Pillow.')
    except (ValueError, KeyError, OSError, RuntimeError, SyntaxError, EOFError, OverflowError):
        p.error('Check snapshots, course, crop outside the repository, font and confirmation ID.')
    print(json.dumps(result, ensure_ascii=False, indent=2))
