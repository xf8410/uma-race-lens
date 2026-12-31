"""P8：64 控制点三维 B 样条的曲线高度/坡度验证。

两部分：
A. 压缩保真：每条唯一赛道按三维弧长等弧长重采样 256 点，偶点拟合 (x, y, z)
   的三次 clamped B 样条，奇点留出测试；统计水平/高度/三维 RMSE。
B. 高度坡度核查：用 64 控制点 3D 样条重新求值高度 y，在官方 slope-table 的
   231 个坡段内部（去掉首尾各 20% 过渡）计算几何坡度，与官方机制坡度
   slope_percent_candidate（已带方向符号）比较：方向一致率、回归斜率、
   Pearson 相关、逐坡级比例。同时对照原始 y 折线的同口径坡度，分离
   “压缩误差”与“3D 高度≠机制坡度”的差异。

不依赖第三方包。输入：
  track-3d/curves.json.gz
  track-3d/mapping.json
  track_model/data/course-official/slope-table.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import algorithms_probe as ap
import calculus_probe as cp
import replay_lane_probe as rlp

MAPPING = HERE / "mapping.json"
SLOPE_TABLE = ROOT / "track_model" / "data" / "course-official" / "slope-table.json"
DIST_RE = re.compile(r"_(\d{4})_")


def fit_spline_3d(B, xs, ys, zs, lam=1e-6, n_ctrl=64):
    """同一设计矩阵/惩罚下同时拟合 x,y,z 三条标量样条。"""
    p = n_ctrl
    D = rlp.second_diff_penalty(p)
    A = [[0.0] * p for _ in range(p)]
    rx = [0.0] * p
    ry = [0.0] * p
    rz = [0.0] * p
    for i, bi in enumerate(B):
        for a in range(p):
            if bi[a] == 0.0:
                continue
            rx[a] += bi[a] * xs[i]
            ry[a] += bi[a] * ys[i]
            rz[a] += bi[a] * zs[i]
            for b in range(p):
                A[a][b] += bi[a] * bi[b]
    for row in D:
        for a in range(p):
            if row[a] == 0.0:
                continue
            for b in range(p):
                A[a][b] += lam * row[a] * row[b]
    return (rlp.solve_linear(A, rx),
            rlp.solve_linear(A, ry),
            rlp.solve_linear(A, rz))


def summarize(vals):
    vals = sorted(vals)
    if not vals:
        return (float("nan"),) * 3
    def q(p):
        return vals[int(p * (len(vals) - 1))]
    return statistics.median(vals), q(0.9), vals[-1]


def sign_agree(pairs):
    return sum(1 for o, e in pairs if o * e > 0)


def fit_all(points, n_ctrl):
    """按三维弧长重采样 256 点并拟合 3D B 样条；返回 s,h,L,coeffs,留出误差。"""
    s, hp = ap.resample_points(points, 256)
    L = s[-1]
    tr = list(range(0, 256, 2))
    te = list(range(1, 256, 2))
    Bt = rlp.design_matrix([s[i] for i in tr], L, n_ctrl)
    bxf, byf, bzf = fit_spline_3d(
        Bt, [hp[i][0] for i in tr], [hp[i][1] for i in tr], [hp[i][2] for i in tr],
        1e-6, n_ctrl)
    Be = rlp.design_matrix([s[i] for i in te], L, n_ctrl)
    px = rlp.predict(Be, bxf)
    py = rlp.predict(Be, byf)
    pz = rlp.predict(Be, bzf)
    eh = []
    ey = []
    e3 = []
    for k, i in enumerate(te):
        dx = px[k] - hp[i][0]
        dy = py[k] - hp[i][1]
        dz = pz[k] - hp[i][2]
        eh.append(math.hypot(dx, dz))
        ey.append(abs(dy))
        e3.append(math.sqrt(dx * dx + dy * dy + dz * dz))
    # 全部 256 点重新拟合，供坡度求值
    B = rlp.design_matrix(s, L, n_ctrl)
    bx, by, bz = fit_spline_3d(
        B, [p[0] for p in hp], [p[1] for p in hp], [p[2] for p in hp],
        1e-6, n_ctrl)
    return {
        "s": s, "L": L, "hp": hp, "bx": bx, "by": by, "bz": bz,
        "h_rmse": statistics.mean(eh) if False else math.sqrt(sum(e * e for e in eh) / len(eh)),
        "y_rmse": math.sqrt(sum(e * e for e in ey) / len(ey)),
        "r3_rmse": math.sqrt(sum(e * e for e in e3) / len(e3)),
    }


def raw_y_at_distance(points, D, d):
    """原始 126 点曲线按均匀距离参数线性插值高度。"""
    n = len(points)
    if n == 1:
        return points[0][1]
    x = min(n - 1.0, max(0.0, d / D * (n - 1)))
    lo = int(math.floor(x))
    hi = min(n - 1, lo + 1)
    t = x - lo
    return points[lo][1] * (1.0 - t) + points[hi][1] * t


def bs_y_at_distance(fit, D, d):
    """3D 样条按同一归一化里程分数求高度；弧长参数映射 s = L*d/D。"""
    if d <= 0.0:
        u = 0.0
    elif d >= D:
        u = 1.0
    else:
        u = d / D
    B = rlp.design_matrix([fit["L"] * u], fit["L"], len(fit["by"]))
    return rlp.predict(B, fit["by"])[0]


def regress(pairs):
    n = len(pairs)
    sx = sum(o for o, e in pairs)
    sy = sum(e for o, e in pairs)
    sxx = sum(o * o for o, e in pairs)
    sxy = sum(o * e for o, e in pairs)
    syy = sum(e * e for o, e in pairs)
    den = n * sxx - sx * sx
    k = (n * sxy - sx * sy) / den if den else float("nan")
    b = (sy - k * sx) / n
    denr = (n * sxx - sx * sx) * (n * syy - sy * sy)
    r = (n * sxy - sx * sy) / math.sqrt(denr) if denr > 0 else float("nan")
    return k, b, r


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--n-list", default="32,48,64")
    ap_.add_argument("--n-ctrl", type=int, default=64)
    ap_.add_argument("--inset", type=float, default=0.2,
                     help="每段首尾各去掉该比例，默认 20%%（只取中间 60%% 估坡度）")
    args = ap_.parse_args()
    n_list = [int(x) for x in args.n_list.split(",") if x.strip()]

    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    by_id = {m["course_id"]: m for m in mapping}
    slope_rows = json.load(open(SLOPE_TABLE, encoding="utf-8"))["rows"]
    seg = defaultdict(list)
    for r in slope_rows:
        seg[r["course_id"]].append(r)

    uniq = [m for m in mapping if m.get("status") == "unique"]
    print(f"唯一赛道 {len(uniq)} 条；官方坡段表 {len(slope_rows)} 段 / {len(seg)} 条赛道")

    # ---------- A. 3D B 样条压缩保真 ----------
    print("\nA. 3D B 样条压缩保真（256 点，偶点拟合/奇点测试）")
    print("n_ctrl | 水平 RMSE 中位/p90/max | 高度 RMSE 中位/p90/max | 3D RMSE 中位/p90/max")
    for n in n_list:
        hs, ys, rs = [], [], []
        for m in uniq:
            if not m.get("curves"):
                continue
            pts = cp.points_for(m["curves"][0], curves)[0]
            fit = fit_all(pts, n)
            hs.append(fit["h_rmse"])
            ys.append(fit["y_rmse"])
            rs.append(fit["r3_rmse"])
        h = summarize(hs)
        y = summarize(ys)
        r = summarize(rs)
        print(f"{n:>6} | {h[0]:.4f} / {h[1]:.4f} / {h[2]:.4f} | "
              f"{y[0]:.4f} / {y[1]:.4f} / {y[2]:.4f} | "
              f"{r[0]:.4f} / {r[1]:.4f} / {r[2]:.4f}")

    # ---------- B. 高度坡度与官坡核查 ----------
    pairs_bs = []       # (official_signed, bs_observed)
    pairs_raw = []      # (official_signed, raw_observed)
    by_slope = defaultdict(list)
    by_course = []
    skipped = []
    slope_diff = []     # |bs - raw| 百分点
    for cid in sorted(seg):
        m = by_id.get(cid)
        if not m or not m.get("curves"):
            skipped.append((cid, "no_curve"))
            continue
        name = m["curves"][0]
        pts = curves["step8"].get(name)
        if pts is None:
            skipped.append((cid, "no_step8"))
            continue
        mm = DIST_RE.search(name)
        if not mm:
            skipped.append((cid, "no_distance_in_curve_name"))
            continue
        D = float(mm.group(1))
        fit = fit_all(pts, args.n_ctrl)
        offs, obs_bs, obs_raw = [], [], []
        for r in seg[cid]:
            a, b = float(r["from_m"]), float(r["to_m"])
            if b <= a:
                continue
            aa = a + args.inset * (b - a)
            bb = b - args.inset * (b - a)
            # 官方 slope_percent_candidate 已带方向符号：up 正、down 负
            off = float(r["slope_percent_candidate"])
            bdy = (bs_y_at_distance(fit, D, bb) - bs_y_at_distance(fit, D, aa))
            rdy = (raw_y_at_distance(pts, D, bb) - raw_y_at_distance(pts, D, aa))
            gb = bdy / (bb - aa) * 100.0
            gr = rdy / (bb - aa) * 100.0
            offs.append(off)
            obs_bs.append(gb)
            obs_raw.append(gr)
            pairs_bs.append((off, gb))
            pairs_raw.append((off, gr))
            slope_diff.append(abs(gb - gr))
            by_slope[off].append(gb / off if off else float("nan"))
        if offs:
            kbs = sum(o * e for o, e in zip(obs_bs, offs)) / sum(o * o for o in offs)
            krw = sum(o * e for o, e in zip(obs_raw, offs)) / sum(o * o for o in offs)
            by_course.append((cid, kbs, krw, sign_agree(list(zip(offs, obs_bs))),
                              len(offs), m.get("title_zh") or m.get("title", "")))

    n = len(pairs_bs)
    n_raw = len(pairs_raw)
    print(f"\nB. 64 控制点 3D 样条高度坡度 vs 官方机制坡度（段内 {int((1-2*args.inset)*100)}%）")
    print(f"可用赛道 {len(by_course)} / {len(seg)}；可用坡段 {n} / {len(slope_rows)}；"
          f"跳过 {len(skipped)} 条：{skipped}")
    if not n:
        return

    k_bs, b_bs, r_bs = regress(pairs_bs)
    k_rw, b_rw, r_rw = regress(pairs_raw)
    sa_bs = sign_agree(pairs_bs)
    sa_rw = sign_agree(pairs_raw)
    print(f"B-spline：方向一致 {sa_bs}/{n}（{100*sa_bs/n:.1f}%）；"
          f"回归 观测 = {k_bs:.4f} × 官方 + {b_bs:+.4f}；r = {r_bs:.4f}")
    print(f"原始 y  ：方向一致 {sa_rw}/{n_raw}（{100*sa_rw/n_raw:.1f}%）；"
          f"回归 观测 = {k_rw:.4f} × 官方 + {b_rw:+.4f}；r = {r_rw:.4f}")

    ratios = [gb / off for off, gb in pairs_bs if off]
    rs = sorted(ratios)
    def q(vals, p):
        return sorted(vals)[int(p * (len(vals) - 1))]
    print(f"逐段 观测/官方 比例：中位 {statistics.median(rs):.3f}，"
          f"p10 {q(rs,0.1):.3f}，p25 {q(rs,0.25):.3f}，"
          f"p75 {q(rs,0.75):.3f}，p90 {q(rs,0.9):.3f}，"
          f"min {rs[0]:.3f}，max {rs[-1]:.3f}")
    print(f"逐赛道回归斜率：中位 {statistics.median(x[1] for x in by_course):.3f}，"
          f"p10 {q([x[1] for x in by_course],0.1):.3f}，"
          f"p90 {q([x[1] for x in by_course],0.9):.3f}")
    print(f"3D 样条高度 vs 原始 y 的同口径坡度差（百分点）："
          f"中位 {statistics.median(slope_diff):.4f}，"
          f"p90 {q(slope_diff,0.9):.4f}，max {max(slope_diff):.4f}")

    print("按官方机制坡度分级（观测/官方 中位；n）：")
    for off in sorted(by_slope):
        vals = sorted(v for v in by_slope[off] if math.isfinite(v))
        print(f"  {off:+.1f}%  n={len(vals):>2}  中位={statistics.median(vals):.3f}  "
              f"p10={q(vals,0.1):.3f}  p90={q(vals,0.9):.3f}")

    worst = [x for x in by_course if x[3] < x[4]]
    print("方向不一致的赛道：")
    for x in worst:
        print(f"  {x[0]} {x[5]}: 一致 {x[3]}/{x[4]}，k_bs={x[1]:.3f}，k_raw={x[2]:.3f}")
    print("逐赛道斜率最高/最低 5 条：")
    for tag, arr in (("高", sorted(by_course, key=lambda x: x[1])[-5:]),
                     ("低", sorted(by_course, key=lambda x: x[1])[:5])):
        print(f"  {tag}: " + ", ".join(f"{x[0]}:{x[1]:.2f}" for x in arr))
    print("\n结论提示：")
    print("- 若 3D 样条高度 与 原始 y 的坡度差很小，说明 64 控制点压缩没有破坏高度信息。")
    print("- 若 观测 = k × 官方 的 k 接近 1 且方向一致率高，3D 高度可作几何坡度；"
          "若 k 明显小于 1 或分段离散，则 3D 高度只是视觉几何层，机制耐力/加减速仍须用官方坡段表。")


if __name__ == "__main__":
    main()
