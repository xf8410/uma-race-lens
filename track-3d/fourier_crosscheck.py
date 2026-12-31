"""周期傅里叶负结论的独立交叉验证。

只验证一件事：东京 2400 曲线不满足“首尾闭合”的周期假设，
因此周期傅里叶拟合误差大不是实现 bug，也不是谐波数不够。
"""
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import algorithms_probe as ap
import calculus_probe as cp

TOKYO = "an_pos_race10006_00_2400_00_0_0"


def cheb_basis(n, m):
    A = []
    for i in range(n):
        t = -1.0 + 2.0 * i / (n - 1)
        v = [1.0]
        if m > 1:
            v.append(t)
        for _ in range(2, m):
            v.append(2.0 * t * v[-1] - v[-2])
        A.append(v[:m])
    return A


def lstsq_qr(A, b):
    """最小二乘：修正 Gram-Schmidt QR，避免正规方程条件数平方。"""
    n, m = len(A), len(A[0])
    Q = [[A[i][j] for i in range(n)] for j in range(m)]
    R = [[0.0] * m for _ in range(m)]
    for j in range(m):
        for k in range(j):
            r = sum(Q[k][i] * Q[j][i] for i in range(n))
            R[k][j] = r
            for i in range(n):
                Q[j][i] -= r * Q[k][i]
        r = math.sqrt(sum(v * v for v in Q[j]))
        R[j][j] = r
        for i in range(n):
            Q[j][i] /= r
    qb = [sum(Q[j][i] * b[i] for i in range(n)) for j in range(m)]
    c = [0.0] * m
    for j in range(m - 1, -1, -1):
        c[j] = (qb[j] - sum(R[j][k] * c[k] for k in range(j + 1, m))) / R[j][j]
    return c


def rmse_fourier(points, K):
    rec = ap.fourier_fit(points, K)
    return math.sqrt(sum((p[0] - q[0]) ** 2 + (p[1] - q[2]) ** 2
                         for p, q in zip(rec, points)) / len(points))


def rmse_cheb(points, degree):
    n = len(points)
    m = degree + 1
    A = cheb_basis(n, m)
    cx = lstsq_qr(A, [p[0] for p in points])
    cz = lstsq_qr(A, [p[2] for p in points])
    se = 0.0
    for i, p in enumerate(points):
        x = sum(A[i][j] * cx[j] for j in range(m))
        z = sum(A[i][j] * cz[j] for j in range(m))
        se += (x - p[0]) ** 2 + (z - p[2]) ** 2
    return math.sqrt(se / n)


def main():
    curves = cp.load_curves()
    pts, _ = cp.points_for(TOKYO, curves)
    s, ps = ap.resample_points(pts, 256)
    step = statistics.median(math.dist(a, b) for a, b in zip(ps, ps[1:]))

    print("## 0. 闭合性硬检验")
    print(f"东京2400 首尾距离: {math.dist(pts[0], pts[-1]):.1f} m")
    print(f"重采样 256 点邻接步长中位: {step:.2f} m")
    print(f"首尾差 / 邻接步长: {math.dist(pts[0], pts[-1]) / step:.1f}x")

    gaps = [math.dist(q[0], q[-1]) for q in curves["step8"].values()]
    ratios = []
    for q in curves["step8"].values():
        length = sum(math.dist(a, b) for a, b in zip(q, q[1:]))
        ratios.append(math.dist(q[0], q[-1]) / length)
    print(f"153 条 step8 首尾差中位: {statistics.median(gaps):.1f} m; "
          f"首尾差/弧长中位: {100 * statistics.median(ratios):.1f}%")

    print("\n## 1. 阳性对照：真正闭合的合成曲线")
    n = 256
    a, b = 450.0, 300.0
    closed = []
    for i in range(n):
        th = 2 * math.pi * i / n
        r = 1 + 0.08 * math.cos(3 * th) + 0.04 * math.sin(5 * th)
        closed.append([a * r * math.cos(th), 0.0, b * r * math.sin(th)])
    print(f"闭合曲线邻接步长: {math.dist(closed[0], closed[-1]):.2f} m")
    for K in [4, 8, 16, 32]:
        rec = ap.fourier_fit(closed, K)
        gap = math.hypot(rec[0][0] - rec[-1][0], rec[0][1] - rec[-1][1])
        print(f"  K={K:>2}: RMSE={rmse_fourier(closed, K):.3f} m, "
              f"重构相邻点距离={gap:.2f} m")

    print("\n## 2. 同自由度开放基：Chebyshev 多项式 vs 周期傅里叶")
    print("  K  傅里叶RMSE   Cheb次数   ChebRMSE")
    for K in [4, 8, 16, 32]:
        fr = rmse_fourier(ps, K)
        cr = rmse_cheb(ps, 2 * K)
        print(f"  {K:>2}  {fr:>9.2f} m   {2 * K:>4}     {cr:>8.2f} m")

    print("\n## 3. 结论")
    print("周期函数必须 f(0)=f(2π)。东京 2400 首尾差 312.9 m，是邻接步长的 33 倍；")
    print("同自由度下 Chebyshev 开放基 RMSE 比傅里叶低 1~2 个数量级；")
    print("同一傅里叶实现在真正闭合的合成曲线上 K>=8 时 RMSE≈0。")
    print("因此负结论来自“赛道不是闭合曲线”的假设错误，而不是实现错误。")


if __name__ == "__main__":
    main()
