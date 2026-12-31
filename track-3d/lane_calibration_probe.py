"""P11：lane_raw 物理标定（用起步闸位 + Gallop CalcInitialLane 核对）。

标定依据（仓库内已有实物）：
- Gallop CalcInitialLane：默认等距时 lane_norm = horse_index / 18，1 道宽 = 11.25m
  （track_model/engine/sim.py: LANE_SCALE = 11.25；LANE-SPEED-RECONCILE.md）。
- 回放首帧 9 闸 lane_raw 为 0,555,1111,...,4444，恰为 i*10000/18（每闸 555.56 raw）。
因此 lane_raw 的单位是 1/10000 道宽：0..10000 ↔ 0..11.25m；
  lane_m = lane_raw / 10000 * 11.25 = lane_raw * 0.001125
decoder.py 的 lane_m_inferred = lane_raw/10000 实际是归一化道宽，不是米。

用法：python track-3d/lane_calibration_probe.py --replays a.decoded.json b.decoded.json
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

LANE_SCALE_M = 11.25       # 1 道宽
LANE_FULL_RAW = 10000.0    # 10000 raw = 1 道宽
M_PER_RAW = LANE_SCALE_M / LANE_FULL_RAW  # 0.001125 m/raw


def run(paths):
    print(f"标定：1 道宽={LANE_SCALE_M}m，全量程={LANE_FULL_RAW:.0f} raw，"
          f"换算={M_PER_RAW:.6f} m/raw（raw/10000×11.25）")
    for raw_path in paths:
        p = Path(raw_path)
        d = json.load(open(p, encoding="utf-8"))
        frames = d["frames"]
        nh = len(frames[0]["horses"])
        init = [h["lane_raw"] for h in frames[0]["horses"]]
        order = sorted(init)
        ideal = [i * LANE_FULL_RAW / 18.0 for i in range(nh)]
        residual = [a - b for a, b in zip(order, ideal)]
        all_raw = [h["lane_raw"] for f in frames for h in f["horses"]]
        print(f"\n== {p.name}（{len(frames)} 帧 / {nh} 马）")
        print("首帧 lane_raw（按闸位排序）:", order)
        print("理想 i*10000/18:", [round(x, 2) for x in ideal])
        print(f"与 i*10000/18 最大偏差={max(abs(x) for x in residual):.2f} raw"
              f"（{max(abs(x) for x in residual) * M_PER_RAW * 1000:.2f} mm）")
        print("首帧换算米:", [round(x * M_PER_RAW, 3) for x in order])
        print(f"全场 lane_raw 范围 {min(all_raw)}..{max(all_raw)} → "
              f"{min(all_raw)*M_PER_RAW:.3f}..{max(all_raw)*M_PER_RAW:.3f} m；"
              f"超出 0..{LANE_SCALE_M}m 的样本="
              f"{sum(1 for x in all_raw if x > LANE_FULL_RAW)}/{len(all_raw)}")
        spans = []
        for hi in range(nh):
            vals = [f["horses"][hi]["lane_raw"] for f in frames]
            spans.append((max(vals) - min(vals)) * M_PER_RAW)
        print(f"逐马动态横向跨度（raw 极差换算）：中位 {statistics.median(spans):.2f} m，"
              f"范围 {min(spans):.2f}..{max(spans):.2f} m")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replays", nargs="+", required=True)
    run(ap.parse_args().replays)


if __name__ == "__main__":
    main()
