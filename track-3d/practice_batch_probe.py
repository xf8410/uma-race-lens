"""P13：在 1000 场日服练习赛真实回放上做跨赛道曲率-速度检验。

数据：uma-race-data/jp-practice-1000-20261225（1000 包、32 条赛道）。
问题：P12 发现 200m 滑动残差会把最终冲刺台阶误判成弯道减速；本脚本用
1000 场数据检验：控制 `last_spurt_start_distance_m` 后，|曲率| 是否仍有
稳定负系数；并比较只放 |k|、加 post_spurt/ramp、加技能与距离平滑项时
系数符号是否翻转。

实现：纯标准库；内置最小 MessagePack 解码器；逐场读包后直接流式累积
within-horse 去均值 OLS 的充分统计量，不落盘 1000 个解码 JSON。

用法：
  python track-3d/practice_batch_probe.py \
    --index ../../uma-race-data/jp-practice-1000-20261225/index.jsonl \
    --names skill_names_47.json [--limit 50] [--all-courses] [--out result.json]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import struct
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "track_model" / "replay"))
import bspline_corner_probe as bcp
import calculus_probe as cp
import decoder

MAPPING = HERE / "mapping.json"


def unpack_msgpack(buf: bytes):
    """最小 MessagePack 解码器，足够解析练习赛响应包。"""
    n = len(buf)

    def rd(i):
        b = buf[i]
        if b <= 0x7F:
            return b, i + 1
        if b >= 0xE0:
            return b - 256, i + 1
        if 0x80 <= b <= 0x8F:
            m = b & 15
            i += 1
            d = {}
            for _ in range(m):
                k, i = rd(i)
                v, i = rd(i)
                d[k] = v
            return d, i
        if 0x90 <= b <= 0x9F:
            k = b & 15
            i += 1
            a = []
            for _ in range(k):
                v, i = rd(i)
                a.append(v)
            return a, i
        if 0xA0 <= b <= 0xBF:
            k = b & 31
            i += 1
            return bytes(buf[i:i + k]).decode("utf-8", "replace"), i + k
        if b == 0xC0:
            return None, i + 1
        if b == 0xC2:
            return False, i + 1
        if b == 0xC3:
            return True, i + 1
        if b in (0xC4, 0xC5, 0xC6):
            ln = 1 << (b - 0xC4)
            sz = struct.unpack_from(">" + ("B", "H", "I")[b - 0xC4], buf, i + 1)[0]
            i += 1 + ln
            return bytes(buf[i:i + sz]), i + sz
        if b == 0xCA:
            return struct.unpack_from(">f", buf, i + 1)[0], i + 5
        if b == 0xCB:
            return struct.unpack_from(">d", buf, i + 1)[0], i + 9
        if b in (0xCC, 0xCD, 0xCE, 0xCF):
            k = 1 << (b - 0xCC)
            return int.from_bytes(buf[i + 1:i + 1 + k], "big"), i + 1 + k
        if b in (0xD0, 0xD1, 0xD2, 0xD3):
            k = 1 << (b - 0xD0)
            return int.from_bytes(buf[i + 1:i + 1 + k], "big", signed=True), i + 1 + k
        if b in (0xD9, 0xDA, 0xDB):
            k = 1 << (b - 0xD9)
            sz = int.from_bytes(buf[i + 1:i + 1 + k], "big")
            i += 1 + k
            return bytes(buf[i:i + sz]).decode("utf-8", "replace"), i + sz
        if b in (0xDC, 0xDD):
            k = 2 if b == 0xDC else 4
            sz = int.from_bytes(buf[i + 1:i + 1 + k], "big")
            i += 1 + k
            a = []
            for _ in range(sz):
                v, i = rd(i)
                a.append(v)
            return a, i
        if b in (0xDE, 0xDF):
            k = 2 if b == 0xDE else 4
            sz = int.from_bytes(buf[i + 1:i + 1 + k], "big")
            i += 1 + k
            d = {}
            for _ in range(sz):
                kk, i = rd(i)
                v, i = rd(i)
                d[kk] = v
            return d, i
        raise ValueError(f"unsupported msgpack byte {b:#x} at {i}")

    v, i = rd(0)
    if i != n:
        raise ValueError(f"trailing {n - i} bytes")
    return v


def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    d = xs[hi] - xs[lo]
    t = 0.0 if d == 0 else (x - xs[lo]) / d
    return ys[lo] * (1.0 - t) + ys[hi] * t


def solve(A, b):
    n = len(A)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        if abs(M[i][i]) < 1e-12:
            continue
        for r in range(i + 1, n):
            f = M[r][i] / M[i][i]
            for c in range(i, n + 1):
                M[r][c] -= f * M[i][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        if abs(M[i][i]) < 1e-12:
            continue
        x[i] = (M[i][n] - sum(M[i][j] * x[j] for j in range(i + 1, n))) / M[i][i]
    return x


class Accum:
    """within-horse 去均值 OLS 的流式充分统计量。"""

    def __init__(self, names):
        self.names = names
        self.p = len(names)
        self.XtX = [[0.0] * self.p for _ in range(self.p)]
        self.Xty = [0.0] * self.p
        self.yty = 0.0
        self.n_rows = 0
        self.n_horses = 0

    def add_horse(self, rows):
        # rows: list of (y, feat_list)
        if len(rows) < 2:
            return
        self.n_horses += 1
        p = self.p
        mu = [statistics.mean(f[j] for _, f in rows) for j in range(p)]
        muy = statistics.mean(y for y, _ in rows)
        for y, f in rows:
            x = [f[j] - mu[j] for j in range(p)]
            yy = y - muy
            self.n_rows += 1
            self.yty += yy * yy
            for i in range(p):
                xi = x[i]
                if xi == 0.0:
                    continue
                self.Xty[i] += xi * yy
                row = self.XtX[i]
                for j in range(p):
                    row[j] += xi * x[j]

    def fit(self):
        beta = solve(self.XtX, self.Xty)
        ssr = self.yty - sum(beta[i] * self.Xty[i] for i in range(self.p))
        r2 = 1.0 - ssr / self.yty if self.yty > 0 else 0.0
        return beta, r2


def classify(names, sid):
    d = (names.get(str(sid), {}) or {}).get("desc") or ""
    if "速度を" in d and ("下げ" in d or "落と" in d):
        return "debuff"
    if ("速度が" in d or "速度を" in d) and ("上が" in d or "上げ" in d):
        return "speed"
    return "other"


def load_geometry(mapping, unique_only):
    curves = cp.load_curves()
    out = {}
    for m in mapping:
        cid = m["course_id"]
        if unique_only and m.get("status") != "unique":
            continue
        if not m.get("curves"):
            continue
        title = m.get("title_zh") or m.get("title", "")
        mt = re.search(r"(\d{4})m", title)
        if not mt:
            continue
        D = float(mt.group(1))
        pts = cp.points_for(m["curves"][0], curves)[0]
        s, _, k1 = bcp.fit_compressed_curvature(pts, 64, 512)
        out[cid] = {"D": D, "s": s, "k1": k1, "L": s[-1],
                    "status": m.get("status"), "title": title}
    return out


def run(args):
    index_path = Path(args.index)
    rows_idx = [json.loads(line) for line in open(index_path, encoding="utf-8")]
    if args.limit:
        rows_idx = rows_idx[:args.limit]
    names = json.load(open(args.names, encoding="utf-8")) if args.names else {}
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    geom = load_geometry(mapping, unique_only=not args.all_courses)
    print(f"index={index_path} races={len(rows_idx)} geom_courses={len(geom)} "
          f"unique_only={not args.all_courses}")

    pooled = {}
    def mk(name):
        return {
            "A": Accum(["ak"]),
            "B": Accum(["ak", "post"]),
            "C": Accum(["ak", "post", "ramp"]),
            "D": Accum(["ak", "post", "ramp", "ns", "nd"]),
            "E": Accum(["ak", "post", "ramp", "ns", "nd", "u", "u2", "u3"]),
        }[name]
    for key in ["A", "B", "C", "D", "E"]:
        pooled[key] = mk(key)
    per_course = defaultdict(lambda: {"A": mk("A"), "C": mk("C"), "E": mk("E")})
    stats = Counter()
    spurt_offsets = []
    errors = []
    t0 = time.time()

    for ri, item in enumerate(rows_idx):
        pkt = Path(args.index).parent / item["file"]
        cid = item["course_set"]
        if cid not in geom:
            stats["skip_no_geom"] += 1
            continue
        g = geom[cid]
        D = g["D"]
        try:
            doc = unpack_msgpack(pkt.read_bytes())
            inp, scen = decoder.parse_race_result(doc)
            rep = decoder.decode_scenario(scen, inp)
        except Exception as e:  # noqa
            errors.append((pkt.name, repr(e)))
            continue
        stats["races"] += 1
        frames = rep["frames"]
        nh = len(frames[0]["horses"]) if frames else 0
        results = rep.get("results") or []
        res_by_idx = {int(r.get("runner_index", i)): r for i, r in enumerate(results)}
        if len(res_by_idx) != nh:
            res_by_idx = {i: r for i, r in enumerate(results)}
        # 预分类事件，按 runner 分组
        evs_by_h = [[] for _ in range(nh)]
        for e in rep.get("events") or []:
            hi = e.get("runner_index")
            st = e.get("start_distance_m")
            if hi is None or not (0 <= hi < nh) or st is None:
                continue
            en = e.get("finish_distance_m")
            try:
                st = float(st)
                en = float(en) if en is not None else st + 100.0
            except (TypeError, ValueError):
                continue
            if en <= st:
                en = st + 100.0
            c = classify(names, e.get("skill_id", ""))
            if c in ("speed", "debuff"):
                evs_by_h[hi].append((st, en, c))
        for hi in range(nh):
            r = res_by_idx.get(hi, {})
            last = r.get("last_spurt_start_distance_m")
            if last is None:
                stats["skip_no_last_spurt"] += 1
                continue
            last = float(last)
            if last <= 0.0 or last > D:
                stats["skip_bad_last_spurt"] += 1
                continue
            spurt_offsets.append(last - (D - 800.0))
            evs = evs_by_h[hi]
            horse_rows = []
            for f in frames:
                h = f["horses"][hi]
                pos = h.get("pos_m")
                if pos is None or pos < 40.0 or pos > D - 40.0:
                    continue
                sp = h.get("speed_mps_inferred")
                if sp is None:
                    continue
                ak = abs(interp(g["s"], g["k1"], pos / D * g["L"]))
                post = 1.0 if pos >= last else 0.0
                ramp = max(0.0, min(1.0, (pos - last) / 200.0))
                ns = 0
                nd = 0
                for a, b, cc in evs:
                    if a <= pos <= b:
                        if cc == "speed":
                            ns += 1
                        elif cc == "debuff":
                            nd += 1
                u = pos / D
                feats = {
                    "ak": ak, "post": post, "ramp": ramp,
                    "ns": float(ns), "nd": float(nd),
                    "u": u, "u2": u * u, "u3": u * u * u,
                }
                horse_rows.append((float(sp), feats))
            if not horse_rows:
                continue
            stats["horses"] += 1
            stats["rows"] += len(horse_rows)
            for key in ["A", "B", "C", "D", "E"]:
                acc = pooled[key]
                acc.add_horse([(y, [f[n] for n in acc.names]) for y, f in horse_rows])
            for key in ["A", "C", "E"]:
                acc = per_course[cid][key]
                acc.add_horse([(y, [f[n] for n in acc.names]) for y, f in horse_rows])
        if (ri + 1) % 100 == 0:
            print(f"  progress {ri + 1}/{len(rows_idx)} races={stats['races']} "
                  f"horses={stats['horses']} elapsed={time.time() - t0:.1f}s")
            sys.stdout.flush()

    print(f"\n解码/统计：races={stats['races']} horses={stats['horses']} rows={stats['rows']} "
          f"skip_no_geom={stats['skip_no_geom']} skip_no_last_spurt={stats['skip_no_last_spurt']} "
          f"skip_bad_last_spurt={stats['skip_bad_last_spurt']} errors={len(errors)}")
    if errors:
        print("前 5 个错误：", errors[:5])
    if spurt_offsets:
        print(f"last_spurt - (D-800)：中位={statistics.median(spurt_offsets):+.2f}m "
              f"范围 {min(spurt_offsets):+.2f}..{max(spurt_offsets):+.2f}；"
              f"|offset|<=10m 占比={sum(1 for x in spurt_offsets if abs(x) <= 10) / len(spurt_offsets):.1%}")

    def show(label, acc):
        beta, r2 = acc.fit()
        print(f"  {label}: n_rows={acc.n_rows} horses={acc.n_horses} R2_within={r2:.3f}")
        for n, b in zip(acc.names, beta):
            print(f"    {n:5s} {b:+.4f}")

    print("\n== 全样本 within-horse OLS（y=speed）")
    for key in ["A", "B", "C", "D", "E"]:
        show(f"{key} ({'+'.join(pooled[key].names)})", pooled[key])

    print("\n== 逐赛道 |曲率| 系数（A 仅 |k|；C +post+ramp；E +技能+距离三次项）")
    rows = []
    for cid in sorted(per_course):
        a_acc, c_acc, e_acc = per_course[cid]["A"], per_course[cid]["C"], per_course[cid]["E"]
        ba, _ = a_acc.fit()
        bc, _ = c_acc.fit()
        be, _ = e_acc.fit()
        rows.append((cid, g_title(cid, geom), a_acc.n_rows, ba[0], bc[0], be[0]))
        print(f"  {cid} {g_title(cid, geom)} n={a_acc.n_rows}: A={ba[0]:+.3f} C={bc[0]:+.3f} E={be[0]:+.3f}")
    for idx, label in [(3, "A"), (4, "C"), (5, "E")]:
        neg = sum(1 for r in rows if r[idx] < 0)
        vals = [r[idx] for r in rows]
        print(f"  {label}: 负系数赛道 {neg}/{len(rows)}，中位={statistics.median(vals):+.3f}")

    out = {
        "stats": dict(stats), "errors": errors[:20],
        "pooled": {k: {"names": v.names, "beta": v.fit()[0], "r2": v.fit()[1],
                       "n_rows": v.n_rows, "n_horses": v.n_horses}
                   for k, v in pooled.items()},
        "per_course": [{"course_id": cid, "title": title, "n_rows": n,
                        "A_ak": a, "C_ak": c, "E_ak": e}
                       for cid, title, n, a, c, e in rows],
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print("written", args.out)


def g_title(cid, geom):
    return geom.get(cid, {}).get("title", str(cid))


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--index", required=True)
    pa.add_argument("--names", default="")
    pa.add_argument("--limit", type=int, default=0)
    pa.add_argument("--all-courses", action="store_true",
                    help="包含 variant 赛道（曲线取 curves[0]）")
    pa.add_argument("--out", default="")
    args = pa.parse_args()
    run(args)


if __name__ == "__main__":
    main()
