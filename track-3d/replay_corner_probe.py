"""P10：用两场京都 2400 真实回放验证弯道几何与 HMM 分段。

流程：
1. 用除目标赛道外的 119 条有官方 corners 的唯一赛道训练 2 状态 HMM；
   在目标赛道 64 控制点压缩曲率（512 点网格）上 Viterbi，输出 HMM 弯道段、
   与官方连续弯道块的 IoU；对每个 HMM 段做 LM 圆拟合得到半径/残差。
2. 对每场真实回放，按真实 pos_m 计算速度残差（去 200m 滑动均值），
   比较每个 HMM 弯道内部 vs 左右各 200m 直道边带的平均速度，
   输出每匹马的减速量、方向一致数，以及速度残差与 |曲率| 的相关。
3. 输出 lane_raw 的基本统计（范围/唯一值/起步间距），供后续横向标定。

不依赖第三方包。用法：
  python track-3d/replay_corner_probe.py --replays a.decoded.json b.decoded.json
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
    if not m or not course or not course.get("corners"):
        raise SystemExit(f"目标赛道 {cid} 缺少曲线或官方 corners")
    title = m.get("title_zh") or m.get("title", "")
    D = float(re.search(r"(\d{4})m", title).group(1))
    pts = cp.points_for(m["curves"][0], curves)[0]

    # 目标赛道：512 点压缩曲率 + 官方粗标签
    s, k0, k1 = bcp.fit_compressed_curvature(pts, 64, 512)
    L = s[-1]
    blocks = bcp.corner_blocks(course)
    lab = [1 if any(a - 1e-9 <= x <= b + 1e-9 for a, b in blocks) else 0 for x in s]

    # HMM 训练集：除目标外所有有 corners 的唯一赛道
    train = []
    for ocid, om in sorted(uniq.items()):
        if ocid == cid:
            continue
        oc = seg_by.get(ocid)
        if not oc or not oc.get("corners"):
            continue
        opts = cp.points_for(om["curves"][0], curves)[0]
        os_, _, ok1 = bcp.fit_compressed_curvature(opts, 64, 512)
        oblocks = bcp.corner_blocks(oc)
        olab = [1 if any(a - 1e-9 <= x <= b + 1e-9 for a, b in oblocks) else 0 for x in os_]
        train.append(([math.log(max(abs(x), 1e-5)) for x in ok1], olab))
    stats, trans = ap.train_hmm(train)
    p = ap.viterbi([math.log(max(abs(x), 1e-5)) for x in k1], stats, trans)
    runs = bcp.runs(p)
    iou = bcp.iou(p, lab)

    # LM 圆拟合用原始 512 点坐标
    _, hpraw = ap.resample_points(pts, 512)

    def s_to_d(sv):
        return sv / L * D

    print(f"目标赛道 {cid} {title}；训练集={len(train)} 条（排除目标）")
    print(f"官方连续弯道块：{[(round(a, 1), round(b, 1)) for a, b in blocks]}")
    print(f"HMM 弯道段（曲线弧长 s，映射到里程 d=s/L*D）：IoU={iou:.3f}")
    corners = []
    for ri, (a, b) in enumerate(runs):
        fit = ap.fit_circle_lm(hpraw[a:b + 1])
        da, db = s_to_d(s[a]), s_to_d(s[b])
        corners.append((ri + 1, da, db))
        print(f"  C{ri + 1}: s={s[a]:.1f}..{s[b]:.1f}m（长 {s[b]-s[a]:.1f}m）"
              f" → 里程 {da:.0f}..{db:.0f}m；LM 半径 R={fit['R']:.1f}m，RMS={fit['rms']:.2f}m")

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
        grid = list(range(40, int(D - 80), 4))
        # 每匹马速度残差
        horse_res = []
        for hi in range(nh):
            ser = [(f["horses"][hi]["pos_m"], f["horses"][hi]["speed_mps_inferred"])
                   for f in frames]
            horse_res.append(rrp.speed_residual(ser, D, grid, 200.0))

        # 速度残差 vs |曲率| 的相关
        ks_abs = [abs(interp(s, k1, min(1.0, max(0.0, x / D)) * L)) for x in grid]
        corrs = [rrp.pearson(ks_abs, hr) for hr in horse_res]

        print(f"\n== {rp.name}（{len(frames)} 帧 / {nh} 马）")
        print(f"速度残差 vs |曲率| 逐马相关：中位={statistics.median(corrs):+.3f}，"
              f"范围 {min(corrs):+.3f}..{max(corrs):+.3f}；负相关马数 "
              f"{sum(1 for c in corrs if c < 0)}/{nh}")
        for cno, da, db in corners:
            dels = []
            for hr in horse_res:
                inside = [hr[i] for i, x in enumerate(grid) if da <= x <= db]
                left = [hr[i] for i, x in enumerate(grid)
                        if max(0, da - 200) <= x < da]
                right = [hr[i] for i, x in enumerate(grid)
                         if db < x <= min(D - 80, db + 200)]
                flank = left + right
                if inside and flank:
                    dels.append(statistics.mean(inside) - statistics.mean(flank))
            if not dels:
                continue
            neg = sum(1 for d in dels if d < 0)
            print(f"  C{cno} 里程 {da:.0f}..{db:.0f}m：弯内-边带速度残差 "
                  f"均值={statistics.mean(dels):+.3f} m/s，中位={statistics.median(dels):+.3f}，"
                  f"减速马数={neg}/{len(dels)}，范围 {min(dels):+.3f}..{max(dels):+.3f}")

        lanes = [h["lane_raw"] for f in frames for h in f["horses"]]
        init = [h["lane_raw"] for h in frames[0]["horses"]]
        diffs = [init[i + 1] - init[i] for i in range(len(init) - 1)]
        print(f"lane_raw：范围 {min(lanes)}..{max(lanes)}，唯一值 {len(set(lanes))}，"
              f"首帧起步间距中位={statistics.median(diffs) if diffs else 0}，"
              f"首帧={init[:5]}…")

    print("\n说明：HMM 弯道内部速度下降若在多数马/两场都成立，说明真实回放支持该分段；"
          "若仅部分弯或少数马成立，只能说明该弯的减速被体力/技能/名次掩盖，需结合事件或更细帧。")


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--course-id", type=int, default=10809)
    pa.add_argument("--replays", nargs="+", required=True)
    args = pa.parse_args()
    run(args)


if __name__ == "__main__":
    main()
