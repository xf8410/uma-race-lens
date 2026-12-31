"""真实回放 / 轨迹的赛道横断面探针。

目标：
1. 读取回放解码输出（frames[].horses[]）或模拟器输出（samples[].horses[]）；
2. 用三次 B 样条 + 分位数回归（IRLS）拟合 lane(s) 的 5% / 50% / 95% 曲线；
3. 估计赛道横向边界与宽度，并做合成数据真值校验 / 留一马覆盖率校验。

当前仓库没有真实回放二进制，默认运行合成数据自测；拿到 decoder.py 输出后：
    python track-3d/replay_lane_probe.py --replay-json path/to/decoded.json
即可对真实回放跑同一套算法。
"""
import argparse
import json
import math
import random
import statistics


# ---------- 线性代数 ----------
def solve_linear(A, b):
    n = len(A)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise ValueError("singular matrix")
        if piv != col:
            M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if f == 0.0:
                continue
            for j in range(col, n + 1):
                M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


# ---------- 三次 B 样条基 ----------
def clamped_knots(n_ctrl, degree):
    n_internal = n_ctrl - degree - 1
    internal = [(i + 1) / (n_internal + 1) for i in range(n_internal)]
    return [0.0] * (degree + 1) + internal + [1.0] * (degree + 1)


def bspline_basis(x, knots, degree):
    x = min(max(x, 0.0), 1.0 - 1e-12)
    B = [1.0 if knots[i] <= x < knots[i + 1] else 0.0
         for i in range(len(knots) - 1)]
    for d in range(1, degree + 1):
        nxt = []
        for i in range(len(knots) - d - 1):
            den1 = knots[i + d] - knots[i]
            den2 = knots[i + d + 1] - knots[i + 1]
            a = (x - knots[i]) / den1 * B[i] if den1 > 0 else 0.0
            b = (knots[i + d + 1] - x) / den2 * B[i + 1] if den2 > 0 else 0.0
            nxt.append(a + b)
        B = nxt
    return B


def design_matrix(s_values, length, n_ctrl=12, degree=3):
    knots = clamped_knots(n_ctrl, degree)
    return [bspline_basis(s / length, knots, degree) for s in s_values]


def second_diff_penalty(p):
    D = []
    for i in range(p - 2):
        row = [0.0] * p
        row[i], row[i + 1], row[i + 2] = 1.0, -2.0, 1.0
        D.append(row)
    return D


def wls_penalized(B, y, w, lam, D):
    n, p = len(B), len(B[0])
    A = [[0.0] * p for _ in range(p)]
    rhs = [0.0] * p
    for i in range(n):
        wi = w[i]
        yi = y[i]
        bi = B[i]
        for a in range(p):
            if bi[a] == 0.0:
                continue
            rhs[a] += wi * bi[a] * yi
            for b in range(p):
                A[a][b] += wi * bi[a] * bi[b]
    for row in D:
        for a in range(p):
            if row[a] == 0.0:
                continue
            for b in range(p):
                A[a][b] += lam * row[a] * row[b]
    return solve_linear(A, rhs)


def fit_quantile(B, y, tau, lam=20.0, max_iter=40):
    p = len(B[0])
    D = second_diff_penalty(p)
    beta = wls_penalized(B, y, [1.0] * len(y), lam, D)
    for _ in range(max_iter):
        res = [y[i] - sum(B[i][j] * beta[j] for j in range(p))
               for i in range(len(y))]
        # 非对称最小二乘 IRLS 近似 quantile loss
        w = [(tau if r >= 0 else 1.0 - tau) / max(abs(r), 0.05)
             for r in res]
        new = wls_penalized(B, y, w, lam, D)
        diff = max(abs(new[j] - beta[j]) for j in range(p))
        beta = new
        if diff < 1e-8:
            break
    return beta


def predict(B, beta):
    return [sum(row[j] * beta[j] for j in range(len(beta))) for row in B]


# ---------- 数据读取 ----------
def load_trajectories(path):
    """返回 {horse_name: [(s, lane, speed)]}，兼容解码器与模拟器。"""
    data = json.load(open(path, encoding="utf-8"))
    out = {}
    if "frames" in data:  # replay/decoder.py 输出
        for fr in data["frames"]:
            for h in fr.get("horses", []):
                s = h.get("pos_m")
                lane = h.get("lane_inferred", h.get("lane_m_inferred"))
                speed = h.get("speed_mps_inferred")
                if s is None or lane is None or speed is None:
                    continue
                name = h.get("runner_index", h.get("name", "unknown"))
                out.setdefault(str(name), []).append((float(s), float(lane), float(speed)))
    elif "samples" in data:  # track_model/simulate.py 输出
        for sm in data["samples"]:
            for h in sm.get("horses", []):
                s, lane, speed = h.get("pos"), h.get("lane"), h.get("speed")
                if s is None or lane is None or speed is None:
                    continue
                out.setdefault(h.get("name", "unknown"), []).append((float(s), float(lane), float(speed)))
    else:
        raise ValueError("未识别的 JSON：需要 frames（解码器）或 samples（模拟器）")
    return {k: sorted(v) for k, v in out.items() if v}


# ---------- 合成真值数据 ----------
def synthetic_trajectories(n_horses=28, n_s=121, length=2400.0, seed=20261230):
    rng = random.Random(seed)
    rows = {}
    for hi in range(n_horses):
        phase = rng.uniform(0, 2 * math.pi)
        phase2 = rng.uniform(0, 2 * math.pi)
        pts = []
        for si in range(n_s):
            s = length * si / (n_s - 1)
            lane = (3.8 + 1.55 * math.sin(2 * math.pi * s / length + phase)
                    + 0.45 * math.sin(4 * math.pi * s / length + phase2)
                    + rng.gauss(0.0, 0.35))
            lane = min(7.4, max(0.2, lane))
            pts.append((s, lane, 18.0))
        rows[f"syn{hi:02d}"] = pts
    return rows


def synthetic_true_quantiles(s_values, tau, length=2400.0, n_draw=4000, seed=99):
    rng = random.Random(seed)
    out = []
    for s in s_values:
        vals = []
        for _ in range(n_draw):
            phase = rng.uniform(0, 2 * math.pi)
            phase2 = rng.uniform(0, 2 * math.pi)
            lane = (3.8 + 1.55 * math.sin(2 * math.pi * s / length + phase)
                    + 0.45 * math.sin(4 * math.pi * s / length + phase2)
                    + rng.gauss(0.0, 0.35))
            vals.append(min(7.4, max(0.2, lane)))
        vals.sort()
        out.append(vals[int(tau * (len(vals) - 1))])
    return out


def fit_lane_quantiles(rows, n_ctrl=12, lam=20.0):
    all_s, all_l, horse_ids = [], [], []
    for name, pts in rows.items():
        for s, lane, _ in pts:
            all_s.append(s)
            all_l.append(lane)
            horse_ids.append(name)
    length = max(all_s) if all_s else 1.0
    B = design_matrix(all_s, length, n_ctrl)
    betas = {}
    for tau in [0.05, 0.50, 0.95]:
        betas[tau] = fit_quantile(B, all_l, tau, lam=lam)
    return length, B, betas, all_s, all_l, horse_ids


def coverage(rows, length, betas, n_ctrl=12, exclude=None):
    s_vals, y_vals = [], []
    for name, pts in rows.items():
        if name == exclude:
            continue
        for s, lane, _ in pts:
            s_vals.append(s)
            y_vals.append(lane)
    if not s_vals:
        return None
    B = design_matrix(s_vals, length, n_ctrl)
    lo = predict(B, betas[0.05])
    hi = predict(B, betas[0.95])
    return sum(1 for y, a, b in zip(y_vals, lo, hi) if a <= y <= b) / len(y_vals)


def leave_one_horse_coverage(rows, length, n_ctrl=12, lam=20.0):
    names = list(rows)
    if len(names) < 4:
        return []
    rates = []
    for test in names[:12]:  # 限制数量，避免过慢
        train = {k: v for k, v in rows.items() if k != test}
        _, _, betas, _, _, _ = fit_lane_quantiles(train, n_ctrl, lam)
        c = coverage({test: rows[test]}, length, betas, n_ctrl)
        if c is not None:
            rates.append(c)
    return rates


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay-json", help="decoder.py 解码后的 JSON")
    ap.add_argument("--sim-json", help="simulate.py 的 JSON")
    ap.add_argument("--n-ctrl", type=int, default=12)
    ap.add_argument("--lam", type=float, default=20.0)
    args = ap.parse_args()

    rows = None
    source = None
    if args.replay_json:
        rows, source = load_trajectories(args.replay_json), args.replay_json
    elif args.sim_json:
        rows, source = load_trajectories(args.sim_json), args.sim_json
    else:
        rows, source = synthetic_trajectories(), "synthetic"

    length, B, betas, all_s, all_l, _ = fit_lane_quantiles(rows, args.n_ctrl, args.lam)
    lo, med, hi = (predict(B, betas[t]) for t in [0.05, 0.50, 0.95])
    widths = [b - a for a, b in zip(lo, hi)]
    in_cov = coverage(rows, length, betas, args.n_ctrl)

    print(f"数据来源: {source}")
    print(f"马匹数: {len(rows)}；样本数: {len(all_s)}；s 范围: 0–{length:.1f}")
    print(f"lane 范围: {min(all_l):.2f}–{max(all_l):.2f}")
    zero_frac = sum(1 for x in all_l if abs(x) < 1e-9) / len(all_l)
    print(f"lane≈0 占比: {100*zero_frac:.1f}%")
    print(f"拟合 5–95% 带宽中位: {statistics.median(widths):.2f} lane 单位")
    print(f"样本内 5–95% 覆盖率: {100*in_cov:.1f}%")
    if zero_frac > 0.5:
        print("警告: lane 大量为 0，分位数边界退化；这份数据只做字段冒烟测试，不能当横向边界验证。")

    if source == "synthetic":
        grid = [length * i / 60 for i in range(61)]
        Bg = design_matrix(grid, length, args.n_ctrl)
        true05 = synthetic_true_quantiles(grid, 0.05, length)
        true95 = synthetic_true_quantiles(grid, 0.95, length)
        fit05 = predict(Bg, betas[0.05])
        fit95 = predict(Bg, betas[0.95])
        rmse05 = math.sqrt(sum((a - b) ** 2 for a, b in zip(fit05, true05)) / len(grid))
        rmse95 = math.sqrt(sum((a - b) ** 2 for a, b in zip(fit95, true95)) / len(grid))
        print(f"合成真值校验: q05 RMSE={rmse05:.3f} lane, q95 RMSE={rmse95:.3f} lane")
        rates = leave_one_horse_coverage(rows, length, args.n_ctrl, args.lam)
        if rates:
            print(f"留一马 5–95% 覆盖率中位: {100*statistics.median(rates):.1f}% "
                  f"(范围 {100*min(rates):.1f}–{100*max(rates):.1f}%)")
    else:
        rates = leave_one_horse_coverage(rows, length, args.n_ctrl, args.lam)
        if rates:
            print(f"留一马 5–95% 覆盖率中位: {100*statistics.median(rates):.1f}% "
                  f"(范围 {100*min(rates):.1f}–{100*max(rates):.1f}%)")
        print("注：真实回放 lane 单位由 decoder 推断，先按 lane 单位比较，不直接当米。")


if __name__ == "__main__":
    main()
