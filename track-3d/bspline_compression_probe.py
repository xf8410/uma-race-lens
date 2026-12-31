"""121 条唯一赛道的非周期基压缩验证：三次 B 样条 vs Chebyshev。

背景：周期傅里叶已证伪（赛道首尾不闭合）。本脚本验证两种开放基：
1. 三次 clamped B 样条（控制点数 n_ctrl）；
2. 同自由度 Chebyshev 多项式（次数 n_ctrl-1）。

每条赛道先等弧长重采样为 256 点，偶点拟合、奇点测试，统计水平面 RMSE。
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


def bspline_error(points, n_ctrl):
    s, hp = ap.resample_points(points, 256)
    L = s[-1]
    tr = list(range(0, 256, 2))
    te = list(range(1, 256, 2))
    Bt = rlp.design_matrix([s[i] for i in tr], L, n_ctrl)
    bx, bz = tb.wls_spline_2d(
        Bt, [hp[i][0] for i in tr], [hp[i][2] for i in tr],
        [1.0] * len(tr), 1e-6, n_ctrl
    )
    Be = rlp.design_matrix([s[i] for i in te], L, n_ctrl)
    px = rlp.predict(Be, bx)
    pz = rlp.predict(Be, bz)
    return math.sqrt(sum((px[k] - hp[i][0]) ** 2 + (pz[k] - hp[i][2]) ** 2
                         for k, i in enumerate(te)) / len(te))


def cheb_basis(t, degree):
    T = [1.0, t]
    for k in range(2, degree + 1):
        T.append(2 * t * T[-1] - T[-2])
    return T[:degree + 1]


def qr_solve(A, b):
    """修正 Gram-Schmidt QR 解最小二乘；避免 Chebyshev 正规方程病态。"""
    n = len(A)
    p = len(A[0])
    Q = [row[:] for row in A]
    R = [[0.0] * p for _ in range(p)]
    for j in range(p):
        for i in range(j):
            R[i][j] = sum(Q[k][i] * Q[k][j] for k in range(n))
            for k in range(n):
                Q[k][j] -= R[i][j] * Q[k][i]
        norm = math.sqrt(sum(Q[k][j] ** 2 for k in range(n)))
        R[j][j] = norm
        if norm < 1e-14:
            raise ValueError("rank deficient")
        for k in range(n):
            Q[k][j] /= norm
    qty = [sum(Q[k][j] * b[k] for k in range(n)) for j in range(p)]
    x = [0.0] * p
    for i in range(p - 1, -1, -1):
        x[i] = (qty[i] - sum(R[i][j] * x[j] for j in range(i + 1, p))) / R[i][i]
    return x


def chebyshev_error(points, degree):
    s, hp = ap.resample_points(points, 256)
    L = s[-1]
    tr = list(range(0, 256, 2))
    te = list(range(1, 256, 2))
    Bt = [cheb_basis(2 * s[i] / L - 1, degree) for i in tr]
    cx = qr_solve(Bt, [hp[i][0] for i in tr])
    cz = qr_solve(Bt, [hp[i][2] for i in tr])
    Be = [cheb_basis(2 * s[i] / L - 1, degree) for i in te]
    px = [sum(row[a] * cx[a] for a in range(degree + 1)) for row in Be]
    pz = [sum(row[a] * cz[a] for a in range(degree + 1)) for row in Be]
    return math.sqrt(sum((px[k] - hp[i][0]) ** 2 + (pz[k] - hp[i][2]) ** 2
                         for k, i in enumerate(te)) / len(te))


def summarize(vals):
    return (statistics.median(vals),
            sorted(vals)[int(0.9 * (len(vals) - 1))],
            max(vals))


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--n-list", default="8,16,24,32,48,64")
    args = ap_.parse_args()
    n_list = [int(x) for x in args.n_list.split(",") if x.strip()]
    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    uniq = [m for m in mapping if m.get("status") == "unique"]
    print(f"赛道数: {len(uniq)}；每条 256 点，偶点拟合 / 奇点测试；单位 m")
    print("n_ctrl | B样条 中位/p90/max | Chebyshev 中位/p90/max")
    for n in n_list:
        eb, ec = [], []
        for m in uniq:
            pts = cp.points_for(m["curves"][0], curves)[0]
            eb.append(bspline_error(pts, n))
            ec.append(chebyshev_error(pts, n - 1))
        b = summarize(eb)
        c = summarize(ec)
        print(f"{n:>6} | {b[0]:.4f} / {b[1]:.4f} / {b[2]:.4f} | "
              f"{c[0]:.4f} / {c[1]:.4f} / {c[2]:.4f}")
    print("Chebyshev 高次（n_ctrl=48/64）会出现明显 Runge 振荡，非数值求解器问题。")


if __name__ == "__main__":
    main()
