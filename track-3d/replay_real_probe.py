"""P9：两场唯一真实回放（replay-1.3.0）接入与赛道指纹识别。

输入为 `track_model/replay/decoder.py` 解码出的 *.decoded.json；脚本做三件事：
1. 运动学对账：相邻帧 Δpos 与梯形积分 ∫v dt 比较，确认 pos_m / speed_mps 单位；
2. 冲线里程：按每匹马的 finish_time_sim_sec 插值位置，识别比赛里程 D；
3. 赛道指纹：只用真实回放的纵向速度残差（去 200m 滑动均值）与候选赛道
   |曲率| 的负相关，在 D 相同的唯一赛道中排名；分别做全马汇总和逐马排名。

不依赖第三方包。用法：
  python track-3d/replay_real_probe.py --replays path/a.decoded.json path/b.decoded.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import algorithms_probe as ap
import bspline_corner_probe as bcp
import calculus_probe as cp

MAPPING = HERE / "mapping.json"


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


def pearson(xs, ys):
    n = len(xs)
    mx = statistics.mean(xs)
    my = statistics.mean(ys)
    cov = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    vx = sum((a - mx) ** 2 for a in xs)
    vy = sum((b - my) ** 2 for b in ys)
    return cov / math.sqrt(vx * vy) if vx > 0 and vy > 0 else 0.0


def q(vals, p):
    s = sorted(vals)
    return s[int(p * (len(s) - 1))] if s else float("nan")


def kinematics(replay):
    frames = replay["frames"]
    nh = len(frames[0]["horses"])
    abs_err, rel_err, signed = [], [], []
    dt_small = dt_large = 0
    for k in range(len(frames) - 1):
        dt = frames[k + 1]["time_sec"] - frames[k]["time_sec"]
        if dt <= 0:
            continue
        if dt < 0.2:
            dt_small += 1
        else:
            dt_large += 1
        for hi in range(nh):
            a = frames[k]["horses"][hi]
            b = frames[k + 1]["horses"][hi]
            dp = b["pos_m"] - a["pos_m"]
            integ = 0.5 * (a["speed_mps_inferred"] + b["speed_mps_inferred"]) * dt
            e = dp - integ
            abs_err.append(abs(e))
            signed.append(e)
            if abs(dp) > 0.1:
                rel_err.append(abs(e) / abs(dp))
    return {
        "frames": len(frames),
        "horses": nh,
        "dt_small": dt_small,
        "dt_large": dt_large,
        "pairs": len(abs_err),
        "abs_med": statistics.median(abs_err),
        "abs_p90": q(abs_err, 0.9),
        "abs_max": max(abs_err),
        "rmse": math.sqrt(sum(e * e for e in signed) / len(signed)),
        "signed_mean": statistics.mean(signed),
        "rel_med": statistics.median(rel_err),
        "rel_p90": q(rel_err, 0.9),
    }


def infer_distance(replay):
    """按每匹马的 finish_time_sim_sec 插值 pos，取中位数并取整到 100m。"""
    frames = replay["frames"]
    nh = len(frames[0]["horses"])
    ts = [f["time_sec"] for f in frames]
    vals = []
    for r in replay["results"]:
        hi = r["runner_index"]
        pos = [f["horses"][hi]["pos_m"] for f in frames]
        vals.append(interp(ts, pos, r["finish_time_sim_sec"]))
    med = statistics.median(vals)
    D = round(med / 100.0) * 100.0
    return D, med, vals


def load_candidates(D, curves, mapping):
    cands = []
    pat = re.compile(r"(\d{4})m")
    for m in mapping:
        if m.get("status") != "unique" or not m.get("curves"):
            continue
        title = m.get("title_zh") or m.get("title", "")
        mm = pat.search(title)
        if not mm or int(mm.group(1)) != int(D):
            continue
        pts = cp.points_for(m["curves"][0], curves)[0]
        s, hp = ap.resample_points(pts, 512)
        L = s[-1]
        k = [abs(v) for v in bcp.signed_curvature(
            [p[0] for p in hp], [p[2] for p in hp], s, 9)]
        cands.append({"course_id": m["course_id"], "title": title,
                      "L": L, "s": s, "k": k})
    return cands


def speed_residual(series, D, grid, win_m):
    xs = [p for p, v in series]
    vs = [v for p, v in series]
    vals = [interp(xs, vs, x) for x in grid]
    win = int(round(win_m / (grid[1] - grid[0])))
    out = []
    for i, v in enumerate(vals):
        lo = max(0, i - win)
        hi = min(len(vals), i + win + 1)
        out.append(v - statistics.mean(vals[lo:hi]))
    return out


def score_candidates(res, grid, D, cands):
    scores = []
    for c in cands:
        ks = [interp(c["s"], c["k"], min(1.0, max(0.0, x / D)) * c["L"]) for x in grid]
        scores.append((pearson(ks, res), c["course_id"], c["title"]))
    scores.sort(key=lambda t: t[0])
    return scores


def identify_course(replay, D, cands):
    frames = replay["frames"]
    nh = len(frames[0]["horses"])
    series = [[(f["horses"][hi]["pos_m"], f["horses"][hi]["speed_mps_inferred"])
               for f in frames] for hi in range(nh)]
    ds = 4.0
    grid = [x for x in range(40, int(D - 80), int(ds))]

    horse_res = [speed_residual(s, D, grid, 200.0) for s in series]
    agg_res = [statistics.mean(hr[i] for hr in horse_res) for i in range(len(grid))]
    agg_scores = score_candidates(agg_res, grid, D, cands)

    top_id = agg_scores[0][1]
    per_horse = []
    for hr in horse_res:
        sc = score_candidates(hr, grid, D, cands)
        rank = [i for i, (_, cid, _) in enumerate(sc) if cid == top_id][0] + 1
        per_horse.append((sc[0][1], sc[0][2], sc[0][0], rank))
    return agg_scores, per_horse


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--replays", nargs="+", required=True)
    ap_.add_argument("--ds", type=float, default=4.0)
    args = ap_.parse_args()

    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    cache = {}
    for path in args.replays:
        p = Path(path)
        replay = json.load(open(p, encoding="utf-8"))
        sha = replay.get("source", {}).get("scenario_sha256", "")
        if sha in cache:
            print(f"\n== {p.name}: 与 {cache[sha]} 哈希相同，跳过重复包")
            continue
        cache[sha] = p.name
        print(f"\n== {p.name}")
        print(f"schema={replay.get('schema_version')} sha256={sha[:16]}…")
        kin = kinematics(replay)
        print("A. 运动学对账（Δpos vs 梯形 ∫v dt）："
              f"{kin['frames']} 帧 / {kin['horses']} 马 / {kin['pairs']} 对；"
              f"dt<0.2s {kin['dt_small']} 个，dt≥0.2s {kin['dt_large']} 个")
        print(f"   |误差| 中位={kin['abs_med']:.4f}m p90={kin['abs_p90']:.4f}m "
              f"max={kin['abs_max']:.4f}m RMSE={kin['rmse']:.4f}m "
              f"有符号均值={kin['signed_mean']:+.4f}m")
        print(f"   相对误差 中位={100*kin['rel_med']:.3f}% p90={100*kin['rel_p90']:.3f}%")

        D, med_cross, cross_vals = infer_distance(replay)
        print(f"B. 冲线里程：按 9 匹 finish_time_sim_sec 插值位置中位={med_cross:.2f}m "
              f"→ 赛道里程 D={D:.0f}m（各马 {min(cross_vals):.1f}–{max(cross_vals):.1f}m）")

        cands = load_candidates(D, curves, mapping)
        agg_scores, per_horse = identify_course(replay, D, cands)
        print(f"C. 赛道指纹：候选 {len(cands)} 条 {D:.0f}m 唯一赛道；"
              "负相关越强 = 速度在弯道下降越一致")
        print("   全马汇总 top-3：")
        for r, cid, title in agg_scores[:3]:
            print(f"     {r:+.3f}  {cid}  {title}")
        best = agg_scores[0]
        second = agg_scores[1] if len(agg_scores) > 1 else (float("nan"), 0, "")
        print(f"   top1 领先 top2 的差距：{second[0]-best[0]:.3f} 相关单位（top2 更接近 0）")
        top1_count = sum(1 for x in per_horse if x[0] == best[1])
        print(f"   逐马 top1 命中：{top1_count}/{len(per_horse)}；"
              f"逐马 rank（对 top1 赛道）：{[x[3] for x in per_horse]}")
        print(f"   逐马相关范围：{min(x[2] for x in per_horse):+.3f} ~ "
              f"{max(x[2] for x in per_horse):+.3f}")
    print("\n结论：")
    print("- 若运动学误差在厘米级、冲线里程是整百米、逐马都指向同一条赛道，"
          "真实回放可作为后续 Bundle/地图匹配的外部真值。")
    print("- 赛道指纹只用纵向速度，场地/距离不同时可能失效；要跨距离识别需结合"
          "横向 lane、事件或 packet 元数据。")


if __name__ == "__main__":
    main()
