"""P12：核查 P10 的“C2 弯道减速”结论是否被 1600m 最终冲刺台阶污染。

两场京都 2400m 真实回放的 `results[].last_spurt_start_distance_m` 都在
1601.4..1602.8m。200m 滑动均值残差在速度台阶前会变负、台阶后会变正，
恰好把 C2（官方 corner 3 1500..1750m、corner 4 1750..1997m）拆成
“前半减速、后半加速”。本脚本：

1. 按官方 corner_no 继续拆 C1/C2，重算 P10 同口径 200m 滑动残差；
2. 输出 1200..2100m 每 100m 的平均速度与最后冲刺起点范围；
3. 用逐帧样本做 within-horse OLS：speed ~ |曲率|，逐步加入
   post_spurt 台阶、200m 冲刺斜坡、速度/减益类技能激活数，检查 |曲率|
   系数是否仍稳定为负；
4. 按显式 start_distance_m 区间统计 C1/C2 技能事件类型与体力变化
   （可选 --names 传入 master.mdb 导出的技能名/描述 JSON）。

不依赖第三方包。用法：
  python track-3d/replay_phase_probe.py --replays a.decoded.json b.decoded.json \
      [--names skill_names_47.json]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import bspline_corner_probe as bcp
import calculus_probe as cp
import replay_real_probe as rrp

MAPPING = HERE / "mapping.json"
SEGMENTS = ROOT / "track_model" / "data" / "course-official" / "course-segments.json"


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


def ols(X, y):
    p = len(X[0])
    A = [[sum(X[k][i] * X[k][j] for k in range(len(X))) for j in range(p)] for i in range(p)]
    b = [sum(X[k][i] * y[k] for k in range(len(X))) for i in range(p)]
    beta = solve(A, b)
    yh = [sum(beta[j] * X[k][j] for j in range(p)) for k in range(len(X))]
    ssr = sum((y[k] - yh[k]) ** 2 for k in range(len(X)))
    sst = sum((v - statistics.mean(y)) ** 2 for v in y)
    return beta, (1.0 - ssr / sst if sst else 0.0)


def classify(names, sid):
    d = (names.get(str(sid), {}) or {}).get("desc") or ""
    if "速度を" in d and ("下げ" in d or "落と" in d):
        return "debuff"
    if ("速度が" in d or "速度を" in d) and ("上が" in d or "上げ" in d):
        return "speed"
    if "スタミナ" in d and "回復" in d:
        return "stamina"
    if "持久力" in d or "苦しく" in d:
        return "stamina_other"
    if "疲労" in d:
        return "fatigue"
    return "other"


def fit_models(rows):
    """rows: per-horse raw frame samples [hi, y, abs_k, post, ramp, ns, nd]."""
    ys, X = [], []
    for hi in sorted({r[0] for r in rows}):
        rr = [r for r in rows if r[0] == hi]
        mu = [statistics.mean(r[j] for r in rr) for j in range(1, 7)]
        for r in rr:
            ys.append(r[1] - mu[0])
            X.append([r[j] - mu[j - 1] for j in range(2, 7)])
    out = []
    specs = [
        ("A |k|", [0]),
        ("B |k|+post", [0, 1]),
        ("C |k|+post+ramp", [0, 1, 2]),
        ("D +skills", [0, 1, 2, 3, 4]),
    ]
    for label, idx in specs:
        beta, r2 = ols([[x[i] for i in idx] for x in X], ys)
        out.append((label, beta, r2))
    return out


def run(args):
    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    segs = json.load(open(SEGMENTS, encoding="utf-8"))["courses"]
    seg_by = {c["course_id"]: c for c in segs}
    uniq = {m["course_id"]: m for m in mapping
            if m.get("status") == "unique" and m.get("curves")}
    cid = args.course_id
    m = uniq.get(cid)
    course = seg_by.get(cid)
    if not m or not course:
        raise SystemExit(f"目标赛道 {cid} 缺少曲线或官方 corners")
    title = m.get("title_zh") or m.get("title", "")
    D = float(re.search(r"(\d{4})m", title).group(1))
    pts = cp.points_for(m["curves"][0], curves)[0]
    s, _, k1 = bcp.fit_compressed_curvature(pts, 64, 512)
    L = s[-1]
    corners = course.get("corners") or []
    names = {}
    if args.names:
        names = json.load(open(args.names, encoding="utf-8"))
    print(f"目标赛道 {cid} {title}；官方 corners={[(c['corner_no'], c['from_m'], c['to_m']) for c in corners]}")

    seen_sha = set()
    for path in args.replays:
        rp = Path(path)
        replay = json.load(open(rp, encoding="utf-8"))
        sha = replay.get("source", {}).get("scenario_sha256", "")
        if sha in seen_sha:
            print(f"\n== {rp.name}: 重复回放（sha 相同），跳过")
            continue
        seen_sha.add(sha)
        frames = replay["frames"]
        nh = len(frames[0]["horses"])
        lasts = [r["last_spurt_start_distance_m"] for r in replay["results"]]
        print(f"\n== {rp.name}（{len(frames)} 帧 / {nh} 马 / 事件 {len(replay['events'])}）")
        print(f"最后冲刺起点 last_spurt_start_distance_m：{min(lasts):.2f}..{max(lasts):.2f}m（全部 {nh} 马）")

        # 100m 平均速度（全部马帧样本合成）
        print("每 100m 平均速度 (m/s)：")
        for a in range(1200, 2100, 100):
            vals = [f["horses"][hi]["speed_mps_inferred"] for f in frames
                    for hi in range(nh) if a <= f["horses"][hi]["pos_m"] < a + 100]
            if vals:
                print(f"  {a}-{a + 100}: {statistics.mean(vals):.2f}")

        # 官方 corner_no 速度残差（沿用 P10 的 4m 网格 + 200m 滑动均值残差）
        grid = list(range(40, int(D - 80), 4))
        horse_res = []
        for hi in range(nh):
            ser = [(f["horses"][hi]["pos_m"], f["horses"][hi]["speed_mps_inferred"])
                   for f in frames]
            horse_res.append(rrp.speed_residual(ser, D, grid, 200.0))
        print("官方 corner_no 单弯 200m 滑动残差（弯内−边带，m/s）：")
        for c in corners:
            a, b = float(c["from_m"]), float(c["to_m"])
            dels = []
            for hr in horse_res:
                inside = [hr[i] for i, x in enumerate(grid) if a <= x <= b]
                left = [hr[i] for i, x in enumerate(grid) if max(0, a - 200) <= x < a]
                right = [hr[i] for i, x in enumerate(grid) if b < x <= min(D - 80, b + 200)]
                flank = left + right
                if inside and flank:
                    dels.append(statistics.mean(inside) - statistics.mean(flank))
            neg = sum(1 for d in dels if d < 0)
            print(f"  corner {c['corner_no']} {a:.0f}-{b:.0f}m：均值={statistics.mean(dels):+.3f} "
                  f"中位={statistics.median(dels):+.3f} 负值={neg}/{len(dels)} "
                  f"范围 {min(dels):+.3f}..{max(dels):+.3f}")

        # 原始逐帧样本回归：控制冲刺台阶与技能
        rows = []
        evs_by_h = []
        for hi in range(nh):
            evs = []
            for e in replay["events"]:
                if e.get("runner_index") != hi or e.get("start_distance_m") is None:
                    continue
                st = float(e["start_distance_m"])
                en = e.get("finish_distance_m")
                if en is None or float(en) <= st:
                    en = st + 100.0
                evs.append((st, float(en), classify(names, e.get("skill_id", ""))))
            evs_by_h.append(evs)
            last = lasts[hi]
            for f in frames:
                h = f["horses"][hi]
                pos = h["pos_m"]
                if pos < 40 or pos > 2300:
                    continue
                ak = abs(interp(s, k1, pos / D * L))
                post = 1.0 if pos >= last else 0.0
                ramp = max(0.0, min(1.0, (pos - last) / 200.0))
                ns = sum(1 for a, b, cc in evs if cc == "speed" and a <= pos <= b)
                nd = sum(1 for a, b, cc in evs if cc == "debuff" and a <= pos <= b)
                rows.append([hi, h["speed_mps_inferred"], ak, post, ramp, ns, nd])
        print("within-horse OLS（y=速度；A..D 逐步加入冲刺与技能控制）：")
        for label, beta, r2 in fit_models(rows):
            print(f"  {label}: coef={[round(v, 3) for v in beta]} R2={r2:.3f}")

        # 技能与体力（显式按 start_distance_m 落点）
        if names:
            for label, a, b in [("C1", 600.0, 1000.0), ("C2", 1500.0, 1997.0)]:
                ev = [e for e in replay["events"]
                      if e.get("skill_id") and e.get("start_distance_m") is not None
                      and a <= float(e["start_distance_m"]) < b]
                cc = Counter(classify(names, e["skill_id"]) for e in ev)
                top = Counter(e["skill_id"] for e in ev).most_common(5)
                print(f"  {label} start∈[{a:.0f},{b:.0f})：事件={len(ev)} 唯一技能={len(set(e['skill_id'] for e in ev))} "
                      f"分类={dict(cc)}")
                print("    top=" + "，".join(
                    f"{(names.get(str(k), {}) or {}).get('name', k)}×{v}" for k, v in top))
        for label, a, b in [("C1", 600.0, 1000.0), ("C2", 1500.0, 1997.0)]:
            first, last_hp = [], []
            for hi in range(nh):
                vv = [f["horses"][hi]["hp_raw"] for f in frames
                      if a <= f["horses"][hi]["pos_m"] <= b]
                if vv:
                    first.append(vv[0])
                    last_hp.append(vv[-1])
            if first:
                print(f"  {label} hp_raw：首={statistics.mean(first):.0f} 末={statistics.mean(last_hp):.0f} "
                      f"Δ={statistics.mean(e - s for s, e in zip(first, last_hp)):.0f}")

    print("\n说明：若 |k| 系数在加入 post_spurt/ramp 后由负转正或两场符号不一致，"
          "说明本批回放无法把弯道减速与 1600m 冲刺加速分离；P10 的 C2 负残差"
          "不能继续当作弯道减速证据。")


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--course-id", type=int, default=10809)
    pa.add_argument("--replays", nargs="+", required=True)
    pa.add_argument("--names", default="")
    args = pa.parse_args()
    run(args)


if __name__ == "__main__":
    main()
