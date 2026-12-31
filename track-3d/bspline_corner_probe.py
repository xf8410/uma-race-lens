"""P7：64 控制点 B 样条的弯道分段与边界验证。

两部分：
A. 压缩不变性：同一 5 折 HMM 分别作用于原始 512 点曲线和 64 控制点压缩曲线，
   比较弯道掩码 IoU、段数、段边界平移。
B. 官方弯道对照：用压缩曲线的 HMM 结果与 course-segments.json 的官方弯道区段
   比较 IoU、区段覆盖率、额外段数、起止边界误差。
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


def fit_compressed_curvature(points, n_ctrl=64, n_grid=512):
    """返回原始 512 点曲率、64 控制点压缩曲线在相同弧长网格上的曲率。"""
    s, hp = ap.resample_points(points, n_grid)
    L = s[-1]
    x0 = [p[0] for p in hp]
    z0 = [p[2] for p in hp]
    s256, hp256 = ap.resample_points(points, 256)
    B_fit = rlp.design_matrix(s256, L, n_ctrl)
    bx, bz = tb.wls_spline_2d(B_fit, [p[0] for p in hp256],
                               [p[2] for p in hp256], [1.0] * 256, 1e-6, n_ctrl)
    B_eval = rlp.design_matrix(s, L, n_ctrl)
    x1 = rlp.predict(B_eval, bx)
    z1 = rlp.predict(B_eval, bz)
    return s, signed_curvature(x0, z0, s), signed_curvature(x1, z1, s)


def corner_blocks(course):
    """把官方相邻弯道合并为连续块；内部边界在纯几何上不可观测。"""
    blocks = []
    for a, b in sorted((c["from_m"], c["to_m"]) for c in course.get("corners") or []):
        if blocks and a <= blocks[-1][1] + 1e-9:
            blocks[-1] = (blocks[-1][0], max(blocks[-1][1], b))
        else:
            blocks.append((a, b))
    return blocks


def runs(mask):
    out = []
    start = None
    for i, v in enumerate(list(mask) + [0]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - 1))
            start = None
    return out


def iou(a, b):
    tp = sum(1 for x, y in zip(a, b) if x and y)
    fp = sum(1 for x, y in zip(a, b) if x and not y)
    fn = sum(1 for x, y in zip(a, b) if not x and y)
    return tp / (tp + fp + fn) if tp + fp + fn else 1.0


def summarize(vals):
    vals = sorted(vals)
    return (statistics.median(vals),
            vals[int(0.9 * (len(vals) - 1))],
            max(vals))


def p10(vals):
    vals = sorted(vals)
    return vals[int(0.1 * (len(vals) - 1))]


def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--n-ctrl", type=int, default=64)
    ap_.add_argument("--n-grid", type=int, default=512)
    args = ap_.parse_args()

    curves = cp.load_curves()
    mapping = json.load(open(MAPPING, encoding="utf-8"))
    uniq = {m["course_id"]: m for m in mapping if m.get("status") == "unique"}
    segments = json.load(open(SEGMENTS, encoding="utf-8"))["courses"]
    seg_by_id = {c["course_id"]: c for c in segments}

    data = []
    for cid, m in sorted(uniq.items()):
        course = seg_by_id.get(cid)
        if not course or not course.get("corners"):
            continue
        pts = cp.points_for(m["curves"][0], curves)[0]
        s, k0, k1 = fit_compressed_curvature(pts, args.n_ctrl, args.n_grid)
        blocks = corner_blocks(course)
        lab = [1 if any(a - 1e-9 <= x <= b + 1e-9 for a, b in blocks) else 0 for x in s]
        data.append({
            "cid": cid,
            "title": course.get("title_courses_json", ""),
            "s": s,
            "f0": [math.log(max(abs(x), 1e-5)) for x in k0],
            "f1": [math.log(max(abs(x), 1e-5)) for x in k1],
            "lab": lab,
            "blocks": blocks,
        })

    inv_ious = []
    boundary_start = []
    boundary_end = []
    same_run_courses = 0
    run_count_diff = []
    official_ious = []
    official_start = []
    official_end = []
    official_blocks = 0
    official_matched = 0
    extra_runs = 0
    worst = []

    for fold in range(5):
        train = [(d["f0"], d["lab"]) for i, d in enumerate(data) if i % 5 != fold]
        stats, trans = ap.train_hmm(train)
        for i, d in enumerate(data):
            if i % 5 != fold:
                continue
            s = d["s"]
            p0 = ap.viterbi(d["f0"], stats, trans)
            p1 = ap.viterbi(d["f1"], stats, trans)
            inv_ious.append(iou(p0, p1))
            r0, r1 = runs(p0), runs(p1)
            if len(r0) == len(r1):
                same_run_courses += 1
                # 一对一按最大重叠匹配；若两个原始段抢同一压缩段，则本课程不计边界差
                assign = {}
                for a0, b0 in r0:
                    best, best_ov = None, 0.0
                    for ri, (a1, b1) in enumerate(r1):
                        ov = max(0.0, min(s[b0], s[b1]) - max(s[a0], s[a1]))
                        if ov > best_ov:
                            best_ov, best = ov, ri
                    if best is not None and best_ov > 0:
                        assign.setdefault(best, []).append((a0, b0))
                for ri, owners in assign.items():
                    if len(owners) != 1:
                        continue
                    a0, b0 = owners[0]
                    a1, b1 = r1[ri]
                    boundary_start.append(abs(s[a1] - s[a0]))
                    boundary_end.append(abs(s[b1] - s[b0]))
            else:
                run_count_diff.append((d["cid"], d["title"],
                                       [(round(s[a]), round(s[b])) for a, b in r0],
                                       [(round(s[a]), round(s[b])) for a, b in r1]))

            official_ious.append(iou(p1, d["lab"]))
            used_runs = set()
            for ba, bb in d["blocks"]:
                official_blocks += 1
                best, best_ov = None, 0.0
                for ri, (ra, rb) in enumerate(r1):
                    ov = max(0.0, min(s[rb], bb) - max(s[ra], ba))
                    if ov > best_ov:
                        best_ov, best = ov, ri
                if best is not None and best_ov > 0:
                    official_matched += 1
                    used_runs.add(best)
                    ra, rb = r1[best]
                    es, ee = abs(s[ra] - ba), abs(s[rb] - bb)
                    official_start.append(es)
                    official_end.append(ee)
                    worst.append((max(es, ee), d["cid"], d["title"], ba, bb,
                                  round(s[ra], 0), round(s[rb], 0)))
            extra_runs += len(r1) - len(used_runs)

    print(f"赛道: {len(data)}；控制点: {args.n_ctrl}；评估网格: {args.n_grid}")
    print("\nA. 压缩不变性（原曲线 HMM vs 压缩曲线 HMM）")
    print(f"掩码 IoU 中位={statistics.median(inv_ious):.4f} "
          f"p10={p10(inv_ious):.4f} min={min(inv_ious):.4f}")
    print(f"段数一致: {same_run_courses}/{len(data)}；段数不一致: {len(run_count_diff)}")
    for cid, title, rr0, rr1 in run_count_diff:
        print(f"  {cid} {title}: 原始 {rr0} -> 压缩 {rr1}")
    bs = summarize(boundary_start)
    be = summarize(boundary_end)
    print(f"一对一匹配段边界平移: 起点 中位={bs[0]:.2f}m p90={bs[1]:.2f}m max={bs[2]:.2f}m；"
          f"终点 中位={be[0]:.2f}m p90={be[1]:.2f}m max={be[2]:.2f}m")

    print("\nB. 与官方弯道区段的对照（压缩曲线 HMM）")
    print(f"IoU 中位={statistics.median(official_ious):.3f} "
          f"p10={p10(official_ious):.3f} min={min(official_ious):.3f}")
    print(f"合并后官方连续弯道块 {official_blocks} 个，命中 {official_matched} 个 "
          f"({100.0 * official_matched / official_blocks:.1f}%)；多检出的段 {extra_runs} 个")
    os_ = summarize(official_start)
    oe_ = summarize(official_end)
    print(f"起点误差 中位={os_[0]:.1f}m p90={os_[1]:.1f}m max={os_[2]:.1f}m")
    print(f"终点误差 中位={oe_[0]:.1f}m p90={oe_[1]:.1f}m max={oe_[2]:.1f}m")
    print("最差 3 个官方块:")
    for row in sorted(worst, reverse=True)[:3]:
        print(f"  err={row[0]:.1f}m cid={row[1]} {row[2]} official {row[3]:.0f}-{row[4]:.0f}m "
              f"pred {row[5]:.0f}-{row[6]:.0f}m")


if __name__ == "__main__":
    main()
