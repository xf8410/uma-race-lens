"""P16：用 1000 场练习赛的 lane_raw 对 GlobalSim lane_max 做跨赛道校验。

读取每个 response 包的 race_scenario 解码 frames，收集每场的 lane_raw 范围、
首帧闸位间距；与 GlobalSim `data/course_geometry/<course_id>.json` 的
`course_identity.lane_max` 比较。只验证“观测横向位置是否落在 GlobalSim
给的外边界内/接近”，不做速度物理推断。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import practice_batch_probe as pbp


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--index", required=True)
    pa.add_argument("--geom-dir", required=True)
    pa.add_argument("--limit", type=int, default=0)
    pa.add_argument("--out", default="")
    args = pa.parse_args()
    idx_path = Path(args.index)
    items = [json.loads(l) for l in open(idx_path, encoding="utf-8")]
    if args.limit:
        items = items[:args.limit]
    geom_dir = Path(args.geom_dir)
    lane_max = {}
    for p in geom_dir.glob("*.json"):
        try:
            d = json.load(open(p, encoding="utf-8"))
            lm = (d.get("course_identity") or {}).get("lane_max")
            if lm:
                lane_max[int(d.get("course_id", p.stem))] = int(lm)
        except Exception:
            continue

    by_course = defaultdict(lambda: {"races": 0, "horses": 0, "max": 0, "min": 10**9,
                                     "ratios": [], "beyond": 0, "n_frames": 0,
                                     "gate_spacing": []})
    errors = []
    t0 = time.time()
    for i, item in enumerate(items):
        cid = int(item["course_set"])
        pkt = Path(args.index).parent / item["file"]
        try:
            doc = pbp.unpack_msgpack(pkt.read_bytes())
            inp, scen = pbp.decoder.parse_race_result(doc)
            rep = pbp.decoder.decode_scenario(scen, inp)
        except Exception as e:  # noqa
            errors.append((pkt.name, repr(e)))
            continue
        frames = rep["frames"]
        st = by_course[cid]
        st["races"] += 1
        lm = lane_max.get(cid)
        for f in frames:
            for h in f["horses"]:
                v = h.get("lane_raw")
                if v is None:
                    continue
                st["n_frames"] += 1
                st["min"] = min(st["min"], v)
                st["max"] = max(st["max"], v)
                if lm is not None and v > lm:
                    st["beyond"] += 1
        if frames:
            init = [h.get("lane_raw") for h in frames[0]["horses"]]
            if len(init) >= 2 and all(v is not None for v in init):
                diffs = [init[j + 1] - init[j] for j in range(len(init) - 1)]
                st["gate_spacing"].append(statistics.median(diffs))
        if (i + 1) % 200 == 0:
            print(f"  progress {i + 1}/{len(items)} elapsed={time.time() - t0:.1f}s")
            sys.stdout.flush()

    rows = []
    print(f"\nraces={sum(s['races'] for s in by_course.values())} "
          f"courses={len(by_course)} errors={len(errors)}")
    for cid in sorted(by_course):
        s = by_course[cid]
        lm = lane_max.get(cid)
        ratio = (s["max"] / lm) if lm else None
        rows.append({"course_id": cid, "races": s["races"], "horses_frames": s["n_frames"],
                     "min": s["min"], "max": s["max"], "lane_max_global": lm,
                     "max_over_lane_max": ratio, "beyond": s["beyond"],
                     "gate_spacing_median": statistics.median(s["gate_spacing"]) if s["gate_spacing"] else None})
        print(f"  {cid}: races={s['races']} max={s['max']} lane_max={lm} "
              f"ratio={('%.3f' % ratio) if ratio is not None else 'None'} "
              f"beyond={s['beyond']} gate_med={rows[-1]['gate_spacing_median']}")
    ratios = [r["max_over_lane_max"] for r in rows if r["max_over_lane_max"] is not None]
    print(f"\nlane_max-covered courses={len(ratios)} "
          f"max_over_lane_max 中位={statistics.median(ratios):.3f} "
          f"范围 {min(ratios):.3f}..{max(ratios):.3f}；"
          f"超出 GlobalSim lane_max 的课程={sum(1 for r in rows if r['beyond'] > 0)}/{len(rows)}")
    if args.out:
        Path(args.out).write_text(json.dumps({"rows": rows, "errors": errors[:20]},
                                             ensure_ascii=False, indent=2), encoding="utf-8")
        print("written", args.out)


if __name__ == "__main__":
    main()
