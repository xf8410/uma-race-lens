"""部分赛道轨迹的课程识别与沿程定位探针。

真实回放接入赛道模型之前，先要解决“这段轨迹属于哪条赛道、从哪个里程开始”的问题。
本脚本从 121 条 mapping status=unique 的官方中心线曲线上切出部分弧段，加曲率噪声，
用滑动窗口的标准化曲率签名做匹配，验证课程/赛场识别率与沿程定位误差。

不依赖第三方包；曲率签名使用 P7 等弧长重采样 + SG 平滑。
"""
import argparse
import gzip
import json
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import algorithms_probe as ap
import calculus_probe as cp

HERE = Path(__file__).resolve().parent
MAPPING = HERE / "mapping.json"


def signed_curvature_profile(points, n=256, smooth_window=9):
    """等 3D 弧长重采样后，用水平面航向差分算带符号曲率。"""
    s, pts = ap.resample_points(points, n)
    xs = [p[0] for p in pts]
    zs = [p[2] for p in pts]
    theta = []
    for i in range(n):
        a = max(0, i - 1)
        b = min(n - 1, i + 1)
        theta.append(math.atan2(xs[b] - xs[a], zs[b] - zs[a]))
    k = [0.0] * n
    for i in range(1, n - 1):
        d = theta[i + 1] - theta[i - 1]
        while d > math.pi:
            d -= 2 * math.pi
        while d < -math.pi:
            d += 2 * math.pi
        k[i] = d / (s[i + 1] - s[i - 1])
    return ap.sg_smooth(k, smooth_window, 2), s[-1]


def resample(arr, q):
    n = len(arr)
    if n == 1:
        return [arr[0]] * q
    out = []
    for j in range(q):
        x = j * (n - 1) / (q - 1)
        i = int(x)
        f = x - i
        out.append(arr[i] * (1.0 - f) + arr[min(n - 1, i + 1)] * f)
    return out


def zscore(v):
    m = sum(v) / len(v)
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / len(v)) or 1.0
    return [(x - m) / sd for x in v]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b)) / len(a)


def load_courses():
    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    courses = []
    for m in mapping:
        if m.get("status") != "unique":
            continue
        name = m["curves"][0]
        points, tag = cp.points_for(name, curves)
        k, length = signed_curvature_profile(points)
        courses.append({
            "course_id": m["course_id"],
            "venue": m["course_id"] // 100,
            "title": m.get("title_zh") or m.get("title", ""),
            "curve": name,
            "tag": tag,
            "length_m": length,
            "kappa": k,
        })
    return courses


def build_windows(courses, window_len, q, stride=2):
    """预先标准化每个候选窗口的曲率签名。"""
    cands = []
    for c in courses:
        k = c["kappa"]
        for s0 in range(0, len(k) - window_len + 1, stride):
            sig = zscore(resample(k[s0:s0 + window_len], q))
            cands.append((c["course_id"], s0, sig))
    return cands


def make_query(course, frac, q, noise, rng):
    k = course["kappa"]
    n = len(k)
    w = max(8, int(round(frac * n)))
    s0 = rng.randrange(0, n - w + 1)
    qv = resample(k[s0:s0 + w], q)
    if noise > 0:
        qv = [x + rng.gauss(0.0, noise) for x in qv]
    return zscore(qv), s0, w


def match(query, cands, courses):
    """返回按课程去重后的最佳得分、窗口起点。"""
    best = {}
    for cid, s0, sig in cands:
        score = dot(query, sig)
        prev = best.get(cid)
        if prev is None or score > prev[0]:
            best[cid] = (score, s0)
    ranked = sorted(best.items(), key=lambda kv: kv[1][0], reverse=True)
    return ranked


def evaluate(courses, noise, frac, q=48, stride=2, queries_per_course=1, seed=7):
    rng = random.Random(seed)
    n = 256
    w = max(8, int(round(frac * n)))
    cands = build_windows(courses, w, q, stride)
    by_id = {c["course_id"]: c for c in courses}
    n_total = 0
    top1 = top5 = venue1 = 0
    offsets = []
    for c in courses:
        for _ in range(queries_per_course):
            query, true_s0, _ = make_query(c, frac, q, noise, rng)
            ranked = match(query, cands, courses)
            n_total += 1
            if ranked[0][0] == c["course_id"]:
                top1 += 1
            if c["course_id"] in [x[0] for x in ranked[:5]]:
                top5 += 1
            top_cid = ranked[0][0]
            if top_cid // 100 == c["venue"]:
                venue1 += 1
            # 只在课程识别正确时统计沿程定位误差
            for cid, (score, s0) in ranked:
                if cid == c["course_id"]:
                    L = by_id[cid]["length_m"]
                    offsets.append(abs(s0 - true_s0) * L / n)
                    break
    return {
        "noise": noise, "frac": frac, "n": n_total,
        "top1": top1 / n_total, "top5": top5 / n_total,
        "venue1": venue1 / n_total,
        "offset_median_m": statistics.median(offsets) if offsets else float("nan"),
        "offset_p90_m": sorted(offsets)[int(0.9 * (len(offsets) - 1))] if offsets else float("nan"),
    }


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--q", type=int, default=48)
    ap_.add_argument("--stride", type=int, default=2)
    args = ap_.parse_args()
    courses = load_courses()
    print(f"课程数: {len(courses)}（mapping status=unique）")
    rows = []
    # 主实验：50% 弧段，三档曲率噪声
    for noise in [0.0, 0.0003, 0.0006]:
        r = evaluate(courses, noise, 0.5, q=args.q, stride=args.stride)
        rows.append(r)
        print(f"frac=0.50 noise={noise:.4f}: top1={r['top1']:.3f} "
              f"top5={r['top5']:.3f} venue={r['venue1']:.3f} "
              f"offset中位={r['offset_median_m']:.1f}m p90={r['offset_p90_m']:.1f}m")
    # 弧段长度消融：30% / 70%，噪声 0.0003
    for frac in [0.3, 0.7]:
        r = evaluate(courses, 0.0003, frac, q=args.q, stride=args.stride)
        rows.append(r)
        print(f"frac={frac:.2f} noise=0.0003: top1={r['top1']:.3f} "
              f"top5={r['top5']:.3f} venue={r['venue1']:.3f} "
              f"offset中位={r['offset_median_m']:.1f}m p90={r['offset_p90_m']:.1f}m")


if __name__ == "__main__":
    main()
