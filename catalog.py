"""Offline skill profiles. Keep source-specific branches separate from race eligibility."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen
import lens

LAB = 'uma-shiyanshi/uma-data/dc41a5bf1f0c50fa2652c2f58c5721fb2182b12b'
SIM = 'mee1080/umasim/38c8759a5d4a24f9485d6c36d15eb5edbf7b66bc'
FILES = {
    'umasim': (SIM + '/data/skill_data.txt', '1a34554cb4af1a05d5528559d49bd00361a144249763b962068cb2db30017f06'),
    'lab-skill-data': (LAB + '/skill_data.json', '1db3c0c55de238d38f397ea85caaceceeea9d29b90323cfa4ed3fe8fa8348e63'),
    'lab-names': (LAB + '/uma_skills.json', 'eadfb647b1d7d98f680f12cdd49a3b5188081e5ba1fa489008ad83437da183cb'),
}
KINDS = dict(unique='固有', inherit='继承固有', normal='普通', rare='金', evo='进化',
             scenario='剧本', special='特殊', minus='负面')
AXES = dict(ground_type=['草地', '泥地'], distance_type=['短距离', '英里', '中距离', '长距离'],
            running_style=['逃', '先行', '差', '追', '大逃'], ground_condition=['良', '稍重', '重', '不良'],
            rotation=['右回', '左回'], track_id=[], course_distance=[])
UNITS = dict(targetSpeed='m/s', currentSpeed='m/s', speedWithDecel='m/s', acceleration='m/s²',
             fullSpurtAcceleration='m/s²', heal='%', startMultiply='倍', startAdd='s')
TYPES = {1: 'passiveSpeed', 2: 'passiveStamina', 3: 'passivePower', 4: 'passiveGuts',
         5: 'passiveWisdom', 6: 'oonige', 8: 'vision', 9: 'heal', 10: 'startMultiply',
         13: 'temptation', 14: 'startAdd', 21: 'currentSpeed', 22: 'speedWithDecel',
         27: 'targetSpeed', 28: 'laneChangeSpeed', 29: 'temptationRate', 31: 'acceleration',
         32: 'passiveAll', 35: 'fixLane', 37: 'invokeRare', 42: 'evoDurationUp', 48: 'fullSpurtAcceleration'}


def table(root, key, fetch):
    source, digest = FILES[key]
    path = root / (key + '.json')
    download = fetch and not path.exists()
    if download:
        with urlopen('https://raw.githubusercontent.com/' + source, timeout=60) as res:
            raw = res.read(5_000_000)
    else:
        raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('catalog snapshot mismatch: ' + key)
    obj = json.loads(raw)
    rows = obj if isinstance(obj, list) else obj['rows']
    index = {str(x['id']): x for x in rows}
    if len(index) != len(rows) or isinstance(obj, dict) and obj['row_count'] != len(rows):
        raise ValueError('catalog row count mismatch')
    if download:
        root.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(raw)
    return index


def load(root, data, fetch=False):
    sim, lab, names = (table(root, key, fetch) for key in FILES)
    ps = data['skills']
    if not names.keys() <= lab.keys():
        raise ValueError('orphaned name')
    items = {}
    for sid in sorted(sim.keys() | ps.keys() | lab.keys()):
        row, old = sim.get(sid, {}), ps.get(sid, {})
        titles = {row.get('name'), old.get('skillName'), names.get(sid, {}).get('name')} - {None}
        if len(titles) > 1:
            raise ValueError('name conflict: ' + sid)
        name = next(iter(titles), '')
        excluded = row.get('rarity') == 'minus' or bool(old and lens.excluded(old))
        kind = row.get('rarity') or {1: 'normal', 2: 'rare'}.get(old.get('rarity'))
        items[sid] = dict(id=sid, name=name, kind=KINDS.get(kind, '待核'),
                          circle={'○': '单圈', '◎': '双圈'}.get(name[-1:]), excluded=excluded,
                          source=row, lab=lab.get(sid), primary=old, ref=data['skill_data'].get(sid))
    return items


def effect(e):
    key = e['type']
    unit = '点' if key.startswith('passive') else UNITS.get(key)
    out = dict(e)
    if unit and not (e.get('special') or e.get('additional')):
        out.update(base=e['value'] / (100 if key == 'heal' else 10000), unit=unit)
    return out


def groups(branches):
    result = []
    for group in branches:
        terms = []
        for term in group:
            values = AXES.get(term['type'], [])
            v = term['value']
            if 1 <= v <= len(values):
                term = dict(term, label=values[v-1])
            terms.append(term)
        result.append(terms)
    return result


def compare(item, branches):
    old, ref = item['primary'], item['ref']
    if not old:
        return {'status': 'no_primary'}
    fields = []
    patterns = old['effectPatterns']
    for p in patterns:
        effects = [effect(dict(e, type=TYPES.get(e['target'], 'raw'))) for e in p['effects']]
        fields.append(dict(duration_raw=p['baseTime'], effects=effects))
    result = dict(source=lens.PS, branches=fields, differences=[])
    def signature(effects):
        return [(e['type'], e['value']) for e in effects]
    if len(patterns) != len(branches) or any(
            signature(a['effects']) != signature(b['effects']) or
            max(a['duration_raw'], 0) != round((b.get('duration') or 0) * 10000)
            for a, b in zip(fields, branches)):
        result['differences'].append('catalog_effect_or_time')
    if ref:
        alt = ref['alternatives']
        if len(alt) != len(patterns) or any(
                a['baseDuration'] != p['baseTime'] or
                [(e['type'], e['modifier'], e['target']) for e in a['effects']] !=
                [(e['target'], e['value'], e['rangeType']) for e in p['effects']]
                for a, p in zip(alt, patterns)):
            result['differences'].append('reference_effect_or_time')
            result.update(reference=lens.REF, alternatives=alt)
    return result


def profile(item):
    row, lab, old = item['source'], item['lab'], item['primary']
    out = {k: item[k] for k in ('id', 'name', 'kind', 'circle', 'excluded')}
    if item['excluded'] or not item['name']:
        return dict(out, blocked='purple_or_review' if item['excluded'] else 'unnamed')
    if row:
        out.update(source=SIM, branches=[dict(i, conditions=groups(i['conditions']),
                   preConditions=groups(i.get('preConditions', [])), effects=list(map(effect, i['effects'])))
                   for i in row['invokes']])
    else:
        out.update(source=lens.PS, branches=[dict(p, effects=[effect(dict(e, type=TYPES[e['target']]))
                   for e in p['effects']], duration=p['baseTime']/10000 if p['baseTime'] > 0 else None)
                   for p in old['effectPatterns']])
    out['effect_check'] = compare(item, out['branches'])
    if lab:
        out['comparison_source'] = LAB
        out['comparison'] = [dict(condition=lab[f'condition_{i}'], precondition=lab[f'precondition_{i}'],
                                  duration_raw=lab[f'float_ability_time_{i}']) for i in (1, 2)
                             if lab[f'condition_{i}']]
    return out


def summary(items):
    active = [x for x in items.values() if x['name'] and not x['excluded']]
    return dict(snapshot_union=len(items), named=sum(bool(x['name']) for x in items.values()),
                excluded=sum(x['excluded'] for x in items.values()), classified=len(active),
                categories=Counter(x['kind'] for x in active),
                circles=Counter(x['circle'] for x in active if x['circle']),
                effects=Counter(t for x in active for t in {e['type'] for i in profile(x)['branches']
                                                           for e in i['effects']}))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data', type=Path, default=Path('local'))
    p.add_argument('--fetch', action='store_true')
    p.add_argument('--skill')
    a = p.parse_args()
    items = load(a.data, lens.load(a.data, a.fetch), a.fetch)
    if a.skill and a.skill not in items:
        p.error('ID not in these snapshots')
    print(json.dumps(profile(items[a.skill]) if a.skill else summary(items), ensure_ascii=False, indent=2))
