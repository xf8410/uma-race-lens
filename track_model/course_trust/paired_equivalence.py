#!/usr/bin/env python3
"""同种子配对回归：默认 courses.json 基线 vs 显式可信清单（trusted_course_manifest）。

用途：证明可信赛道最小输入层是「结构等价替换」——同种子、同马群、同配置下
基线（courses.json）与可信清单（官方赛段 + 钉住哈希）逐字段完全一致。
本脚本不做任何物理机制改动，也不声称成绩改善；差异应为 0。

用法（在 track_model 目录或仓库根均可）：
    python course_trust/paired_equivalence.py --pairs 500 --seed-base 20270102 \
        --workers 4 --out course_trust/equiv-1000-20270102.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

_TRACK_MODEL = Path(__file__).resolve().parents[1]
if str(_TRACK_MODEL) not in sys.path:
    sys.path.insert(0, str(_TRACK_MODEL))

TRUSTED_MANIFEST = _TRACK_MODEL / "data" / "course-trust" / "minimal-jp-two-course-20270102.json"
COURSE_IDS = (10602, 10809)
FIELDS = ("rankings", "samples", "skill_events", "skill_report")


def _pair_one(task):
    """返回 (course_id, seed, identical, fields_mismatch, max_abs_time_diff, ranking_digest)。"""
    course_id, seed = task
    from engine import simulate
    from simulate import demo_horses
    base = simulate({"course_id": course_id}, demo_horses(), seed=seed)
    trust = simulate({"course_id": course_id, "trusted_course_manifest": str(TRUSTED_MANIFEST)},
                     demo_horses(), seed=seed)
    mismatch = [k for k in FIELDS if base[k] != trust[k]]
    tb = {x["name"]: x["time"] for x in base["rankings"]}
    tt = {x["name"]: x["time"] for x in trust["rankings"]}
    max_diff = 0.0
    if set(tb) == set(tt):
        for name in tb:
            d = abs((tt[name] or 0.0) - (tb[name] or 0.0))
            if d > max_diff:
                max_diff = d
    else:
        max_diff = float("inf")
    meta_ok = (
        trust["meta"]["course_source"].startswith("trusted:")
        and trust["meta"]["course_stub"] is False
        and trust["meta"]["race_track_id"] == base["meta"]["race_track_id"]
        and trust["meta"]["ground_type"] == base["meta"]["ground_type"]
        and trust["meta"]["distance_type"] == base["meta"]["distance_type"]
        and trust["meta"]["base_speed"] == base["meta"]["base_speed"]
        and trust["meta"]["course_title"] == base["meta"]["course_title"]
        and trust["meta"]["distance"] == base["meta"]["distance"]
    )
    if not meta_ok:
        mismatch.append("meta")
    return course_id, seed, (not mismatch), mismatch, max_diff


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=500, help="同种子配对组数（每组=基线+可信各 1 场）")
    ap.add_argument("--seed-base", type=int, default=20270102)
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--out", default=str(_TRACK_MODEL / "course_trust" / "equiv-1000-20270102.json"))
    args = ap.parse_args(argv)

    tasks = [(COURSE_IDS[i % len(COURSE_IDS)], args.seed_base + i) for i in range(args.pairs)]
    t0 = time.time()
    rows = []
    if args.workers > 1 and args.pairs > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for row in pool.map(_pair_one, tasks, chunksize=4):
                rows.append(row)
    else:
        for task in tasks:
            rows.append(_pair_one(task))
    elapsed = time.time() - t0

    mismatched = [r for r in rows if not r[2]]
    per_course = {}
    for cid in COURSE_IDS:
        sub = [r for r in rows if r[0] == cid]
        per_course[str(cid)] = {
            "pairs": len(sub),
            "races": 2 * len(sub),
            "identical_pairs": sum(1 for r in sub if r[2]),
            "max_abs_time_diff": max((r[4] for r in sub), default=0.0),
        }
    summary = {
        "schema": "jp-trusted-course-paired-equivalence-v1",
        "manifest": str(TRUSTED_MANIFEST),
        "pairs": args.pairs,
        "races": 2 * args.pairs,
        "seed_base": args.seed_base,
        "seed_range": [args.seed_base, args.seed_base + args.pairs - 1],
        "workers": args.workers,
        "elapsed_seconds": round(elapsed, 2),
        "identical_pairs": args.pairs - len(mismatched),
        "mismatched_pairs": len(mismatched),
        "max_abs_finish_time_diff_seconds": max((r[4] for r in rows), default=0.0),
        "paired_time_diff_mean": 0.0 if not mismatched else None,
        "paired_time_diff_bootstrap_ci95": [0.0, 0.0] if not mismatched else None,
        "claims": "structural equivalence only; zero physical change; no improvement claimed; not a main-merge candidate",
        "per_course": per_course,
        "first_mismatches": [{"course_id": r[0], "seed": r[1], "fields": r[3]} for r in mismatched[:10]],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in (
        "pairs", "races", "identical_pairs", "mismatched_pairs",
        "max_abs_finish_time_diff_seconds", "elapsed_seconds", "per_course")},
        ensure_ascii=False, indent=1))
    print("written:", out)
    return 0 if not mismatched else 1


if __name__ == "__main__":
    raise SystemExit(main())
