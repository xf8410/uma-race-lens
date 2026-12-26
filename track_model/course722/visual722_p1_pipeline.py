#!/usr/bin/env python3
"""P1: vol cache + dependency closure extraction for visual course export.

Reads vol-*.json indexes (downloaded from xf8410/uma-android-assets-* releases),
the _3d_cutt manifest (local only, contains keys - never pushed), extracts the
closure bundles from cached volume tars by exact tar path, verifies encrypted
SHA-256 against the vol index, decrypts (XOR keystream, algorithm from
uma-cdn-decrypt tools), and writes sources-<track>.json without keys.
"""
import hashlib, json, tarfile
from pathlib import Path

BASE = Path(__file__).parent
XBASE = [0x53,0xfb,0x83,0xee,0x99,0x4c,0x0f,0x11,0xef,0x96,0xd4]

def decrypt(data: bytes, key: int) -> bytes:
    kb = bytes(((key >> (8*i)) & 0xff) ^ 0xa8 for i in range(8))
    ks = bytes(XBASE[i] ^ kb[j] for i in range(11) for j in range(8))
    out = bytearray(data)
    for i in range(256, len(out)):
        out[i] ^= ks[(i-256) % 88]
    return bytes(out)

def load_indexes():
    vol = {}
    for f in sorted((BASE/'vol-index').glob('vol-*.json')):
        d = json.loads(f.read_text())
        for e in d['entries']:
            vol[e['name']] = dict(volume=d['volume'], repo=d['repo'],
                                  category=d['category'], **e)
    return vol

def closure(man, root, skip=('shader','sourceresources/3d/_setting/gallopdefault')):
    seen, stack = set(), [root]
    while stack:
        n = stack.pop()
        if n in seen or n in skip: continue
        seen.add(n)
        r = man.get(n)
        if r:
            stack += [d for d in r['deps'].split(';') if d]
    return seen

def main(track='10203'):
    vol = load_indexes()
    man = {r['name']: r for r in json.loads((BASE/'manifest-3d_cutt.local.json').read_text())}
    root = f'3d/env/race/race{track}/race{track}_0000/pfb_env_race{track}_0000_002'
    names = sorted(closure(man, root))
    outdir = BASE/f'bundles-{track}'; outdir.mkdir(exist_ok=True)
    entries, volumes = [], {}
    tars = {}
    for name in names:
        e = vol[name]; v = e['volume']
        tar_name = f"android-{v:03d}-{e['category']}.tar"
        volumes[v] = dict(volume=v, repo=e['repo'], index_asset=f'vol-{v:03d}.json',
                          tar_asset=tar_name)
        if v not in tars:
            tars[v] = tarfile.open(BASE/'cache'/tar_name)
        tar_path = f"bundles/{e['hash'][:2]}/{e['hash']}"
        member = tars[v].extractfile(tar_path)
        if member is None: raise SystemExit(f'missing in tar: {tar_path}')
        enc = member.read()
        sha = hashlib.sha256(enc).hexdigest()
        assert len(enc) == e['size'] and sha == e['sha256'], (name, len(enc), sha)
        key = int(man[name]['key'])
        dec = decrypt(enc, key) if key else enc
        assert dec[:7] == b'UnityFS', name
        out = outdir/(Path(name).name + '.bundle')
        out.write_bytes(dec)
        entries.append(dict(name=name, hash=e['hash'], size=e['size'], cs=e['cs'],
                            sha256=sha, repo=e['repo'], volume=v,
                            category=e['category'], index_asset=f'vol-{v:03d}.json',
                            tar_asset=tar_name, tar_path=tar_path,
                            decrypted_sha256=hashlib.sha256(dec).hexdigest(),
                            decrypted_size=len(dec), local_file=str(out)))
        print(v, len(enc), '->', len(dec), name)
    for v, info in volumes.items():
        p = BASE/'cache'/info['tar_asset']
        info['tar_size'] = p.stat().st_size
        info['tar_sha256'] = hashlib.sha256(p.read_bytes()).hexdigest()
    sources = dict(schema=1, client_sample='JP Android 722 / 2.34.0',
                   official_logical_resource=root,
                   archive_bundle_root='bundles/<hash[:2]>/<hash>',
                   encrypted_sha256_matches_vol_index=True,
                   manifest_keys_saved=False,
                   volumes=[volumes[v] for v in sorted(volumes)],
                   entries=entries)
    (BASE/f'sources-{track}.json').write_text(json.dumps(sources, ensure_ascii=False, indent=2))
    print('entries', len(entries), 'volumes', sorted(volumes))

if __name__ == '__main__':
    import sys; main(sys.argv[1] if len(sys.argv) > 1 else '10203')
