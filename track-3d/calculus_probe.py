"""赛道中心线的微积分探针：弧长、曲率、坡度与速度积分核对。

用法（在仓库根目录）：
    python track-3d/calculus_probe.py
    python track-3d/calculus_probe.py --sim-json out.json

不依赖第三方包。几何部分读取 track-3d/curves.json.gz 与 mapping.json；
速度积分核对读取 track_model/simulate.py 导出的 JSON。
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CURVES = HERE / "curves.json.gz"
MAPPING = HERE / "mapping.json"
SEGMENTS = ROOT / "track_model" / "data" / "course-official" / "course-segments.json"
TOKYO_2400 = "an_pos_race10006_00_2400_00_0_0"


def load_json(path: Path):
    with open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def load_curves():
    with gzip.open(CURVES, "rt", encoding="utf-8") as f:
        return json.load(f)


def points_for(name: str, curves):
    if name in curves.get("step4", {}):
        return curves["step4"][name], "step4"
    return curves["step8"][name], "step8"


def norm(v):
    return math.sqrt(sum(x * x for x in v))


def sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def mul(v, k):
    return [x * k for x in v]


def geometry(points):
    """返回 (s, kappa_raw, kappa_smooth)。

    s 是三维折线弧长；T=dr/ds；kappa=|dT/ds|。
    kappa_smooth 使用 5 点移动平均，压掉离散折线的数值噪声。
    """
    n = len(points)
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a, b))

    tangents = [None] * n
    for i in range(n):
        if i == 0:
            d = sub(points[1], points[0])
            ds = s[1] - s[0]
        elif i == n - 1:
            d = sub(points[-1], points[-2])
            ds = s[-1] - s[-2]
        else:
            d = sub(points[i + 1], points[i - 1])
            ds = s[i + 1] - s[i - 1]
        tangents[i] = mul(d, 1.0 / norm(d))

    K = [None] * n
    for i in range(1, n - 1):
        d = sub(tangents[i + 1], tangents[i - 1])
        ds = s[i + 1] - s[i - 1]
        K[i] = norm(mul(d, 1.0 / ds))

    S = [0.0] * n
    for i in range(n):
        vals = [K[j] for j in range(max(1, i - 2), min(n - 1, i + 3)) if K[j] is not None]
        if vals:
            S[i] = sum(vals) / len(vals)
    return s, K, S


def interp(s, values, x):
    if x <= s[0]:
        return values[0]
    for i in range(len(s) - 1):
        if s[i] <= x <= s[i + 1]:
            if s[i + 1] == s[i]:
                return values[i]
            t = (x - s[i]) / (s[i + 1] - s[i])
            return values[i] + t * (values[i + 1] - values[i])
    return values[-1]


def heading_turn_deg(points, s):
    """水平面航向的累计转角（度），用于核对一圈总转角。"""
    angles = []
    for i in range(1, len(points) - 1):
        dx = points[i + 1][0] - points[i - 1][0]
        dz = points[i + 1][2] - points[i - 1][2]
        angles.append(math.atan2(dx, dz))
    total = 0.0
    for a, b in zip(angles, angles[1:]):
        d = b - a
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        total += d
    return abs(math.degrees(total))


def course_corner_stats(points, course):
    s, _, K = geometry(points)
    corners = [(c["from_m"], c["to_m"]) for c in (course.get("corners") or [])]
    if not corners:
        return None
    inside, outside = [], []
    for i in range(1, len(points) - 1):
        if any(a <= s[i] <= b for a, b in corners):
            inside.append(K[i])
        else:
            outside.append(K[i])
    if not inside or not outside:
        return None
    mi = statistics.mean(inside)
    mo = statistics.mean(outside)
    threshold = (mi + mo) / 2.0
    hit = sum(1 for v in inside if v > threshold) + sum(1 for v in outside if v <= threshold)
    return {
        "s": s,
        "K": K,
        "inside_mean": mi,
        "outside_mean": mo,
        "ratio": mi / mo if mo > 0 else float("inf"),
        "accuracy": hit / (len(inside) + len(outside)),
    }


def aggregate(curves, mapping, courses):
    ratios, accuracies = [], []
    for entry in mapping:
        if entry.get("status") != "unique" or not entry.get("curves"):
            continue
        cid = entry["course_id"]
        course = courses.get(cid)
        if not course:
            continue
        name = entry["curves"][0]
        if name not in curves.get("step8", {}) and name not in curves.get("step4", {}):
            continue
        points, _ = points_for(name, curves)
        stats = course_corner_stats(points, course)
        if not stats:
            continue
        if math.isfinite(stats["ratio"]):
            ratios.append(stats["ratio"])
        accuracies.append(stats["accuracy"])

    def q(vals, p):
        vals = sorted(vals)
        if len(vals) == 1:
            return vals[0]
        return statistics.quantiles(vals, n=100)[p - 1]

    print("\n## 全量唯一映射赛道（mapping.json status=unique）")
    print(f"可用赛道: {len(ratios)}；曲率内/外均值比中位数: {statistics.median(ratios):.2f}x")
    print(f"比值 IQR: {q(ratios, 25):.2f}x ~ {q(ratios, 75):.2f}x")
    print(f"中点阈值区分角/非角点准确率中位数: {statistics.median(accuracies) * 100:.1f}%")
    print(f"准确率范围: {min(accuracies) * 100:.1f}% ~ {max(accuracies) * 100:.1f}%")


def detail_tokyo(curves, courses):
    course = courses[10606]
    points, tag = points_for(TOKYO_2400, curves)
    stats = course_corner_stats(points, course)
    if not stats:
        return
    s, K = stats["s"], stats["K"]
    print(f"\n## 东京 2400 草地（10606，{tag}，{len(points)} 点）")
    print(f"三维折线弧长: {s[-1]:.3f} m（官方距离场: {course.get('distance_m_courses_json')} m）")
    print(f"总航向转角: {heading_turn_deg(points, s):.2f}°")
    print("官方弯道段内的曲率（m^-1）与等效半径:")
    for c in course["corners"]:
        vals = [K[i] for i in range(1, len(points) - 1) if c["from_m"] <= s[i] <= c["to_m"]]
        med = statistics.median(vals)
        print(
            f"  弯{c['corner_no']} {c['from_m']:>4}-{c['to_m']:<4}m: "
            f"mean={statistics.mean(vals):.5f}, median={med:.5f}, R={1/med:6.1f}m"
        )
    print(
        f" 弯道外: mean={stats['outside_mean']:.5f}, median={statistics.median([K[i] for i in range(1, len(points)-1) if not any(c['from_m'] <= s[i] <= c['to_m'] for c in course['corners'])]):.5f}"
    )
    print("3D 曲线高度反算坡度 vs 官方机制坡段:")
    ys = [p[1] for p in points]
    sh = [0.0]
    for a, b in zip(points, points[1:]):
        sh.append(sh[-1] + math.hypot(b[0] - a[0], b[2] - a[2]))
    for sl in course["slopes"]:
        a, b = sl["from_m"], sl["to_m"]
        dy = interp(s, ys, b) - interp(s, ys, a)
        dh = interp(s, sh, b) - interp(s, sh, a)
        print(
            f"  {a:>4}-{b:<4}m: 几何={100*dy/dh:+.2f}%  机制={sl['slope_percent_candidate']:+.2f}%"
        )


def sim_check(path: Path):
    data = load_json(path)
    samples = data.get("samples") or []
    if not samples:
        print("\n## 速度积分核对\nJSON 没有 samples，跳过。")
        return
    print(f"\n## 速度积分核对（{path.name}，逐秒采样）")
    names = [h["name"] for h in samples[0]["horses"]]
    for name in names:
        rows = []
        for sm in samples:
            h = next((x for x in sm["horses"] if x["name"] == name), None)
            if h is not None and h["pos"] < 2399.999:
                rows.append((sm["time"], h["pos"], h["speed"]))
        if len(rows) < 2:
            continue
        integral = sum(
            (rows[i][2] + rows[i + 1][2]) / 2.0 * (rows[i + 1][0] - rows[i][0])
            for i in range(len(rows) - 1)
        )
        dpos = rows[-1][1] - rows[0][1]
        err = integral - dpos
        print(
            f"  {name}: t={rows[0][0]:.0f}->{rows[-1][0]:.0f}s, "
            f"Δpos={dpos:.2f}m, ∫vdt={integral:.2f}m, 误差={err:+.2f}m "
            f"({100*err/dpos:+.3f}%)"
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim-json", type=Path, help="track_model/simulate.py --json 的导出文件")
    args = ap.parse_args()
    curves = load_curves()
    mapping = load_json(MAPPING)
    courses = {c["course_id"]: c for c in load_json(SEGMENTS)["courses"]}
    detail_tokyo(curves, courses)
    aggregate(curves, mapping, courses)
    if args.sim_json:
        sim_check(args.sim_json)


if __name__ == "__main__":
    main()
