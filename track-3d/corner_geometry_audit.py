"""P15：官方 corners 与压缩曲率的一致性审计（全部有几何+官方弯道的赛道）。

对每条赛道/每条候选曲线，比较官方 corners 区间内外的平均 |曲率|，
输出最优曲线的对比度（(inside-outside)/outside），用于确认官方弯道
标签确实覆盖高曲率区；不涉及回放或速度物理。
"""
from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import bspline_corner_probe as bcp
import calculus_probe as cp

MAPPING = HERE / "mapping.json"
SEGMENTS = ROOT / "track_model" / "data" / "course-official" / "course-segments.json"


def curve_contrast(m, course, curves):
    cs = course.get("corners") or []
    if not cs:
        return None
    title = m.get("title_zh") or m.get("title", "")
    mt = re.search(r"(\d{4})m", title)
    if not mt:
        return None
    D = float(mt.group(1))
    vals = []
    for cv in m.get("curves") or []:
        try:
            pts = cp.points_for(cv, curves)[0]
        except Exception:
            continue
        s, _, k1 = bcp.fit_compressed_curvature(pts, 64, 512)
        L = s[-1]
        ins, out = [], []
        for sv, kv in zip(s, k1):
            pos = sv / L * D
            inc = any(float(co["from_m"]) <= pos <= float(co["to_m"]) for co in cs)
            (ins if inc else out).append(abs(kv))
        if not ins or not out:
            continue
        mi, mo = statistics.mean(ins), statistics.mean(out)
        vals.append({"curve": cv, "contrast": (mi - mo) / (mo + 1e-9),
                     "inside": mi, "outside": mo})
    if not vals:
        return None
    best = max(vals, key=lambda x: x["contrast"])
    return best, vals


def main():
    curves = cp.load_curves()
    mapping = {m["course_id"]: m for m in json.load(open(MAPPING, encoding="utf-8"))}
    segs = {c["course_id"]: c for c in json.load(open(SEGMENTS, encoding="utf-8"))["courses"]}
    rows = []
    for cid, course in segs.items():
        m = mapping.get(cid)
        if not m:
            continue
        got = curve_contrast(m, course, curves)
        if got:
            best, vals = got
            rows.append((cid, best["contrast"], best["inside"], best["outside"],
                         m.get("status"), len(m.get("curves") or []), vals,
                         m.get("title_zh") or m.get("title", "")))
    pos = sum(1 for r in rows if r[1] > 0)
    print(f"courses_with_corners_and_geometry={len(rows)} inside>outside={pos}/{len(rows)} "
          f"median_contrast={statistics.median(r[1] for r in rows):.2f} "
          f"min_contrast={min(r[1] for r in rows):.2f}")
    print("worst 8:")
    for r in sorted(rows, key=lambda x: x[1])[:8]:
        print(f"  {r[0]} contrast={r[1]:+.2f} inside={r[2]:.5f} outside={r[3]:.5f} "
              f"{r[4]} curves={r[5]} {r[7]}")
    print("practice-course variant curve contrasts:")
    idx_path = ROOT.parent / "uma-race-data" / "jp-practice-1000-20261225" / "index.jsonl"
    if idx_path.exists():
        prac = sorted({json.loads(l)["course_set"] for l in open(idx_path, encoding="utf-8")})
        by = {r[0]: r for r in rows}
        print(f"practice_courses={len(prac)} with_geometry={sum(1 for c in prac if c in by)} "
              f"inside>outside={sum(1 for c in prac if c in by and by[c][1] > 0)}")
        for cid in prac:
            r = by.get(cid)
            if r and len(r[6]) > 1:
                print(f"  {cid} {r[4]} {r[7]}: " +
                      ", ".join(f"{v['curve']}={v['contrast']:.2f}" for v in r[6]))


if __name__ == "__main__":
    main()
