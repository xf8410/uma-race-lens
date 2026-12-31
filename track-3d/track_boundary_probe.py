"""中心线校正后的赛道横向分位边界验证。

P2 的 Bundle Adjustment 会把多马观测里的中心线偏置拉回真值；本脚本验证这件事
是否真的改善后续的 5% / 95% 横向边界（赛道宽度）估计。

流程：
1. 用东京 2400 真值曲线生成 24 匹马、带中心线偏置、噪声和离群点的观测；
2. 直接以偏置中心线算 lane，拟合 q05/q95 边界（naive）；
3. 用分层 lane 样条 + 零均值规范 + Huber 的 Bundle Adjustment 修正中心线，
   再拟合 q05/q95 边界（BA）；
4. 与生成分布的解析蒙特卡洛真值分位曲线比较。
"""
import argparse
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay_lane_probe as rlp
import track_bundle_probe as tb

TOKYO = tb.TOKYO


def lane_observations(s_obs, L, n_ctrl, bx, bz, obs):
    """把观测点投影到给定中心线的法向上，得到 lane 观测值。"""
    B = rlp.design_matrix(s_obs, L, n_ctrl)
    dB = tb.eval_derivative(s_obs, L, n_ctrl, eps=1.0)
    cx = rlp.predict(B, bx)
    cz = rlp.predict(B, bz)
    dx = [sum(dB[i][j] * bx[j] for j in range(n_ctrl)) for i in range(len(obs))]
    dz = [sum(dB[i][j] * bz[j] for j in range(n_ctrl)) for i in range(len(obs))]
    nrm = [math.hypot(dx[i], dz[i]) or 1.0 for i in range(len(obs))]
    nx = [-dz[i] / nrm[i] for i in range(len(obs))]
    nz = [dx[i] / nrm[i] for i in range(len(obs))]
    return [(obs[i][1] - cx[i]) * nx[i] + (obs[i][2] - cz[i]) * nz[i]
            for i in range(len(obs))]


def true_quantile_curves(grid, L, taus=(0.05, 0.95), n_draw=6000, seed=99):
    """按合成生成器（base/amp/phase 分布）做蒙特卡洛真值分位。"""
    rng = random.Random(seed)
    out = {tau: [] for tau in taus}
    for sv in grid:
        vals = []
        for _ in range(n_draw):
            base = rng.uniform(-2.2, 2.2)
            amp = rng.uniform(0.5, 1.2)
            ph = rng.uniform(0, 2 * math.pi)
            ph2 = rng.uniform(0, 2 * math.pi)
            lane = (base + amp * math.sin(2 * math.pi * sv / L + ph)
                    + 0.25 * math.sin(6 * math.pi * sv / L + ph2))
            vals.append(min(3.4, max(-3.4, lane)))
        vals.sort()
        for tau in taus:
            out[tau].append(vals[int(tau * (len(vals) - 1))])
    return out


def fit_quantile_curve(s_obs, L, y, tau, grid, n_ctrl=12, lam=20.0):
    B = rlp.design_matrix(s_obs, L, n_ctrl)
    beta = rlp.fit_quantile(B, y, tau, lam=lam)
    Bg = rlp.design_matrix(grid, L, n_ctrl)
    return rlp.predict(Bg, beta)


def rmse(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)) / len(a))


def evaluate_seed(seed, true_curves, grid, n_horses=24):
    s, L, n_ctrl, bx_true, bz_true, tx, tz, bx0, bz0, obs = tb.build_data(
        seed=seed, n_horses=n_horses
    )
    s_obs = [r[0] for r in obs]
    res = tb.run_hierarchical_bundle(s_obs, L, n_ctrl, bx0, bz0, obs,
                                     robust=True, use_gauge=True)
    out = {"seed": seed}
    for label, bx, bz in [
        ("naive", bx0, bz0),
        ("ba", res["bx"], res["bz"]),
    ]:
        y = lane_observations(s_obs, L, n_ctrl, bx, bz, obs)
        curves = {}
        for tau in (0.05, 0.95):
            curves[tau] = fit_quantile_curve(s_obs, L, y, tau, grid)
            out[f"{label}_q{int(tau*100):02d}"] = rmse(curves[tau], true_curves[tau])
        width_fit = [curves[0.95][i] - curves[0.05][i] for i in range(len(grid))]
        width_true = [true_curves[0.95][i] - true_curves[0.05][i]
                      for i in range(len(grid))]
        out[f"{label}_width"] = rmse(width_fit, width_true)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="20261230,20261231,20270101,20270102,20270103")
    args = ap.parse_args()
    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    _, L, *_ = tb.build_data(seed=seeds[0])
    grid = [L * i / 60 for i in range(61)]
    true_curves = true_quantile_curves(grid, L)
    rows = [evaluate_seed(seed, true_curves, grid) for seed in seeds]
    for r in rows:
        print(f"seed={r['seed']} naive q05/q95/width="
              f"{r['naive_q05']:.3f}/{r['naive_q95']:.3f}/{r['naive_width']:.3f} m  "
              f"BA q05/q95/width="
              f"{r['ba_q05']:.3f}/{r['ba_q95']:.3f}/{r['ba_width']:.3f} m")
    if len(rows) > 1:
        print("--- 多种子中位数汇总 ---")
        for key in ["naive_q05", "naive_q95", "naive_width",
                    "ba_q05", "ba_q95", "ba_width"]:
            vals = [r[key] for r in rows]
            print(f"{key}: 中位={statistics.median(vals):.3f} "
                  f"范围={min(vals):.3f}–{max(vals):.3f}")
    print("横向边界 RMSE（越低越好；真值为生成分布蒙特卡洛分位）")


if __name__ == "__main__":
    main()
