"""P17：用 master race_course_set.float_lane_max 复核 10301 边界异常。

P16 用 GlobalSim course_geometry.lane_max 比较练习赛 lane_raw，发现 10301
大量样本超过 13500。进一步核对 master-cdn/race_course_set.json 发现：
10301 的 float_lane_max=23500、run_outside=1（外侧起跑）；GlobalSim 的
10301.json 却写了 13500，是单条 GlobalSim 资产与 master 不一致。
本脚本对目标赛道解码全部练习赛，比较观测 min/max 与 master float_lane_max，
并按 engine CalcInitialLane(is_outer_place=True) 预测 9 闸位，验证这是
“外侧起跑 + 正确 lane_max=23500”，不是坐标平移或尺度错误。
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import practice_batch_probe as pbp


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--index", required=True)
    pa.add_argument("--master-race-course-set", required=True)
    pa.add_argument("--geom-dir", default="")
    pa.add_argument("--course", type=int, default=10301)
    pa.add_argument("--out", default="")
    args = pa.parse_args()
    idx_path = Path(args.index)
    items = [json.loads(l) for l in open(idx_path, encoding="utf-8")]
    rc = json.load(open(args.master_race_course_set, encoding="utf-8"))
    row = next((r for r in rc if int(r.get("id", -1)) == args.course), None)
    if row is None:
        raise SystemExit(f"course {args.course} not in master race_course_set")
    float_lane_max = row.get("float_lane_max")
    run_outside = row.get("run_outside")
    global_lane_max = None
    if args.geom_dir:
        gp = Path(args.geom_dir) / f"{args.course}.json"
        if gp.exists():
            d = json.load(open(gp, encoding="utf-8"))
            global_lane_max = (d.get("course_identity") or {}).get("lane_max")

    vals = []
    gate_lanes = []
    races = 0
    errors = []
    for item in items:
        if int(item["course_set"]) != args.course:
            continue
        pkt = idx_path.parent / item["file"]
        try:
            doc = pbp.unpack_msgpack(pkt.read_bytes())
            inp, scen = pbp.decoder.parse_race_result(doc)
            rep = pbp.decoder.decode_scenario(scen, inp)
        except Exception as e:  # noqa
            errors.append((pkt.name, repr(e)))
            continue
        races += 1
        frames = rep["frames"]
        for f in frames:
            for h in f["horses"]:
                v = h.get("lane_raw")
                if v is not None:
                    vals.append(v)
        if frames:
            init = [h.get("lane_raw") for h in frames[0]["horses"]]
            if len(init) >= 2 and all(v is not None for v in init):
                gate_lanes.append(init)
    if not vals:
        print("no samples for course", args.course)
        return
    vmin, vmax = min(vals), max(vals)
    ref_gate = gate_lanes[0] if gate_lanes else []
    gate_diffs = [ref_gate[j + 1] - ref_gate[j] for j in range(len(ref_gate) - 1)] if len(ref_gate) >= 2 else []
    # Engine CalcInitialLane(is_outer_place=True, horse_num=9):
    # base = lane_max_norm - (horse_num - i)/18, raw = base*10000
    expected_outer_gate = None
    if float_lane_max is not None and run_outside == 1 and len(ref_gate) == 9:
        expected_outer_gate = [round(float_lane_max - (9 - i) * 10000.0 / 18.0)
                               for i in range(9)]
    out = {
        "course": args.course,
        "races": races,
        "samples": len(vals),
        "errors": errors[:10],
        "master_float_lane_max": float_lane_max,
        "master_run_outside": run_outside,
        "global_sim_lane_max": global_lane_max,
        "master_vs_global_sim_equal": (float_lane_max == global_lane_max
                                       if global_lane_max is not None else None),
        "min": vmin,
        "max": vmax,
        "span": vmax - vmin,
        "span_over_master_lane_max": (vmax - vmin) / float_lane_max if float_lane_max else None,
        "beyond_master_lane_max": sum(1 for v in vals if float_lane_max is not None and v > float_lane_max),
        "beyond_global_sim_lane_max": (sum(1 for v in vals if v > global_lane_max)
                                       if global_lane_max is not None else None),
        "gate_lanes_example": ref_gate,
        "gate_spacing_median": statistics.median(gate_diffs) if gate_diffs else None,
        "expected_outer_gate_by_calc_initial_lane": expected_outer_gate,
        "observed_gate_minus_expected": ([a - b for a, b in zip(ref_gate, expected_outer_gate)]
                                         if expected_outer_gate else None),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print("written", args.out)


if __name__ == "__main__":
    main()
