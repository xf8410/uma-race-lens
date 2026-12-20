"""Experimental CPU retrieval for tightly cropped, dark-on-light Japanese skill names."""
import argparse
import json
import unicodedata
from collections import defaultdict
from pathlib import Path
from PIL import Image, ImageFont, ImageDraw, ImageOps
from lens import load, report


def labels(data):
    names = defaultdict(list)
    for sid, skill in data['skills'].items():
        ref = data['skill_data'].get(sid)
        if ref and ref['rarity'] == skill['rarity']:
            names[skill['skillName']].append(sid)
    return names


def render(text, font):
    x, y, w, h = font.getbbox(text)
    im = Image.new('L', (w-x+6, h-y+6), 255)
    ImageDraw.Draw(im).text((3-x, 3-y), text, font=font, fill=0)
    return im


def features(crop):
    im = ImageOps.invert(crop.convert('L'))
    box = im.point(lambda x: 255 if x > 96 else 0).getbbox()
    if not box:
        raise ValueError('blank image')
    im = im.crop(box)
    bits = 0
    for value in im.resize((112, 16), Image.Resampling.BOX).tobytes():
        bits = (bits << 1) | int(value >= 84)
    return bits, im.width / im.height


def fit(names, font):
    return {name: features(render(name, font)) for name in names}


def rank(index, image, text=''):
    bits, ratio = features(image)
    def grams(s):
        return set(unicodedata.normalize('NFKC', s).casefold().replace(' ', ''))
    query = grams(text)
    def cost(name):
        ref, aspect = index[name]
        pixels = (bits ^ ref).bit_count() / max(1, (bits | ref).bit_count())
        shape = abs(aspect-ratio) / max(aspect, ratio)
        penalty = len(query - grams(name)) / max(1, len(query))
        return pixels + 0.45 * shape + 0.5 * penalty
    return sorted(index, key=cost)[:3]


def evaluate(index, font):
    hits = [0, 0]
    for name in index:
        guesses = rank(index, render(name, font))
        hits[0] += guesses[0] == name
        hits[1] += name in guesses
    return dict(unique_names=len(index), top1=hits[0], top3=hits[1], synthetic_only=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--font', required=True, help='Japanese reference font')
    p.add_argument('--hint', default='', help='optional partial Japanese name')
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--test-font', help='different Japanese font for a synthetic test')
    mode.add_argument('--crop', type=Path, help='one cropped name; no icons')
    a = p.parse_args()
    names = labels(load(a.data))
    index = fit(names, ImageFont.truetype(a.font, 30))
    if a.test_font:
        result = evaluate(index, ImageFont.truetype(a.test_font, 25))
    else:
        with Image.open(a.crop) as image:
            if image.width * image.height > 4000000:
                raise ValueError('crop too large')
            result = [{'candidate': n, 'confirm_id': names[n]} for n in rank(index, image, a.hint)]
    print(json.dumps(result, ensure_ascii=False))
