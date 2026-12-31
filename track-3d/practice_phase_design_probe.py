"""P14：同距离跨赛道 + 柔性冲刺阶段控制，复核曲率-速度关系。

P13 已证明仅 |k| / 只用 200m 残差会得到假的负系数。P14 进一步用：
  1) 相对 each horse 的 `last_spurt_start_distance_m` 的 6 个阶段区间；
  2) 归一化距离的五次多项式（u..u5）；
  3) 速度/减益技能激活数；
  4) 同距离+同地面（turf/dirt）分组，只在 >=2 条赛道的组内比较曲率。

模型 M1 仅 |k|；M2 +phase bins；M3 +phase bins+五次距离；M4 +技能。
同时输出逐赛道与逐距离组（同距离同地面）的 |k| 系数符号。

用法：
  python track-3d/practice_phase_design_probe.py \
    --index .../jp-practice-1000-20261225/index.jsonl \
    --names skill_names_47.json [--all-courses] [--limit N] [--out out.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import zlib
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import practice_batch_probe as pbp


def phase_bins(last, pos):
    x = pos - last
    # 6 个 indicator；参考区间为 x < -400
    return [
        1.0 if -400.0 <= x < -200.0 else 0.0,
        1.0 if -200.0 <= x < 0.0 else 0.0,
        1.0 if 0.0 <= x < 100.0 else 0.0,
        1.0 if 100.0 <= x < 200.0 else 0.0,
        1.0 if 200.0 <= x < 400.0 else 0.0,
        1.0 if x >= 400.0 else 0.0,
    ]


FEATS = (
    ["ak"]
    + ["ph0", "ph1", "ph2", "ph3", "ph4", "ph5"]
    + ["u", "u2", "u3", "u4", "u5"]
    + ["ns", "nd"]
)


def run(args):
    index_path = Path(args.index)
    items = [json.loads(l) for l in open(index_path, encoding="utf-8")]
    if args.limit:
        items = items[:args.limit]
    names = json.load(open(args.names, encoding="utf-8")) if args.names else {}
    mapping = json.load(open(pbp.MAPPING, encoding="utf-8"))
    geom = pbp.load_geometry(mapping, unique_only=not args.all_courses)
    # 同距离同地面分组
    selected = []
    group_courses = defaultdict(set)
    for item in items:
        cid = item["course_set"]
        if cid not in geom:
            continue
        g = (int(item["distance"]), item.get("ground", ""))
        group_courses[g].add(cid)
        selected.append((item, g))
    valid_groups = {g for g, cs in group_courses.items() if len(cs) >= 2}
    if args.groups_only:
        selected = [(item, g) for item, g in selected if g in valid_groups]
    print(f"index={index_path} selected_races={len(selected)} "
          f"courses={len({it['course_set'] for it, _ in selected})} "
          f"groups_with>=2courses={len(valid_groups)} unique_only={not args.all_courses}")

    def new_acc(names_list):
        return pbp.Accum(names_list)

    pooled = {
        "M1": new_acc(["ak"]),
        "M2": new_acc(["ak"] + ["ph0", "ph1", "ph2", "ph3", "ph4", "ph5"]),
        "M3": new_acc(["ak"] + ["ph0", "ph1", "ph2", "ph3", "ph4", "ph5"]
                      + ["u", "u2", "u3", "u4", "u5"]),
        "M4": new_acc(FEATS),
    }
    per_group = defaultdict(lambda: {"M2": new_acc(["ak"] + ["ph0", "ph1", "ph2", "ph3", "ph4", "ph5"]),
                                     "M4": new_acc(FEATS)})
    per_course = defaultdict(lambda: {"M2": new_acc(["ak"] + ["ph0", "ph1", "ph2", "ph3", "ph4", "ph5"]),
                                       "M4": new_acc(FEATS)})
    stats = Counter()
    errors = []
    t0 = time.time()
    for ri, (item, g) in enumerate(selected):
        pkt = Path(args.index).parent / item["file"]
        cid = item["course_set"]
        gm = geom[cid]
        D = gm["D"]
        try:
            doc = pbp.unpack_msgpack(pkt.read_bytes())
            inp, scen = pbp.decoder.parse_race_result(doc)
            rep = pbp.decoder.decode_scenario(scen, inp)
        except Exception as e:  # noqa
            errors.append((pkt.name, repr(e)))
            continue
        stats["races"] += 1
        frames = rep["frames"]
        nh = len(frames[0]["horses"]) if frames else 0
        results = rep.get("results") or []
        res_by_idx = {int(r.get("runner_index", i)): r for i, r in enumerate(results)}
        if len(res_by_idx) != nh:
            res_by_idx = {i: r for i, r in enumerate(results)}
        evs_by_h = [[] for _ in range(nh)]
        for e in rep.get("events") or []:
            hi = e.get("runner_index")
            st = e.get("start_distance_m")
            if hi is None or not (0 <= hi < nh) or st is None:
                continue
            try:
                st = float(st)
                en = float(e.get("finish_distance_m")) if e.get("finish_distance_m") is not None \
                    else st + 100.0
            except (TypeError, ValueError):
                continue
            if en <= st:
                en = st + 100.0
            cc = pbp.classify(names, e.get("skill_id", ""))
            if cc in ("speed", "debuff"):
                evs_by_h[hi].append((st, en, cc))
        for hi in range(nh):
            r = res_by_idx.get(hi, {})
            last = r.get("last_spurt_start_distance_m")
            if last is None:
                stats["skip_no_last"] += 1
                continue
            last = float(last)
            if last <= 0.0 or last > D:
                stats["skip_bad_last"] += 1
                continue
            evs = evs_by_h[hi]
            rows = []
            for f in frames:
                h = f["horses"][hi]
                pos = h.get("pos_m")
                if pos is None or pos < 40.0 or pos > D - 40.0:
                    continue
                sp = h.get("speed_mps_inferred")
                if sp is None:
                    continue
                ak = abs(pbp.interp(gm["s"], gm["k1"], pos / D * gm["L"]))
                u = pos / D
                pb = phase_bins(last, pos)
                ns = 0
                nd = 0
                for a, b, cc in evs:
                    if a <= pos <= b:
                        if cc == "speed":
                            ns += 1
                        elif cc == "debuff":
                            nd += 1
                vals = {
                    "ak": ak, "ph0": pb[0], "ph1": pb[1], "ph2": pb[2],
                    "ph3": pb[3], "ph4": pb[4], "ph5": pb[5],
                    "u": u, "u2": u * u, "u3": u ** 3,
                    "u4": u ** 4, "u5": u ** 5,
                    "ns": float(ns), "nd": float(nd),
                }
                rows.append((float(sp), vals))
            if len(rows) < 2:
                continue
            stats["horses"] += 1
            stats["rows"] += len(rows)
            for key, acc in pooled.items():
                acc.add_horse([(y, [v[n] for n in acc.names]) for y, v in rows])
            for key in ("M2", "M4"):
                acc = per_group[g][key]
                acc.add_horse([(y, [v[n] for n in acc.names]) for y, v in rows])
                acc = per_course[cid][key]
                acc.add_horse([(y, [v[n] for n in acc.names]) for y, v in rows])
        if (ri + 1) % 100 == 0:
            print(f"  progress {ri + 1}/{len(selected)} races={stats['races']} "
                  f"horses={stats['horses']} elapsed={time.time() - t0:.1f}s")
            sys.stdout.flush()

    print(f"\nraces={stats['races']} horses={stats['horses']} rows={stats['rows']} "
          f"skip_no_last={stats['skip_no_last']} skip_bad_last={stats['skip_bad_last']} "
          f"errors={len(errors)}")
    if errors:
        print("errors sample", errors[:5])
    print("\n== pooled within-horse OLS（y=speed）")
    for key in ("M1", "M2", "M3", "M4"):
        acc = pooled[key]
        beta, r2 = acc.fit()
        print(f"  {key}: n={acc.n_rows} horses={acc.n_horses} R2={r2:.3f} "
              f"|k|={beta[0]:+.3f}  " +
              " ".join(f"{n}={b:+.3f}" for n, b in zip(acc.names[1:], beta[1:])))

    print("\n== 逐赛道 M2 / M4 的 |k| 系数")
    course_rows = []
    for cid in sorted(per_course):
        a2, a4 = per_course[cid]["M2"], per_course[cid]["M4"]
        b2, _ = a2.fit()
        b4, _ = a4.fit()
        course_rows.append((cid, geom[cid]["title"], a2.n_rows, b2[0], b4[0]))
        print(f"  {cid} {geom[cid]['title']} n={a2.n_rows}: M2={b2[0]:+.3f} M4={b4[0]:+.3f}")
    for i, lab in ((3, "M2"), (4, "M4")):
        vals = [r[i] for r in course_rows]
        print(f"  {lab}: 负系数赛道 {sum(1 for v in vals if v < 0)}/{len(vals)}，"
              f"中位={statistics.median(vals):+.3f}")

    print("\n== 同距离+同地面组 M2 / M4 的 |k| 系数")
    group_rows = []
    for g in sorted(per_group):
        a2, a4 = per_group[g]["M2"], per_group[g]["M4"]
        b2, _ = a2.fit()
        b4, _ = a4.fit()
        group_rows.append((f"{g[0]}m/{g[1]}", a2.n_rows, b2[0], b4[0]))
        print(f"  {g[0]}m/{g[1]} n={a2.n_rows}: M2={b2[0]:+.3f} M4={b4[0]:+.3f}")
    print(f"  组数={len(group_rows)}；M2 负系数 {sum(1 for r in group_rows if r[2] < 0)}/len；"
          f"M4 负系数 {sum(1 for r in group_rows if r[3] < 0)}/{len(group_rows)}")

    out = {
        "stats": dict(stats), "errors": errors[:20],
        "pooled": {k: {"names": v.names, "beta": v.fit()[0], "r2": v.fit()[1],
                       "n_rows": v.n_rows, "n_horses": v.n_horses}
                   for k, v in pooled.items()},
        "per_course": [{"course_id": c, "title": t, "n_rows": n,
                        "M2_ak": m2, "M4_ak": m4}
                       for c, t, n, m2, m4 in course_rows],
        "per_group": [{"group": g, "n_rows": n, "M2_ak": m2, "M4_ak": m4}
                      for g, n, m2, m4 in group_rows],
    }
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print("written", args.out)


def main():
    pa = argparse.ArgumentParser()
    pa.add_argument("--index", required=True)
    pa.add_argument("--names", default="")
    pa.add_argument("--limit", type=int, default=0)
    pa.add_argument("--all-courses", action="store_true")
    pa.add_argument("--groups-only", action="store_true", default=True)
    pa.add_argument("--out", default="")
    args = pa.parse_args()
    run(args)


if __name__ == "__main__":
    main()
