"""P6：64 控制点 B 样条压缩后，曲率与官方弯道半径是否保持。

P5 验证了压缩后的位置误差；本脚本验证下游几何量：
1. 121 条唯一赛道上，压缩前后带符号曲率的 RMSE / 相关系数；
2. 422 个官方弯道段上，压缩前后弯道中位曲率换算出的等效半径相对误差。
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import algorithms_probe as ap
import calculus_probe as cp
import replay_lane_probe as rlp
import track_bundle_probe as tb

HERE = Path(__file__).resolve().parent
MAPPING = HERE / "mapping.json"
SEGMENTS = HERE.parent / "track_model" / "data" / "course-official" / "course-segments.json"


def signed_curvature(x, z, s, smooth_window=9):
    n = len(x)
    theta = []
    for i in range(n):
        a = max(0, i - 1)
        b = min(n - 1, i + 1)
        theta.append(math.atan2(x[b] - x[a], z[b] - z[a]))
    k = [0.0] * n
    for i in range(1, n - 1):
        d = theta[i + 1] - theta[i - 1]
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        k[i] = d / (s[i + 1] - s[i - 1])
    return ap.sg_smooth(k, smooth_window, 2)


def original_and_compressed(points, n_ctrl):
    s, hp = ap.resample_points(points, 256)
    L = s[-1]
    x0 = [p[0] for p in hp]
    z0 = [p[2] for p in hp]
    B = rlp.design_matrix(s, L, n_ctrl)
    bx, bz = tb.wls_spline_2d(B, x0, z0, [1.0] * 256, 1e-6, n_ctrl)
    x1 = rlp.predict(B, bx)
    z1 = rlp.predict(B, bz)
    return s, signed_curvature(x0, z0, s), signed_curvature(x1, z1, s)


def corr(a, b):
    ma = sum(a) / len(a)
    mb = sum(b) / len(b)
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    if den == 0:
        return 0.0
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / den


def summarize(vals):
    return (statistics.median(vals),
            sorted(vals)[int(0.9 * (len(vals) - 1))],
            max(vals))


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--n-list", default="32,48,64")
    args = ap_.parse_args()
    n_list = [int(x) for x in args.n_list.split(",") if x.strip()]

    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    uniq = {m["course_id"]: m for m in mapping if m.get("status") == "unique"}
    segs = json.load(open(SEGMENTS, encoding="utf-8"))["courses"]

    print(f"赛道: {len(uniq)}；官方弯道段来自 {len(segs)} 条 course-segments 记录")
    for n_ctrl in n_list:
        k_rmses, k_corrs, k_ratios = [], [], []
        radius_rel = []
        radius_orig = []
        radius_new = []
        n_corners = 0
        for cid, m in uniq.items():
            pts = cp.points_for(m["curves"][0], curves)[0]
            s, k0, k1 = original_and_compressed(pts, n_ctrl)
            k_rmses.append(math.sqrt(sum((a - b) ** 2 for a, b in zip(k0, k1)) / len(k0)))
            k_corrs.append(corr(k0, k1))
            idx = [i for i in range(len(k0)) if abs(k0[i]) > 0.002]
            if idx:
                k_ratios.append(statistics.median(
                    abs(k1[i]) / abs(k0[i]) for i in idx))
        for c in segs:
            cid = c["course_id"]
            if cid not in uniq or not c.get("corners"):
                continue
            pts = cp.points_for(uniq[cid]["curves"][0], curves)[0]
            s, k0, k1 = original_and_compressed(pts, n_ctrl)
            for corner in c["corners"]:
                idx = [i for i in range(1, len(s) - 1)
                       if corner["from_m"] <= s[i] <= corner["to_m"]]
                if len(idx) < 2:
                    continue
                a = statistics.median(abs(k0[i]) for i in idx)
                b = statistics.median(abs(k1[i]) for i in idx)
                if a <= 1e-4:
                    continue
                radius_rel.append(abs(b - a) / a)
                radius_orig.append(1.0 / a)
                radius_new.append(1.0 / b)
                n_corners += 1
        rm = summarize(k_rmses)
        ce = summarize(k_corrs)
        rr = summarize(radius_rel)
        print(f"n_ctrl={n_ctrl}: 曲率RMSE 中位={rm[0]:.5f} p90={rm[1]:.5f} max={rm[2]:.5f} | "
              f"曲率相关 中位={ce[0]:.4f} p90={ce[1]:.4f} max={ce[2]:.4f} | "
              f"|k|>0.002 比值中位={statistics.median(k_ratios):.3f}")
        print(f"  官方弯道 {n_corners} 段: 半径相对误差 中位={100*rr[0]:.2f}% "
              f"p90={100*rr[1]:.2f}% max={100*rr[2]:.2f}% | "
              f"半径中位 {statistics.median(radius_orig):.1f} -> {statistics.median(radius_new):.1f} m")


if __name__ == "__main__":
    main()
