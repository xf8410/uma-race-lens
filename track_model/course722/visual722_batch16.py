#!/usr/bin/env python3
"""Batch export remaining 16 daytime visual courses (722) + centerline alignment.

Own pipeline: vol-index inventory -> manifest deps closure (skip shader/
gallopdefault, same as Tokyo/10203) -> extract from cached volume tars ->
encrypted SHA-256 vs vol index -> decrypt (key local only, never written to
outputs) -> UnityFS check -> export_course_visual.py (local patched copy in
this dir, read before use) -> own centerline sampler from local an_pos
raw-json -> own stdlib GLB ray alignment. GLBs stay local (not pushed).
"""
import hashlib, json, math, struct, subprocess, sys, tarfile
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).parent
ROOT = BASE.parent
XBASE = [0x53,0xfb,0x83,0xee,0x99,0x4c,0x0f,0x11,0xef,0x96,0xd4]
ROAD = ('base_lm00','base_lm01','turf_lm00','turf_lm01','dirt_lm00','dirt_lm01')

TRACKS = [  # track_id, name_zh (venue from data/courses.json via course-resource-map722)
 ('10001','札幌'),('10002','函馆'),('10003','新潟'),('10004','福岛'),
 ('10005','中山'),('10007','中京'),('10008','京都'),('10009','阪神'),
 ('10010','小仓'),('10101','大井'),('10103','川崎'),('10104','船桥'),
 ('10105','盛冈'),('10201','隆尚（ロンシャン）'),('10202','圣安妮塔公园（サンタアニタパーク）'),
 ('11008','未知（master/course表无此track，见报告）'),
]

def decrypt(data, key):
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
            vol[e['name']] = dict(volume=d['volume'], repo=d['repo'], category=d['category'], **e)
    return vol

def closure(man, root):
    seen, stack = set(), [root]
    while stack:
        n = stack.pop()
        if n in seen or n in ('shader','sourceresources/3d/_setting/gallopdefault'):
            continue
        seen.add(n)
        r = man.get(n)
        if r:
            stack += [d for d in r['deps'].split(';') if d]
    return seen

_tar_sha = {}
def tar_info(tar_name):
    if tar_name not in _tar_sha:
        p = BASE/'cache'/tar_name
        h = hashlib.sha256()
        with open(p,'rb') as fh:
            for chunk in iter(lambda: fh.read(1<<20), b''):
                h.update(chunk)
        _tar_sha[tar_name] = (p.stat().st_size, h.hexdigest())
    return _tar_sha[tar_name]

def extract(track, vol, man, tars):
    root = f'3d/env/race/race{track}/race{track}_0000/pfb_env_race{track}_0000_002'
    names = sorted(closure(man, root))
    outdir = BASE/f'bundles-{track}'; outdir.mkdir(exist_ok=True)
    entries, volumes = [], {}
    for name in names:
        e = vol[name]; v = e['volume']
        tar_name = f"android-{v:03d}-{e['category']}.tar"
        volumes[v] = dict(volume=v, repo=e['repo'], index_asset=f'vol-{v:03d}.json', tar_asset=tar_name)
        if v not in tars:
            tars[v] = tarfile.open(BASE/'cache'/tar_name)
        tar_path = f"bundles/{e['hash'][:2]}/{e['hash']}"
        member = tars[v].extractfile(tar_path)
        if member is None:
            raise RuntimeError(f'missing in tar: {tar_path}')
        enc = member.read()
        sha = hashlib.sha256(enc).hexdigest()
        assert len(enc) == e['size'] and sha == e['sha256'], (name, len(enc), sha)
        key = int(man[name]['key'])
        dec = decrypt(enc, key) if key else enc
        assert dec[:7] == b'UnityFS', name
        out = outdir/(Path(name).name + '.bundle')
        out.write_bytes(dec)
        entries.append(dict(name=name, hash=e['hash'], size=e['size'], cs=e['cs'], sha256=sha,
                            repo=e['repo'], volume=v, category=e['category'],
                            index_asset=f'vol-{v:03d}.json', tar_asset=tar_name, tar_path=tar_path,
                            decrypted_sha256=hashlib.sha256(dec).hexdigest(), decrypted_size=len(dec),
                            local_file=f'bundles-{track}/'+out.name))
    for v, info in volumes.items():
        info['tar_size'], info['tar_sha256'] = tar_info(info['tar_asset'])
    sources = dict(schema=1, client_sample='JP Android 722 / 2.34.0', official_logical_resource=root,
                   archive_bundle_root='bundles/<hash[:2]>/<hash>',
                   encrypted_sha256_matches_vol_index=True, manifest_keys_saved=False,
                   volumes=[volumes[v] for v in sorted(volumes)], entries=entries)
    (BASE/f'sources-{track}.json').write_text(json.dumps(sources, ensure_ascii=False, indent=2))
    return root, entries

def export_glb(track, entries):
    outdir = BASE/f'bundles-{track}'
    prefab = outdir/f'pfb_env_race{track}_0000_002.bundle'
    deps = [str(outdir/Path(e['local_file']).name) for e in entries
            if Path(e['local_file']).name != prefab.name]
    glb = BASE/f'race{track}-course-daytime.glb'
    report = BASE/f'race{track}-course-daytime.validation.json'
    cmd = [str(BASE/'venv/bin/python'), str(BASE/'export_course_visual.py'),
           '--prefab', str(prefab)]
    for d in deps:
        cmd += ['--dependency', d]
    cmd += ['--output', str(glb), '--report', str(report)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'export failed rc={r.returncode}: {r.stdout[-2000:]} {r.stderr[-2000:]}')
    return glb, json.loads(report.read_text()), r.stdout.strip().splitlines()[-2:]

# ---- centerline (own sampler from local an_pos raw-json) ----
def load_lane(path):
    doc = json.loads(Path(path).read_text())
    for o in doc['objects']:
        if o.get('classId') == 114 and 'key' in o.get('data', {}):
            data = o['data']; key = data['key']
            pts = list(zip(key['valueX']['Array'], key['valueY']['Array'], key['valueZ']['Array']))
            assert len(pts) == 1001, (path, len(pts))
            return int(data['Distance']), pts
    raise RuntimeError(f'no CourseLaneAnim object in {path}')

def centerline(track):
    crm = json.loads((BASE/'course-resource-map722.json').read_text())
    cs = [c for c in crm['courses'] if str(c['track_id']) == track and c['normal_resource_in_index']]
    if not cs:
        return None
    turf = [c for c in cs if c['ground'] == 1] or cs
    best = min(turf, key=lambda c: (abs(c['distance']-1600), c['distance']))
    raw_dir = ROOT/'data/course-official/raw-json/an_pos'
    dist, pts = load_lane(raw_dir/(best['normal_resource']+'.json'))
    assert dist == best['distance'], (dist, best)
    samples = [{'distance_m': dist*i/1000.0, 'position': list(pts[i])} for i in range(1001)]
    over = None
    if best['overrun_resource_in_index']:
        odist, opts = load_lane(raw_dir/(best['overrun_resource']+'.json'))
        step = dist/1000.0
        n = int(math.ceil(odist/step - 1e-9))
        for j in range(1, n+1):
            rem = min(j*step, float(odist))
            frame = rem/odist*1000.0
            idx = int(frame)
            if idx >= 1000:
                pos = list(opts[1000])
            else:
                t = frame-idx
                pos = [opts[idx][k] + (opts[idx+1][k]-opts[idx][k])*t for k in range(3)]
            samples.append({'distance_m': dist+rem, 'position': pos})
        over = dict(resource=best['overrun_resource'], distance_m=odist)
    meta = dict(course_id=best['course_id'], distance_m=dist, ground=best['ground_name'],
                normal_resource=best['normal_resource'], overrun=over, points=len(samples))
    (BASE/f'race{track}.centerline.json').write_text(
        json.dumps(dict(meta=meta, samples=samples), ensure_ascii=False))
    return meta, samples

# ---- alignment (own stdlib GLB ray cast, generalized from alignment10203.py) ----
def alignment(track, glb_path, meta, samples):
    data = Path(glb_path).read_bytes()
    assert data[:4] == b'glTF'
    ln, _ = struct.unpack_from('<I4s', data, 12)
    gltf = json.loads(data[20:20+ln])
    off = 20+ln
    bln, _ = struct.unpack_from('<I4s', data, off)
    binchunk = data[off+8:off+8+bln]
    def accessor(i):
        a = gltf['accessors'][i]; bv = gltf['bufferViews'][a['bufferView']]
        start = bv.get('byteOffset',0)+a.get('byteOffset',0)
        comp = {5126:('f',4),5123:('H',2),5125:('I',4),5121:('B',1)}[a['componentType']]
        ncomp = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        stride = bv.get('byteStride', comp[1]*ncomp)
        return [struct.unpack_from('<'+comp[0]*ncomp, binchunk, start+k*stride)
                for k in range(a['count'])]
    def mat_mul(A,B):
        return [sum(A[r*4+k]*B[k*4+c] for k in range(4)) for r in range(4) for c in range(4)]
    def node_mat(n):
        if 'matrix' in n:
            m = n['matrix']; return [m[c*4+r] for r in range(4) for c in range(4)]
        t = n.get('translation',[0,0,0]); q = n.get('rotation',[0,0,0,1]); s = n.get('scale',[1,1,1])
        x,y,z,w = q
        R = [1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w),0, 2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w),0,
             2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y),0, 0,0,0,1]
        S = [s[0],0,0,0, 0,s[1],0,0,0,0,s[2],0, 0,0,0,1]
        T = [1,0,0,t[0], 0,1,0,t[1], 0,0,1,t[2], 0,0,0,1]
        return mat_mul(T, mat_mul(R,S))
    def apply(M,p):
        return tuple(M[r*4]*p[0]+M[r*4+1]*p[1]+M[r*4+2]*p[2]+M[r*4+3] for r in range(3))
    world = {}
    def walk(idx,parent):
        M = mat_mul(parent, node_mat(gltf['nodes'][idx])); world[idx] = M
        for c in gltf['nodes'][idx].get('children',[]):
            walk(c,M)
    I = [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]
    for r in gltf['scenes'][gltf.get('scene',0)]['nodes']:
        walk(r,I)
    tris, mesh_names = [], []
    for idx,n in enumerate(gltf['nodes']):
        if 'mesh' not in n:
            continue
        mesh = gltf['meshes'][n['mesh']]; name = mesh.get('name') or n.get('name','')
        mesh_names.append(name)
        if name not in ROAD:
            continue
        for prim in mesh['primitives']:
            pos = [apply(world[idx],p) for p in accessor(prim['attributes']['POSITION'])]
            idxs = [v[0] for v in accessor(prim['indices'])] if 'indices' in prim else list(range(len(pos)))
            for k in range(0,len(idxs)-2,3):
                tris.append((name,pos[idxs[k]],pos[idxs[k+1]],pos[idxs[k+2]]))
    CELL = 10.0; grid = defaultdict(list)
    for ti,(name,a,b,c) in enumerate(tris):
        xs = [a[0],b[0],c[0]]; zs = [a[2],b[2],c[2]]
        for gx in range(int(min(xs)//CELL), int(max(xs)//CELL)+1):
            for gz in range(int(min(zs)//CELL), int(max(zs)//CELL)+1):
                grid[(gx,gz)].append(ti)
    def ray_y(x,z):
        hits = []
        for ti in grid.get((int(x//CELL),int(z//CELL)),[]):
            name,a,b,c = tris[ti]
            d = (b[2]-c[2])*(a[0]-c[0])+(c[0]-b[0])*(a[2]-c[2])
            if abs(d) < 1e-12:
                continue
            u = ((b[2]-c[2])*(x-c[0])+(c[0]-b[0])*(z-c[2]))/d
            v = ((c[2]-a[2])*(x-c[0])+(a[0]-c[0])*(z-c[2]))/d
            w = 1-u-v
            if u >= -1e-9 and v >= -1e-9 and w >= -1e-9:
                hits.append((name, u*a[1]+v*b[1]+w*c[1]))
        return hits
    rows = []
    for s in samples:
        x,y,z = s['position']; hits = ray_y(x,z)
        if hits:
            name,ry = min(hits, key=lambda h: abs(h[1]-y))
            rows.append(dict(distance_m=s['distance_m'], center_y=y, road_y=ry, dy=y-ry, mesh=name, hits=len(hits)))
        else:
            rows.append(dict(distance_m=s['distance_m'], center_y=y, road_y=None, dy=None, mesh=None, hits=0))
    def stats(rs):
        hit = [r for r in rs if r['dy'] is not None]; dys = sorted(r['dy'] for r in hit)
        def pct(p):
            return dys[min(len(dys)-1,int(p*len(dys)))] if dys else None
        return dict(points=len(rs), hit=len(hit), miss=len(rs)-len(hit),
                    hit_rate=(len(hit)/len(rs) if rs else None),
                    dy_min=dys[0] if dys else None, dy_p05=pct(.05), dy_median=pct(.5),
                    dy_p95=pct(.95), dy_max=dys[-1] if dys else None,
                    abs_dy_max=max((abs(d) for d in dys), default=None),
                    abs_dy_le_0_1m=sum(1 for d in dys if abs(d) <= 0.1),
                    abs_dy_le_0_5m=sum(1 for d in dys if abs(d) <= 0.5),
                    abs_dy_le_1m=sum(1 for d in dys if abs(d) <= 1.0),
                    miss_distances=[r['distance_m'] for r in rs if r['dy'] is None][:50])
    D = meta['distance_m']
    result = dict(track=track, glb=Path(glb_path).name, centerline_meta=meta,
                  road_meshes=list(ROAD), road_triangles=len(tris),
                  all_mesh_names=sorted(set(mesh_names)),
                  all=stats(rows),
                  main=stats([r for r in rows if r['distance_m'] <= D]),
                  overrun=stats([r for r in rows if r['distance_m'] > D]),
                  by_mesh={m: sum(1 for r in rows if r['mesh'] == m) for m in ROAD},
                  worst=sorted([r for r in rows if r['dy'] is not None],
                               key=lambda r: -abs(r['dy']))[:10])
    (BASE/f'race{track}.alignment.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    return result

def main():
    only = sys.argv[1:] or None
    vol = load_indexes()
    man = {r['name']: r for r in json.loads((BASE/'manifest-3d_cutt.local.json').read_text())}
    tars = {}
    summary = []
    for track, name_zh in TRACKS:
        if only and track not in only:
            continue
        rec = dict(track=track, name_zh=name_zh)
        try:
            root, entries = extract(track, vol, man, tars)
            rec['root'] = root
            rec['closure_bundles'] = len(entries)
            rec['volumes'] = sorted({e['volume'] for e in entries})
            glb, val, tail = export_glb(track, entries)
            rec['glb_file'] = glb.name
            rec['glb_size'] = val['output_size']
            rec['glb_sha256'] = val['output_sha256']
            rec['counts'] = val['counts']
            rec['unresolved'] = val.get('unresolved_optional_shader_or_lightmap_references', [])
            rec['export_tail'] = tail
            cl = centerline(track)
            if cl is None:
                rec['alignment'] = None
                rec['alignment_failure'] = '无 an_pos 中心线资源（course-resource-map722 无此 track；vol 索引无 an_pos_race%s）' % track
            else:
                meta, samples = cl
                al = alignment(track, glb, meta, samples)
                rec['alignment'] = {k: al[k] for k in ('centerline_meta','road_triangles','all','main','overrun','by_mesh')}
            rec['status'] = 'ok'
        except Exception as e:
            rec['status'] = 'failed'
            rec['error'] = f'{type(e).__name__}: {e}'
        summary.append(rec)
        print(json.dumps(rec, ensure_ascii=False)[:600], flush=True)
    out = BASE/'batch16-summary.json'
    if only and out.exists():
        old = {r['track']: r for r in json.loads(out.read_text())}
        for r in summary:
            old[r['track']] = r
        summary = [old[t] for t,_ in TRACKS if t in old]
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print('summary ->', out)

if __name__ == '__main__':
    main()
