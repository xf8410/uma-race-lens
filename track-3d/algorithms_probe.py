"""十个赛道研究算法的最小实物试验。

依赖仅标准库；几何数据来自 track-3d/curves.json.gz 与 mapping.json，
官方分段来自 track_model/data/course-official/course-segments.json。
运行：
    python track-3d/algorithms_probe.py --sim-json out.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
from pathlib import Path

import calculus_probe as cp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CURVES = HERE / "curves.json.gz"
MAPPING = HERE / "mapping.json"
SEGMENTS = ROOT / "track_model" / "data" / "course-official" / "course-segments.json"
TOKYO = "an_pos_race10006_00_2400_00_0_0"


# ---------- 线性代数小工具 ----------
def solve_linear(A, b):
    """高斯消元解 Ax=b；A 为方阵列表。"""
    n = len(A)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-14:
            raise ValueError("singular")
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            factor = M[r][col]
            if factor:
                for j in range(col, n + 1):
                    M[r][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]


# ---------- 1. 自然三次样条 / 重采样 ----------
def spline_coeffs(t, y):
    n = len(t) - 1
    h = [t[i + 1] - t[i] for i in range(n)]
    alpha = [0.0] * (n + 1)
    for i in range(1, n):
        alpha[i] = 3.0 / h[i] * (y[i + 1] - y[i]) - 3.0 / h[i - 1] * (y[i] - y[i - 1])
    l = [1.0] + [0.0] * n
    mu = [0.0] * (n + 1)
    z = [0.0] * (n + 1)
    for i in range(1, n):
        l[i] = 2.0 * (t[i + 1] - t[i - 1]) - h[i - 1] * mu[i - 1]
        mu[i] = h[i] / l[i]
        z[i] = (alpha[i] - h[i - 1] * z[i - 1]) / l[i]
    c = [0.0] * (n + 1)
    b = [0.0] * n
    d = [0.0] * n
    for j in range(n - 1, -1, -1):
        c[j] = z[j] - mu[j] * c[j + 1]
        b[j] = (y[j + 1] - y[j]) / h[j] - h[j] * (c[j + 1] + 2.0 * c[j]) / 3.0
        d[j] = (c[j + 1] - c[j]) / (3.0 * h[j])
    return b, c, d


def spline_eval(t, y, coeffs, x):
    b, c, d = coeffs
    if x <= t[0]:
        return y[0]
    if x >= t[-1]:
        return y[-1]
    lo, hi = 0, len(t) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if t[mid] <= x:
            lo = mid
        else:
            hi = mid
    dx = x - t[lo]
    return y[lo] + b[lo] * dx + c[lo] * dx * dx + d[lo] * dx * dx * dx


def resample_points(points, n=128):
    """把折线按三维弧长等距重采样为 n 点；返回 (s, pts)。"""
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a, b))
    target = [s[-1] * i / (n - 1) for i in range(n)]
    out = [[0.0, 0.0, 0.0] for _ in range(n)]
    for dim in range(3):
        y = [p[dim] for p in points]
        co = spline_coeffs(s, y)
        for i, x in enumerate(target):
            out[i][dim] = spline_eval(s, y, co, x)
    return target, out


def spline_holdout_rmse(points, n_eval=128):
    """偶点拟合、奇点检验，返回水平面 RMSE（米）。"""
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a, b))
    even = list(range(0, len(points), 2))
    odd = list(range(1, len(points), 2))
    te = [s[i] for i in even]
    yx = [points[i][0] for i in even]
    yz = [points[i][2] for i in even]
    cx = spline_coeffs(te, yx)
    cz = spline_coeffs(te, yz)
    errs = []
    for i in odd:
        if te[0] <= s[i] <= te[-1]:
            px = spline_eval(te, yx, cx, s[i])
            pz = spline_eval(te, yz, cz, s[i])
            errs.append((px - points[i][0]) ** 2 + (pz - points[i][2]) ** 2)
    return math.sqrt(sum(errs) / len(errs)) if errs else float("nan")


# ---------- Savitzky-Golay ----------
def sg_weights(offsets, polyorder):
    """返回在本地坐标 0 处求值的局部多项式平滑权重。"""
    m = len(offsets)
    A = [[float(o) ** p for p in range(polyorder + 1)] for o in offsets]
    M = [[sum(A[k][i] * A[k][j] for k in range(m)) for j in range(polyorder + 1)]
         for i in range(polyorder + 1)]
    e0 = [0.0] * (polyorder + 1)
    e0[0] = 1.0
    coef = solve_linear(M, e0)  # (A^T A)^-1 e0
    return [sum(A[i][p] * coef[p] for p in range(polyorder + 1)) for i in range(m)]


def sg_smooth(values, window=7, polyorder=2):
    half = window // 2
    out = []
    for i in range(len(values)):
        lo, hi = max(0, i - half), min(len(values), i + half + 1)
        offs = list(range(lo - i, hi - i))
        w = sg_weights(offs, polyorder)
        out.append(sum(w[k] * values[lo + k] for k in range(hi - lo)))
    return out


def sg_loo_rmse(values, window=7, polyorder=2, stride=2):
    """奇数点留出：用不含该点的邻域拟合局部多项式，预测该点。"""
    half = window // 2
    k = 0
    se = 0.0
    for i in range(0, len(values), stride):
        if i == 0 or i == len(values) - 1:
            continue
        lo, hi = max(0, i - half), min(len(values), i + half + 1)
        offs = [j - i for j in range(lo, hi) if j != i]
        vals = [values[j] for j in range(lo, hi) if j != i]
        w = sg_weights(offs, polyorder)
        pred = sum(w[j] * vals[j] for j in range(len(vals)))
        se += (pred - values[i]) ** 2
        k += 1
    return math.sqrt(se / k) if k else float("nan")


# ---------- 小工具 ----------
def corner_mask(s, course):
    cs = [(c["from_m"], c["to_m"]) for c in (course.get("corners") or [])]
    return [any(a <= x <= b for a, b in cs) for x in s]


def get_course_curve(entry, curves):
    name = entry["curves"][0]
    return name, cp.points_for(name, curves)[0]


def resampled_course(entry, curves, courses, n=128):
    name, pts = get_course_curve(entry, curves)
    s, rp = resample_points(pts, n)
    K = cp.geometry(rp)[2]
    return name, s, rp, K


# ---------- 2. 曲率/挠率 ----------
def curvature_torsion(points):
    s, rp = resample_points(points, 256)
    ds = s[1] - s[0]
    n = len(rp)
    r1, r2, r3 = [], [], []
    _, K_sm, _ = cp.geometry(rp)
    for i in range(2, n - 2):
        r1.append([(rp[i + 1][k] - rp[i - 1][k]) / (2 * ds) for k in range(3)])
        r2.append([(rp[i + 1][k] - 2 * rp[i][k] + rp[i - 1][k]) / (ds * ds) for k in range(3)])
        r3.append([(rp[i + 2][k] - 2 * rp[i + 1][k] + 2 * rp[i - 1][k] - rp[i - 2][k]) / (2 * ds ** 3)
                   for k in range(3)])
    K, T = [], []
    for i, (a, b, c) in enumerate(zip(r1, r2, r3), start=2):
        cross = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
        nrm = math.sqrt(sum(x * x for x in cross))
        K.append(K_sm[i] if K_sm[i] is not None else 0.0)
        T.append(sum(cross[i] * c[i] for i in range(3)) / (nrm * nrm) if nrm > 1e-12 else 0.0)
    return s[2:-2], K, T


# ---------- 3. Clothoid 线性曲率拟合 ----------
def clothoid_stats(course_id, s, K, course):
    out = []
    for c in course.get("corners") or []:
        xs, ys = [], []
        for i in range(1, len(s) - 1):
            if c["from_m"] <= s[i] <= c["to_m"]:
                xs.append(s[i])
                ys.append(K[i])
        if len(xs) < 5:
            continue
        mx, my = statistics.mean(xs), statistics.mean(ys)
        den = sum((x - mx) ** 2 for x in xs)
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else 0.0
        a = my - b * mx
        pred = [a + b * x for x in xs]
        rmse = math.sqrt(sum((y - p) ** 2 for y, p in zip(ys, pred)) / len(ys))
        const_rmse = math.sqrt(sum((y - my) ** 2 for y in ys) / len(ys))
        ss_tot = sum((y - my) ** 2 for y in ys)
        ss_res = sum((y - p) ** 2 for y, p in zip(ys, pred))
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
        out.append({
            "course_id": course_id, "corner_no": c["corner_no"],
            "slope_c": b, "rmse": rmse, "const_rmse": const_rmse,
            "improve": 1 - rmse / const_rmse if const_rmse > 0 else 0.0, "r2": r2,
        })
    return out


# ---------- 4. PELT/DP 变点分段 ----------
def dp_segment(feature, penalty):
    """一维 L2 最优分段（PELT 的 DP 等价形式）；返回断点列表。"""
    n = len(feature)
    pref = [0.0]
    pref2 = [0.0]
    for x in feature:
        pref.append(pref[-1] + x)
        pref2.append(pref2[-1] + x * x)

    def cost(i, j):
        m = j - i
        s = pref[j] - pref[i]
        return (pref2[j] - pref2[i]) - s * s / m

    F = [float("inf")] * (n + 1)
    prev = [0] * (n + 1)
    F[0] = -penalty
    for j in range(1, n + 1):
        best = float("inf")
        arg = 0
        for i in range(0, j):
            v = F[i] + cost(i, j) + penalty
            if v < best:
                best = v
                arg = i
        F[j] = best
        prev[j] = arg
    cuts = [n]
    j = n
    while j > 0:
        j = prev[j]
        if j > 0:
            cuts.append(j)
    return list(sorted(cuts))


def pelt_segments(s, K):
    feat = [math.log(max(k, 1e-5)) for k in K]
    n = len(feat)
    sd = statistics.pstdev(feat) or 1.0
    # 用粗略 BIC 风格惩罚；在不同课程间固定，不针对单条赛道调参
    penalty = 2.0 * math.log(n) * (sd * sd)
    cuts = dp_segment(feat, penalty)
    segs = []
    start = 0
    for end in cuts:
        if end - start >= 4:
            segs.append((start, end, statistics.mean(feat[start:end])))
        start = end
    return segs


def pelt_eval(s, K, course):
    segs = pelt_segments(s, K)
    if not segs:
        return None
    means = [x[2] for x in segs]
    global_mean = statistics.mean(means)
    mask = [False] * len(s)
    for a, b, m in segs:
        if m > global_mean:
            for i in range(a, b):
                mask[i] = True
    truth = corner_mask(s, course)
    tp = sum(1 for a, b in zip(mask, truth) if a and b)
    fp = sum(1 for a, b in zip(mask, truth) if a and not b)
    fn = sum(1 for a, b in zip(mask, truth) if not a and b)
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else 1.0
    # 检测段数 vs 官方弯道数
    return {"iou": iou, "n_seg": len(segs), "n_corner": len(course.get("corners") or [])}


# ---------- 5. HMM / Viterbi ----------
def gaussian_pdf(x, mu, var):
    var = max(var, 1e-9)
    return math.exp(-0.5 * (x - mu) ** 2 / var) / math.sqrt(2 * math.pi * var)


def train_hmm(train_sets):
    # train_sets: [(feat, labels)]
    stats = {}
    for state in [0, 1]:
        xs = [x for feat, lab in train_sets for x, y in zip(feat, lab) if y == state]
        stats[state] = (statistics.mean(xs), statistics.pstdev(xs) ** 2)
    trans = [[1.0, 1.0], [1.0, 1.0]]
    for feat, lab in train_sets:
        for a, b in zip(lab, lab[1:]):
            trans[a][b] += 1.0
    for a in [0, 1]:
        z = sum(trans[a])
        trans[a] = [trans[a][0] / z, trans[a][1] / z]
    return stats, trans


def viterbi(feat, stats, trans):
    n = len(feat)
    states = [0, 1]
    dp = [[-1e300] * n for _ in range(2)]
    back = [[0] * n for _ in range(2)]
    for st in states:
        mu, var = stats[st]
        dp[st][0] = math.log(0.5 + 1e-9) + math.log(gaussian_pdf(feat[0], mu, var) + 1e-12)
    for i in range(1, n):
        for st in states:
            mu, var = stats[st]
            emit = math.log(gaussian_pdf(feat[i], mu, var) + 1e-12)
            best = -1e300
            arg = 0
            for pst in states:
                val = dp[pst][i - 1] + math.log(trans[pst][st] + 1e-9) + emit
                if val > best:
                    best = val
                    arg = pst
            dp[st][i] = best
            back[st][i] = arg
    last = 0 if dp[0][-1] >= dp[1][-1] else 1
    path = [last]
    for i in range(n - 1, 0, -1):
        last = back[last][i]
        path.append(last)
    return list(reversed(path))


# ---------- 6. Kalman / RTS ----------
def matmul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(len(B))) for j in range(len(B[0]))] for i in range(len(A))]


def transpose(A):
    return [list(x) for x in zip(*A)]


def matadd(A, B):
    return [[A[i][j] + B[i][j] for j in range(len(A[0]))] for i in range(len(A))]


def matsub(A, B):
    return [[A[i][j] - B[i][j] for j in range(len(A[0]))] for i in range(len(A))]


def matvec(A, v):
    return [sum(A[i][j] * v[j] for j in range(len(v))) for i in range(len(A))]


def kalman_rts_1d(times, pos, speed):
    """状态 [s, v, a]；观测 [pos, speed]。"""
    n = len(times)
    F = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    H = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    Q = [[0.002, 0, 0], [0, 0.002, 0], [0, 0, 0.01]]
    R = [[0.01, 0], [0, 0.01]]
    x = [pos[0], speed[0], 0.0]
    P = [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]]
    xs, Ps, xpreds, Ppreds = [], [], [], []
    for i in range(n):
        if i > 0:
            dt = times[i] - times[i - 1]
            F = [[1.0, dt, 0.5 * dt * dt], [0.0, 1.0, dt], [0.0, 0.0, 1.0]]
            x = matvec(F, x)
            P = matadd(matmul(matmul(F, P), transpose(F)), Q)
        xpreds.append(x[:])
        Ppreds.append([row[:] for row in P])
        z = [pos[i], speed[i]]
        y = [z[j] - sum(H[j][k] * x[k] for k in range(3)) for j in range(2)]
        S = matadd(matmul(matmul(H, P), transpose(H)), R)
        detS = S[0][0] * S[1][1] - S[0][1] * S[1][0]
        Sinv = [[S[1][1] / detS, -S[0][1] / detS],
                [-S[1][0] / detS, S[0][0] / detS]]
        K = matmul(matmul(P, transpose(H)), Sinv)
        x = [x[j] + sum(K[j][k] * y[k] for k in range(2)) for j in range(3)]
        P = matmul(matsub([[1.0 if i == j else 0.0 for j in range(3)] for i in range(3)],
                          matmul(K, H)), P)
        xs.append(x[:])
        Ps.append([row[:] for row in P])

    # RTS backward
    xs_s = [None] * n
    xs_s[-1] = xs[-1]
    for i in range(n - 2, -1, -1):
        dt = times[i + 1] - times[i]
        F = [[1.0, dt, 0.5 * dt * dt], [0.0, 1.0, dt], [0.0, 0.0, 1.0]]
        # C = P_i F^T P_{i+1|i}^-1；这里 3x3 手写求逆
        Ppi = Ppreds[i + 1]
        # 3x3 inverse
        a, b, c = Ppi[0]
        d, e, f = Ppi[1]
        g, h, ii = Ppi[2]
        det = a * (e * ii - f * h) - b * (d * ii - f * g) + c * (d * h - e * g)
        inv = [
            [(e * ii - f * h) / det, (c * h - b * ii) / det, (b * f - c * e) / det],
            [(f * g - d * ii) / det, (a * ii - c * g) / det, (c * d - a * f) / det],
            [(d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det],
        ]
        C = matmul(matmul(Ps[i], transpose(F)), inv)
        x = [xs[i][j] + sum(C[j][k] * (xs_s[i + 1][k] - xpreds[i + 1][k]) for k in range(3)) for j in range(3)]
        xs_s[i] = x
    return xs, xs_s


# ---------- 7. LM 圆拟合 ----------
def fit_circle_lm(points, iters=25):
    # 代数初值 x^2+z^2 = 2a x + 2b z + c
    A = [[2 * x, 2 * z, 1.0] for x, y, z in points]
    b = [x * x + z * z for x, y, z in points]
    AtA = [[sum(A[k][i] * A[k][j] for k in range(len(A))) for j in range(3)] for i in range(3)]
    Atb = [sum(A[k][i] * b[k] for k in range(len(A))) for i in range(3)]
    a, bb, c = solve_linear(AtA, Atb)
    R = math.sqrt(max(c + a * a + bb * bb, 1e-9))
    lam = 1e-3
    def residual(a, bb, R):
        return [math.hypot(x - a, z - bb) - R for x, y, z in points]
    def cost(res):
        return sum(r * r for r in res)
    res = residual(a, bb, R)
    cur = cost(res)
    for _ in range(iters):
        J = []
        for (x, y, z), r in zip(points, res):
            d = math.hypot(x - a, z - bb) or 1e-9
            J.append([-(x - a) / d, -(z - bb) / d, -1.0])
        JtJ = [[sum(J[k][i] * J[k][j] for k in range(len(J))) for j in range(3)] for i in range(3)]
        Jtr = [sum(J[k][i] * res[k] for k in range(len(J))) for i in range(3)]
        for j in range(3):
            JtJ[j][j] += lam
        step = solve_linear(JtJ, [-x for x in Jtr])
        na, nb, nR = a + step[0], bb + step[1], R + step[2]
        nres = residual(na, nb, nR)
        nc = cost(nres)
        if nc < cur:
            a, bb, R, res, cur = na, nb, nR, nres, nc
            lam *= 0.5
        else:
            lam *= 5.0
    return {"a": a, "b": bb, "R": R, "rms": math.sqrt(cur / len(points))}


# ---------- 8. DTW ----------
def dtw_distance(seq_a, seq_b, dist_fn):
    n, m = len(seq_a), len(seq_b)
    prev = [float("inf")] * (m + 1)
    prev[0] = 0.0
    for i in range(1, n + 1):
        cur = [float("inf")] * (m + 1)
        for j in range(1, m + 1):
            d = dist_fn(seq_a[i - 1], seq_b[j - 1])
            cur[j] = d + min(prev[j], cur[j - 1], prev[j - 1])
        prev = cur
    return prev[m]


def dtw_align(seq_a, seq_b, dist_fn):
    n, m = len(seq_a), len(seq_b)
    D = [[float("inf")] * (m + 1) for _ in range(n + 1)]
    D[0][0] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = dist_fn(seq_a[i - 1], seq_b[j - 1]) + min(D[i - 1][j], D[i][j - 1], D[i - 1][j - 1])
    i, j = n, m
    path = []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        if i == 1 and j == 1:
            break
        cand = [(D[i - 1][j], i - 1, j), (D[i][j - 1], i, j - 1), (D[i - 1][j - 1], i - 1, j - 1)]
        _, i, j = min(cand, key=lambda x: x[0])
    return list(reversed(path))


# ---------- 9. 周期傅里叶拟合 ----------
def fourier_fit(points, harmonics):
    n = len(points)
    out = [[0.0, 0.0] for _ in range(n)]
    for dim, axis in [(0, 0), (1, 2)]:
        vals = [p[axis] for p in points]
        a0 = sum(vals) / n
        comps = [(a0, 0.0, 0.0)]
        for k in range(1, harmonics + 1):
            ak = 2.0 / n * sum(vals[i] * math.cos(2 * math.pi * k * i / n) for i in range(n))
            bk = 2.0 / n * sum(vals[i] * math.sin(2 * math.pi * k * i / n) for i in range(n))
            comps.append((ak, bk, k))
        for i in range(n):
            v = comps[0][0]
            for ak, bk, k in comps[1:]:
                ang = 2 * math.pi * k * i / n
                v += ak * math.cos(ang) + bk * math.sin(ang)
            out[i][dim] = v
    return out


# ---------- 10. 速度-曲率包络 ----------
def rank_corr(xs, ys):
    def ranks(vals):
        order = sorted(range(len(vals)), key=lambda i: vals[i])
        r = [0.0] * len(vals)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
                j += 1
            avg = (i + j) / 2.0 + 1
            for k in range(i, j + 1):
                r[order[k]] = avg
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.mean(rx), statistics.mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else 0.0


def speed_curvature_envelope(sim_json, s_ref, K_ref):
    data = cp.load_json(Path(sim_json))
    samples = data.get("samples") or []
    if not samples:
        return
    per_horse = {}
    for sm in samples:
        for h in sm["horses"]:
            if h["pos"] >= 2399.999:
                continue
            K = cp.interp(s_ref, K_ref, h["pos"])
            alat = h["speed"] ** 2 * K
            per_horse.setdefault(h["name"], []).append((h["pos"], h["speed"], K, alat))
    all_pts = [p for pts in per_horse.values() for p in pts]
    alats = [p[3] for p in all_pts if p[2] > 0.001]
    speeds = [p[1] for p in all_pts if p[2] > 0.001]
    ks = [p[2] for p in all_pts if p[2] > 0.001]
    print("\n## 10. 速度-曲率包络（模拟器逐秒样本）")
    print(f"弯道点样本: {len(alats)}; v^2*kappa 分位: p10={statistics.quantiles(alats, n=10)[0]:.2f}, "
          f"p50={statistics.median(alats):.2f}, p90={statistics.quantiles(alats, n=10)[8]:.2f} m/s^2")
    print(f"speed 与 kappa 的 Spearman 相关: {rank_corr(speeds, ks):+.3f}")
    # 包络是上界，不适合当点预测；检验留一马越界率是否接近名义分位
    names = sorted(per_horse)
    rates, rates95 = [], []
    for test in names:
        train = sorted(p[3] for n in names if n != test for p in per_horse[n] if p[2] > 0.001)
        if not train:
            continue
        a90 = train[int(0.9 * (len(train) - 1))]
        a95 = train[int(0.95 * (len(train) - 1))]
        test_pts = [p[3] for p in per_horse[test] if p[2] > 0.001]
        if not test_pts:
            continue
        rates.append(sum(1 for a in test_pts if a > a90) / len(test_pts))
        rates95.append(sum(1 for a in test_pts if a > a95) / len(test_pts))
    print(f"留一马 p90 包络越界率中位: {100*statistics.median(rates):.1f}%；"
          f"p95 越界率中位: {100*statistics.median(rates95):.1f}%")
    print("注: 包络是速度上界，不是期望速度；本模拟样本受末段冲刺影响，speed-kappa 正相关不能当物理结论。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim-json", type=Path, default=None)
    args = ap.parse_args()
    curves = cp.load_curves()
    mapping = cp.load_json(MAPPING)
    courses = {c["course_id"]: c for c in cp.load_json(SEGMENTS)["courses"]}
    entries = [e for e in mapping if e.get("status") == "unique" and e.get("curves")]

    # 1. 样条 / SG
    print("\n## 1. 样条与 Savitzky-Golay")
    tokyo = [e for e in mapping if e["course_id"] == 10606][0]
    tpts, ttag = cp.points_for(TOKYO, curves)
    print(f"东京2400 样条留出点 RMSE: {spline_holdout_rmse(tpts):.4f} m")
    xs = [p[0] for p in tpts]
    print(f"东京2400 SG(7,2) 奇数点留一 RMSE: {sg_loo_rmse(xs):.4f} m")
    s_rs, pts_rs = resample_points(tpts, 256)
    print(f"重采样256点弧长: {s_rs[-1]:.3f} m")

    # 2. 曲率/挠率
    print("\n## 2. 曲率/挠率")
    sct, Kct, Tct = curvature_torsion(tpts)
    ds = sct[1] - sct[0]
    total_k = sum((Kct[i] + Kct[i + 1]) / 2 * ds for i in range(len(Kct) - 1))
    print(f"总曲率积分 ∫k ds = {total_k:.4f} rad = {math.degrees(total_k):.2f}°")
    print(f"挠率 |tau| 中位={statistics.median([abs(x) for x in Tct]):.6f}, "
          f"p90={statistics.quantiles([abs(x) for x in Tct], n=10)[8]:.6f}")

    # 3. Clothoid
    cloth = []
    for e in entries:
        c = courses.get(e["course_id"])
        if not c:
            continue
        name, s, rp, K = resampled_course(e, curves, courses, 128)
        cloth.extend(clothoid_stats(e["course_id"], s, K, c))
    print("\n## 3. Clothoid 线性曲率拟合")
    print(f"可用弯道段: {len(cloth)}; 线性拟合 R² 中位: {statistics.median([x['r2'] for x in cloth]):.3f}; "
          f"相对常数模型 RMSE 改善中位: {100*statistics.median([x['improve'] for x in cloth]):.1f}%")

    # 4. PELT
    pelts = []
    for e in entries:
        c = courses.get(e["course_id"])
        if not c:
            continue
        name, s, rp, K = resampled_course(e, curves, courses, 128)
        r = pelt_eval(s, K, c)
        if r:
            pelts.append(r)
    print("\n## 4. PELT/DP 变点分段")
    print(f"可用赛道: {len(pelts)}; IoU 中位: {statistics.median([x['iou'] for x in pelts]):.3f}; "
          f"检测段数中位: {statistics.median([x['n_seg'] for x in pelts]):.1f}; "
          f"官方弯道数中位: {statistics.median([x['n_corner'] for x in pelts]):.1f}")

    # 5. HMM
    data_sets = []
    for e in entries:
        c = courses.get(e["course_id"])
        if not c:
            continue
        name, s, rp, K = resampled_course(e, curves, courses, 128)
        feat = [math.log(max(k, 1e-5)) for k in K]
        lab = [1 if v else 0 for v in corner_mask(s, c)]
        data_sets.append((feat, lab))
    # 5-fold by index
    accs, f1s, ious = [], [], []
    for fold in range(5):
        train = [d for i, d in enumerate(data_sets) if i % 5 != fold]
        test = [d for i, d in enumerate(data_sets) if i % 5 == fold]
        stats, trans = train_hmm(train)
        for feat, lab in test:
            pred = viterbi(feat, stats, trans)
            tp = sum(1 for p, y in zip(pred, lab) if p == 1 and y == 1)
            fp = sum(1 for p, y in zip(pred, lab) if p == 1 and y == 0)
            fn = sum(1 for p, y in zip(pred, lab) if p == 0 and y == 1)
            tn = sum(1 for p, y in zip(pred, lab) if p == 0 and y == 0)
            accs.append((tp + tn) / len(lab))
            f1s.append(2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else 1.0)
            ious.append(tp / (tp + fp + fn) if (tp + fp + fn) else 1.0)
    print("\n## 5. HMM/Viterbi 二状态")
    print(f"5折测试赛道: {len(accs)}; 准确率中位: {statistics.median(accs):.3f}; "
          f"F1 中位: {statistics.median(f1s):.3f}; IoU 中位: {statistics.median(ious):.3f}")

    # 6. Kalman/RTS
    if args.sim_json:
        sim = cp.load_json(args.sim_json)
        print("\n## 6. Kalman/RTS（1D 位置+速度，模拟样本）")
        for sm0 in [sim.get("samples", [])]:
            if not sm0:
                continue
            names = [h["name"] for h in sm0[0]["horses"]]
            for name in names[:3]:
                rows = [(sm["time"], next(h for h in sm["horses"] if h["name"] == name)["pos"],
                         next(h for h in sm["horses"] if h["name"] == name)["speed"]) for sm in sm0]
                times = [r[0] for r in rows]
                pos = [r[1] for r in rows]
                spd = [r[2] for r in rows]
                xf, xs = kalman_rts_1d(times, pos, spd)
                rms_p = math.sqrt(sum((x[0] - p) ** 2 for x, p in zip(xs, pos)) / len(pos))
                rms_v = math.sqrt(sum((x[1] - v) ** 2 for x, v in zip(xs, spd)) / len(spd))
                print(f"  {name}: RTS位置RMSE={rms_p:.3f} m, 速度RMSE={rms_v:.3f} m/s, 末加速度={xs[-1][2]:.3f}")

    # 7. LM circle
    lm_rows = []
    for e in entries:
        c = courses.get(e["course_id"])
        if not c:
            continue
        name, s, rp, K = resampled_course(e, curves, courses, 128)
        for cc in c.get("corners") or []:
            pts = [rp[i] for i in range(len(rp)) if cc["from_m"] <= s[i] <= cc["to_m"]]
            if len(pts) < 6:
                continue
            fit = fit_circle_lm(pts)
            lm_rows.append(fit)
    print("\n## 7. LM 圆拟合（官方弯道）")
    print(f"可用弯道段: {len(lm_rows)}; 半径中位: {statistics.median([x['R'] for x in lm_rows]):.1f} m; "
          f"RMS 残差中位: {statistics.median([x['rms'] for x in lm_rows]):.2f} m")

    # 8. DTW
    print("\n## 8. DTW / 地图匹配")
    # 8a: 变体曲线 DTW
    var_rows = []
    for e in mapping:
        if e.get("status") == "variant" and len(e.get("curves", [])) >= 2:
            a, b = e["curves"][0], e["curves"][1]
            if a in curves.get("step8", {}) and b in curves.get("step8", {}):
                _, pa = resample_points(curves["step8"][a], 128)
                _, pb = resample_points(curves["step8"][b], 128)
                d = dtw_distance(pa, pb, lambda p, q: math.hypot(p[0] - q[0], p[2] - q[2]))
                var_rows.append(d)
    if var_rows:
        print(f"变体曲线对: {len(var_rows)}; 二维DTW距离中位: {statistics.median(var_rows):.1f} m")
    # 8b: 合成稀疏/带噪观测的地图匹配
    ref_s, ref = resample_points(tpts, 256)
    obs = [ref[i] for i in range(0, len(ref), 8)]
    obs = [[p[0] + 0.4 * math.sin(i), p[1], p[2] + 0.4 * math.cos(i)] for i, p in enumerate(obs)]
    path = dtw_align(obs, ref, lambda p, q: math.hypot(p[0] - q[0], p[2] - q[2]))
    matched = [path[i][1] for i in range(len(path))]
    # 每个观测点取路径中该观测出现位置的平均参考索引
    obs_idx = {}
    for oi, ri in path:
        obs_idx.setdefault(oi, []).append(ri)
    errors = []
    for oi, ris in obs_idx.items():
        true_s = ref_s[min(oi * 8, len(ref_s) - 1)]
        pred_s = statistics.mean(ref_s[min(r, len(ref_s) - 1)] for r in ris)
        errors.append(abs(pred_s - true_s))
    print(f"合成稀疏带噪观测地图匹配（{len(obs)} 点）沿程误差中位: {statistics.median(errors):.2f} m")

    # 9. Fourier
    print("\n## 9. 周期傅里叶拟合（东京2400）")
    orig_gap = math.dist(tpts[0], tpts[-1])
    gaps = sorted(math.dist(q[0], q[-1]) for q in curves["step8"].values())
    print(f"原始首尾差: 东京2400={orig_gap:.1f} m；153条step8中位={statistics.median(gaps):.1f} m（曲线非闭合）")
    for Kf in [4, 8, 16, 32]:
        rec = fourier_fit(pts_rs, Kf)
        rmse = math.sqrt(sum((p[0] - q[0]) ** 2 + (p[1] - q[2]) ** 2 for p, q in zip(rec, pts_rs)) / len(rec))
        gap = math.hypot(rec[0][0] - rec[-1][0], rec[0][1] - rec[-1][1])
        print(f"  K={Kf:>2}: 水平RMSE={rmse:.2f} m, 首尾闭合差={gap:.2f} m")

    # 10. speed-curvature
    if args.sim_json:
        # 用东京2400 step4 的 K(s)
        s_ref, K_ref = cp.geometry(tpts)[0], cp.geometry(tpts)[2]
        speed_curvature_envelope(args.sim_json, s_ref, K_ref)


if __name__ == "__main__":
    main()
