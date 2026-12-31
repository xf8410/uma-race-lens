"""赛道中心线 B 样条 Bundle Adjustment 合成验证。

在真实回放缺失时，用东京 2400 真值曲线生成多马、带横向偏移、噪声和离群点的
合成观测，验证“中心线控制点 + 每匹马平滑横向样条”的交替最小二乘能否把带偏置的
初始中心线拉回真值。

与最初的逐点自由 lane 版本相比，这里给每匹马的 lane 加了低阶样条约束，并用
“全马横向均值 = 0”的规范条件消除中心线/横向偏移之间的不可辨识性；同时用 Huber
权重抵抗离群点。
"""
import argparse
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import algorithms_probe as ap
import calculus_probe as cp
import replay_lane_probe as rlp

TOKYO = "an_pos_race10006_00_2400_00_0_0"


def eval_curve(B, bx, bz):
    return (rlp.predict(B, bx), rlp.predict(B, bz))


def eval_derivative(s_values, L, n_ctrl, degree=3, eps=1.0):
    Bp = rlp.design_matrix([min(s + eps, L) for s in s_values], L, n_ctrl, degree)
    Bm = rlp.design_matrix([max(s - eps, 0.0) for s in s_values], L, n_ctrl, degree)
    return [[(Bp[i][j] - Bm[i][j]) / (2.0 * eps) for j in range(n_ctrl)]
            for i in range(len(s_values))]


def wls_spline_2d(B, x, z, w, lam, n_ctrl):
    p = n_ctrl
    D = rlp.second_diff_penalty(p)
    A = [[0.0] * p for _ in range(p)]
    rx = [0.0] * p
    rz = [0.0] * p
    for i, bi in enumerate(B):
        wi = w[i]
        for a in range(p):
            if bi[a] == 0.0:
                continue
            rx[a] += wi * bi[a] * x[i]
            rz[a] += wi * bi[a] * z[i]
            for b in range(p):
                A[a][b] += wi * bi[a] * bi[b]
    for row in D:
        for a in range(p):
            if row[a] == 0.0:
                continue
            for b in range(p):
                A[a][b] += lam * row[a] * row[b]
    bx = rlp.solve_linear(A, rx)
    bz = rlp.solve_linear(A, rz)
    return bx, bz


def rmse_aligned(px, pz, tx, tz):
    # 去掉整体平移规范自由度
    dx = statistics.mean(tx[i] - px[i] for i in range(len(px)))
    dz = statistics.mean(tz[i] - pz[i] for i in range(len(pz)))
    return math.sqrt(sum((px[i] + dx - tx[i]) ** 2 + (pz[i] + dz - tz[i]) ** 2
                         for i in range(len(px))) / len(px))


def build_data(seed=20261230, n_horses=24, outlier_rate=0.05, n_per_horse=80):
    curves = cp.load_curves()
    pts, _ = cp.points_for(TOKYO, curves)
    s, ps = ap.resample_points(pts, 256)
    L = s[-1]
    n_ctrl = 48
    B = rlp.design_matrix(s, L, n_ctrl)
    # 用 48 控制点样条作为“真值曲线”（相对原始点误差约 0.08 m）
    bx_true, bz_true = wls_spline_2d(
        B, [p[0] for p in ps], [p[2] for p in ps],
        [1.0] * len(s), 1e-6, n_ctrl
    )
    tx, tz = eval_curve(B, bx_true, bz_true)
    # 真值法向
    dB = eval_derivative(s, L, n_ctrl, eps=1.0)
    txp = [sum(dB[i][j] * bx_true[j] for j in range(n_ctrl)) for i in range(len(s))]
    tzp = [sum(dB[i][j] * bz_true[j] for j in range(n_ctrl)) for i in range(len(s))]
    norm = [math.hypot(txp[i], tzp[i]) or 1.0 for i in range(len(s))]
    nx = [-tzp[i] / norm[i] for i in range(len(s))]
    nz = [txp[i] / norm[i] for i in range(len(s))]

    # 初始中心线：真值 + 低频偏置（模拟 an_pos 有系统误差、需要多马观测修正）
    bx0 = list(bx_true)
    bz0 = list(bz_true)
    for j in range(n_ctrl):
        th = 2 * math.pi * j / n_ctrl
        bx0[j] += 1.4 * math.sin(th) + 0.8 * math.cos(2 * th)
        bz0[j] += 1.2 * math.cos(th) + 0.7 * math.sin(2 * th)

    rng = random.Random(seed)
    obs = []
    # 只取中间区段，避开端点差分边界
    candidates = list(range(2, len(s) - 2))
    for hi in range(n_horses):
        base = rng.uniform(-2.2, 2.2)
        amp = rng.uniform(0.5, 1.2)
        ph = rng.uniform(0, 2 * math.pi)
        ph2 = rng.uniform(0, 2 * math.pi)
        for idx in rng.sample(candidates, n_per_horse):
            lane = (base + amp * math.sin(2 * math.pi * s[idx] / L + ph)
                    + 0.25 * math.sin(6 * math.pi * s[idx] / L + ph2))
            lane = min(3.4, max(-3.4, lane))
            noise_x = rng.gauss(0.0, 0.25)
            noise_z = rng.gauss(0.0, 0.25)
            ox, oz = 0.0, 0.0
            is_outlier = rng.random() < outlier_rate  # 默认 5% 离群点
            if is_outlier:
                ang = rng.uniform(0, 2 * math.pi)
                mag = rng.uniform(6.0, 10.0)
                ox, oz = mag * math.cos(ang), mag * math.sin(ang)
            px = tx[idx] + lane * nx[idx] + noise_x + ox
            pz = tz[idx] + lane * nz[idx] + noise_z + oz
            obs.append((s[idx], px, pz, lane, hi, is_outlier))
    # 按 s 排序不是必须，但便于调试
    obs.sort(key=lambda r: r[0])
    return s, L, n_ctrl, bx_true, bz_true, tx, tz, bx0, bz0, obs


def fit_lane_robust(s_vals, y_vals, L, n_ctrl=6, lam=1e-3, robust=True,
                    max_iter=8, base_weights=None):
    """单匹马 lane(s) 的低阶样条拟合，Huber IRLS。"""
    B = rlp.design_matrix(s_vals, L, n_ctrl)
    D = rlp.second_diff_penalty(n_ctrl)
    base_w = list(base_weights) if base_weights is not None else [1.0] * len(y_vals)
    w = list(base_w)
    beta = rlp.wls_penalized(B, y_vals, w, lam, D)
    scale = 0.25
    for _ in range(max_iter if robust else 1):
        res = [y_vals[i] - sum(B[i][j] * beta[j] for j in range(n_ctrl))
               for i in range(len(y_vals))]
        scale = 1.4826 * statistics.median([abs(r) for r in res])
        scale = max(scale, 0.05)
        if robust:
            delta = max(0.30, 2.0 * scale)
            w = [base_w[i] * (1.0 if abs(res[i]) <= delta else delta / abs(res[i]))
                 for i in range(len(res))]
        else:
            w = list(base_w)
        beta = rlp.wls_penalized(B, y_vals, w, lam, D)
    pred = rlp.predict(B, beta)
    res = [y_vals[i] - pred[i] for i in range(len(y_vals))]
    return beta, pred, w, scale, res


def shift_centerline_by_mean_lane(bx, bz, lane_betas, horse_ids, L, n_ctrl,
                                  n_lane_ctrl=6, n_grid=192, lam=1e-3):
    """规范条件：把全马横向均值吸收回中心线，使平均 lane≈0。"""
    grid = [L * i / (n_grid - 1) for i in range(n_grid)]
    Bg = rlp.design_matrix(grid, L, n_ctrl)
    dBg = eval_derivative(grid, L, n_ctrl, eps=1.0)
    cx = rlp.predict(Bg, bx)
    cz = rlp.predict(Bg, bz)
    dx = [sum(dBg[i][j] * bx[j] for j in range(n_ctrl)) for i in range(n_grid)]
    dz = [sum(dBg[i][j] * bz[j] for j in range(n_ctrl)) for i in range(n_grid)]
    nrm = [math.hypot(dx[i], dz[i]) or 1.0 for i in range(n_grid)]
    nx = [-dz[i] / nrm[i] for i in range(n_grid)]
    nz = [dx[i] / nrm[i] for i in range(n_grid)]

    Bl = rlp.design_matrix(grid, L, n_lane_ctrl)
    mean_lane = []
    for g in range(n_grid):
        vals = []
        for hid in horse_ids:
            beta = lane_betas[hid]
            vals.append(sum(Bl[g][j] * beta[j] for j in range(n_lane_ctrl)))
        mean_lane.append(sum(vals) / len(vals))

    # 目标位移场 = mean_lane(s) * n(s)，用同样的中心线样条最小二乘吸收
    tx = [mean_lane[i] * nx[i] for i in range(n_grid)]
    tz = [mean_lane[i] * nz[i] for i in range(n_grid)]
    dbx, dbz = wls_spline_2d(Bg, tx, tz, [1.0] * n_grid, lam, n_ctrl)
    return ([bx[j] + dbx[j] for j in range(n_ctrl)],
            [bz[j] + dbz[j] for j in range(n_ctrl)],
            statistics.mean(mean_lane))


def run_free_lane_bundle(s, L, n_ctrl, bx0, bz0, obs, robust=True, n_iter=10):
    """最初的逐点自由 lane 基线：没有跨点平滑，也没有零均值规范。"""
    B = rlp.design_matrix([r[0] for r in obs], L, n_ctrl)
    dB = eval_derivative([r[0] for r in obs], L, n_ctrl, eps=1.0)
    bx, bz = list(bx0), list(bz0)
    for _ in range(n_iter):
        cx = [sum(B[i][j] * bx[j] for j in range(n_ctrl)) for i in range(len(obs))]
        cz = [sum(B[i][j] * bz[j] for j in range(n_ctrl)) for i in range(len(obs))]
        dx = [sum(dB[i][j] * bx[j] for j in range(n_ctrl)) for i in range(len(obs))]
        dz = [sum(dB[i][j] * bz[j] for j in range(n_ctrl)) for i in range(len(obs))]
        nrm = [math.hypot(dx[i], dz[i]) or 1.0 for i in range(len(obs))]
        nx = [-dz[i] / nrm[i] for i in range(len(obs))]
        nz = [dx[i] / nrm[i] for i in range(len(obs))]
        lanes = []
        residual = []
        for i, r in enumerate(obs):
            px, pz = r[1], r[2]
            lane = (px - cx[i]) * nx[i] + (pz - cz[i]) * nz[i]
            lane = min(4.0, max(-4.0, lane))  # 横向轨道宽度上限
            lanes.append(lane)
            rx = px - cx[i] - lane * nx[i]
            rz = pz - cz[i] - lane * nz[i]
            residual.append(math.hypot(rx, rz))
        if robust:
            delta = 0.8
            w = [1.0 if r <= delta else delta / r for r in residual]
        else:
            w = [1.0] * len(residual)
        tx = [obs[i][1] - lanes[i] * nx[i] for i in range(len(obs))]
        tz = [obs[i][2] - lanes[i] * nz[i] for i in range(len(obs))]
        bx, bz = wls_spline_2d(B, tx, tz, w, lam=0.02, n_ctrl=n_ctrl)
    return bx, bz


def run_hierarchical_bundle(s_obs, L, n_ctrl, bx0, bz0, obs, n_lane_ctrl=6,
                            robust=True, n_iter=12, use_gauge=True):
    """中心线样条 + 每匹马低阶 lane 样条的交替最小二乘。"""
    bx, bz = list(bx0), list(bz0)
    horse_ids = sorted(set(r[4] for r in obs))
    lane_betas = {}
    all_weights = [1.0] * len(obs)
    final_scale = {}
    final_resid = [0.0] * len(obs)
    for it in range(n_iter):
        Bc = rlp.design_matrix(s_obs, L, n_ctrl)
        dBc = eval_derivative(s_obs, L, n_ctrl, eps=1.0)
        cx = rlp.predict(Bc, bx)
        cz = rlp.predict(Bc, bz)
        dx = [sum(dBc[i][j] * bx[j] for j in range(n_ctrl)) for i in range(len(obs))]
        dz = [sum(dBc[i][j] * bz[j] for j in range(n_ctrl)) for i in range(len(obs))]
        nrm = [math.hypot(dx[i], dz[i]) or 1.0 for i in range(len(obs))]
        nx = [-dz[i] / nrm[i] for i in range(len(obs))]
        nz = [dx[i] / nrm[i] for i in range(len(obs))]
        y_lane = [(obs[i][1] - cx[i]) * nx[i] + (obs[i][2] - cz[i]) * nz[i]
                  for i in range(len(obs))]

        lane_betas = {}
        lane_pred = [0.0] * len(obs)
        all_weights = [1.0] * len(obs)
        final_scale = {}
        for hid in horse_ids:
            idxs = [i for i, r in enumerate(obs) if r[4] == hid]
            beta, pred, w, scale, res = fit_lane_robust(
                [s_obs[i] for i in idxs], [y_lane[i] for i in idxs], L,
                n_ctrl=n_lane_ctrl, lam=1e-3, robust=robust
            )
            lane_betas[hid] = beta
            final_scale[hid] = scale
            for k, i in enumerate(idxs):
                lane_pred[i] = pred[k]
                all_weights[i] = w[k]
                final_resid[i] = res[k]

        tx = [obs[i][1] - lane_pred[i] * nx[i] for i in range(len(obs))]
        tz = [obs[i][2] - lane_pred[i] * nz[i] for i in range(len(obs))]
        bx, bz = wls_spline_2d(Bc, tx, tz, all_weights, lam=0.02, n_ctrl=n_ctrl)

    # 最后一轮 lane 拟合：以收敛后的中心线为基准
    Bc = rlp.design_matrix(s_obs, L, n_ctrl)
    dBc = eval_derivative(s_obs, L, n_ctrl, eps=1.0)
    cx = rlp.predict(Bc, bx)
    cz = rlp.predict(Bc, bz)
    dx = [sum(dBc[i][j] * bx[j] for j in range(n_ctrl)) for i in range(len(obs))]
    dz = [sum(dBc[i][j] * bz[j] for j in range(n_ctrl)) for i in range(len(obs))]
    nrm = [math.hypot(dx[i], dz[i]) or 1.0 for i in range(len(obs))]
    nx = [-dz[i] / nrm[i] for i in range(len(obs))]
    nz = [dx[i] / nrm[i] for i in range(len(obs))]
    y_lane = [(obs[i][1] - cx[i]) * nx[i] + (obs[i][2] - cz[i]) * nz[i]
              for i in range(len(obs))]

    lane_true = [obs[i][3] for i in range(len(obs))]
    final_lane = [0.0] * len(obs)
    final_w = [1.0] * len(obs)
    outlier_pred = [False] * len(obs)
    scale_by_horse = {}
    for hid in horse_ids:
        idxs = [i for i, r in enumerate(obs) if r[4] == hid]
        beta, pred, w, scale, res = fit_lane_robust(
            [s_obs[i] for i in idxs], [y_lane[i] for i in idxs], L,
            n_ctrl=n_lane_ctrl, lam=1e-3, robust=robust
        )
        lane_betas[hid] = beta
        scale_by_horse[hid] = scale
        for k, i in enumerate(idxs):
            final_lane[i] = pred[k]
            final_w[i] = w[k]
            # 稳健阈值：残差超过 max(1.0, 4σ) 视为离群
            outlier_pred[i] = abs(res[k]) > max(1.0, 4.0 * scale)

    if use_gauge:
        # 收敛后再做规范固定：平均 lane 吸收回中心线；横向偏移同步减去同一曲线。
        Bl_obs = rlp.design_matrix(s_obs, L, n_lane_ctrl)
        mean_pred = []
        for i in range(len(obs)):
            vals = [sum(Bl_obs[i][j] * lane_betas[hid][j]
                        for j in range(n_lane_ctrl)) for hid in horse_ids]
            mean_pred.append(sum(vals) / len(vals))
        bx, bz, mean_shift = shift_centerline_by_mean_lane(
            bx, bz, lane_betas, horse_ids, L, n_ctrl, n_lane_ctrl
        )
        final_lane = [final_lane[i] - mean_pred[i] for i in range(len(obs))]

    return {
        "bx": bx, "bz": bz, "lane": final_lane, "lane_true": lane_true,
        "weights": final_w, "outlier_pred": outlier_pred,
        "scale_by_horse": scale_by_horse, "lane_betas": lane_betas,
    }


def outlier_metrics(true_flags, pred_flags):
    tp = sum(1 for a, b in zip(true_flags, pred_flags) if a and b)
    fp = sum(1 for a, b in zip(true_flags, pred_flags) if not a and b)
    fn = sum(1 for a, b in zip(true_flags, pred_flags) if a and not b)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return tp, fp, fn, precision, recall


def evaluate_seed(seed, n_horses=24):
    s, L, n_ctrl, bx_true, bz_true, tx, tz, bx0, bz0, obs = build_data(
        seed=seed, n_horses=n_horses
    )
    B = rlp.design_matrix(s, L, n_ctrl)
    s_obs = [r[0] for r in obs]
    n_outlier = sum(1 for r in obs if r[5])
    x0, z0 = eval_curve(B, bx0, bz0)
    base_rmse = rmse_aligned(x0, z0, tx, tz)

    bx_ls, bz_ls = run_free_lane_bundle(s, L, n_ctrl, bx0, bz0, obs, robust=False)
    xls, zls = eval_curve(B, bx_ls, bz_ls)
    ls_rmse = rmse_aligned(xls, zls, tx, tz)

    bx_h, bz_h = run_free_lane_bundle(s, L, n_ctrl, bx0, bz0, obs, robust=True)
    xh, zh = eval_curve(B, bx_h, bz_h)
    h_rmse = rmse_aligned(xh, zh, tx, tz)

    res_nr = run_hierarchical_bundle(s_obs, L, n_ctrl, bx0, bz0, obs,
                                     robust=False, use_gauge=True)
    xnr, znr = eval_curve(B, res_nr["bx"], res_nr["bz"])
    hier_nr_rmse = rmse_aligned(xnr, znr, tx, tz)

    res_r = run_hierarchical_bundle(s_obs, L, n_ctrl, bx0, bz0, obs,
                                    robust=True, use_gauge=True)
    xr, zr = eval_curve(B, res_r["bx"], res_r["bz"])
    hier_r_rmse = rmse_aligned(xr, zr, tx, tz)

    res_ng = run_hierarchical_bundle(s_obs, L, n_ctrl, bx0, bz0, obs,
                                     robust=True, use_gauge=False)
    xng, zng = eval_curve(B, res_ng["bx"], res_ng["bz"])
    hier_ng_rmse = rmse_aligned(xng, zng, tx, tz)

    true_flags = [r[5] for r in obs]
    pred_flags = res_r["outlier_pred"]
    tp, fp, fn, precision, recall = outlier_metrics(true_flags, pred_flags)
    lane_rmse = math.sqrt(sum((a - b) ** 2 for a, b in
                              zip(res_r["lane"], res_r["lane_true"])) / len(obs))
    lane_rmse_nr = math.sqrt(sum((a - r[3]) ** 2 for a, r in
                                 zip(res_nr["lane"], obs)) / len(obs))
    return {
        "seed": seed, "n_obs": len(obs), "n_outlier": n_outlier,
        "base": base_rmse, "free_ls": ls_rmse, "free_h": h_rmse,
        "hier_nr": hier_nr_rmse, "hier_r": hier_r_rmse, "hier_ng": hier_ng_rmse,
        "lane_r": lane_rmse, "lane_nr": lane_rmse_nr,
        "precision": precision, "recall": recall,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="20261230",
                    help="逗号分隔的随机种子；多于一个时额外输出中位汇总")
    args = ap.parse_args()
    seeds = [int(x) for x in args.seeds.split(",") if x.strip()]
    rows = [evaluate_seed(seed) for seed in seeds]
    for r in rows:
        print(f"seed={r['seed']} 观测={r['n_obs']} 离群={r['n_outlier']} "
              f"初始={r['base']:.3f} 自由LS={r['free_ls']:.3f} 自由Huber={r['free_h']:.3f} "
              f"分层LS={r['hier_nr']:.3f} 分层Huber={r['hier_r']:.3f} "
              f"无规范={r['hier_ng']:.3f} laneRMSE={r['lane_r']:.3f} "
              f"离群P/R={r['precision']:.3f}/{r['recall']:.3f}")
    if len(rows) > 1:
        print("--- 多种子中位数汇总 ---")
        for key in ["base", "free_ls", "free_h", "hier_nr", "hier_r",
                    "hier_ng", "lane_r", "precision", "recall"]:
            vals = [r[key] for r in rows]
            print(f"{key}: 中位={statistics.median(vals):.3f} "
                  f"范围={min(vals):.3f}–{max(vals):.3f}")
    print("合成 Bundle Adjustment（东京2400 真值曲线 + 24 马观测）")


if __name__ == "__main__":
    main()
