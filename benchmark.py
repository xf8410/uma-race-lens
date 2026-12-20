"""Offline name retrieval: synthetic baseline or a private, manually labelled set."""
import argparse
import hashlib
import json
from pathlib import Path

import PIL
from PIL import Image, ImageFont, features
import names
from lens import load


def font(path, size):
    face = ImageFont.truetype(str(path), size)
    return face, dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                      size=size, layout=int(face.layout_engine))


def private_samples(manifest, repo):
    manifest = manifest.resolve(strict=True)
    if manifest.is_relative_to(repo.resolve()):
        raise ValueError('keep the manifest and crops outside this repository')
    seen = set()
    with manifest.open(encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            if not isinstance(row, dict) or set(row) != {'crop', 'name'}:
                raise ValueError('expected crop and name')
            if not all(isinstance(x, str) and x.strip() for x in row.values()):
                raise ValueError('invalid label')
            path = (manifest.parent / row['crop']).resolve(strict=True)
            if (not path.is_relative_to(manifest.parent) or path.is_relative_to(repo.resolve())
                    or not path.is_file() or path.stat().st_size > 8_000_000):
                raise ValueError('invalid crop')
            with Image.open(path, formats=('PNG', 'JPEG', 'WEBP')) as im:
                if im.width * im.height > 4_000_000 or getattr(im, 'is_animated', False):
                    raise ValueError('expected a small static crop')
                crop = im.convert('L')
            key = crop.size, hashlib.sha256(crop.tobytes()).digest()
            if key in seen:
                raise ValueError('duplicate crop')
            seen.add(key)
            yield row['name'], crop


def score(index, samples):
    counts = dict(total=0, outside_vocabulary=0, blank=0, top1=0, top3=0)
    for expected, crop in samples:
        counts['total'] += 1
        if expected not in index:
            counts['outside_vocabulary'] += 1
            continue
        try:
            guesses = names.rank(index, crop)
        except ValueError as exc:
            if str(exc) != 'blank image':
                raise
            counts['blank'] += 1
            continue
        counts['top1'] += guesses[0] == expected
        counts['top3'] += expected in guesses
    if not counts['total']:
        raise ValueError('empty evaluation')
    return counts


def run(args):
    labels = names.labels(load(args.data))
    template, spec = font(args.font, 30)
    index = names.fit(labels, template)
    result = dict(template=spec, pillow=PIL.__version__, freetype=features.version('freetype2'),
                  vocabulary=len(index), multi_id_names=sum(len(ids) > 1 for ids in labels.values()))
    if args.test_font:
        test, result['test'] = font(args.test_font, 25)
        if spec['sha256'] == result['test']['sha256']:
            raise ValueError('expected two different fonts')
        samples = ((name, names.render(name, test)) for name in index)
        result['mode'] = 'synthetic'
    else:
        samples = private_samples(args.labels, Path(__file__).resolve().parent)
        result['mode'] = 'local_labels'
    result['counts'] = score(index, samples)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--font', type=Path, required=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--test-font', type=Path)
    mode.add_argument('--labels', type=Path)
    args = p.parse_args()
    try:
        print(json.dumps(run(args), indent=2))
    except (ValueError, OSError, Image.DecompressionBombError, RuntimeError):
        p.error('Check snapshots, fonts and local inputs. No results published.')
