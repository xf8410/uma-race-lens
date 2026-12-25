#!/usr/bin/env python3
"""第二轮校准：>1200 折半机制 + opt-in 机制开关的同构成消融。

背景见 ENGINE-RERUN-FIRST.md（偏快 1.05s）。本脚本只读真实包，
产出只用 runner_index。变体（同构成、同 20 seed）：
  base       现引擎默认
  half       cfg stat_half_over1200（原始属性>1200 折半→干劲→绿技能）
  base_mech  base + conserve_power/extra_spurt/compete_before_spurt
             （真实包 type6/12/8 全员/39 条证明机制在场，引擎默认关）
  half_mech  half + 同上三机制
真实进程曲线用事件 startDistance（精确距离坐标），不用帧 pos
（帧 pos 冲线 2338-2462m 非赛道距离，见报告）。
用法：python3 validation/engine_calib_second.py --package 回放包.json [--seeds 20] [--procs 4]
包格式见 engine_rerun_first.py；赛道取包内 course_set_id，没有时用 --course-id。
"""
import argparse
import collections
import json
import os
import statistics
import struct
import sys
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "validation"))
import engine_rerun_first as er  # noqa: E402

CHECKPOINTS = [15, 30, 45, 60, 75, 90, 100, 105]
VARIANTS = {
    "base": {"stat_half_over1200": False},
    "default": {},
    "half": {"stat_half_over1200": True},
    "base_mech": {"stat_half_over1200": False, "conserve_power": True, "extra_spurt": True,
                  "compete_before_spurt": True},
    "half_mech": {"stat_half_over1200": True, "conserve_power": True,
                  "extra_spurt": True, "compete_before_spurt": True},
    "half_mech_wizraw": {"stat_half_over1200": True, "conserve_power": True,
                         "extra_spurt": True, "compete_before_spurt": True,
                         "wiz_buff_raw_wiz": True},
}
_HORSES = None
_CFG = None


def decode_events_full(buf):
    """事件全字段（payload 尾 startDistance，见 POSITION-EVENTS-FIRST §2）。"""
    words = [struct.unpack_from("<I", buf, i * 4)[0] for i in range(10)]
    n, fcount, fsize = words[3], words[6], words[7]
    off = 40 + fcount * fsize + 32
    for _ in range(n):
        off += 31
        _z, cnt = struct.unpack_from("<II", buf, off)
        off += 8 + cnt * 5
    _head, ev_count = struct.unpack_from("<II", buf, off)
    off += 8
    events = []
    for _ in range(ev_count):
        ln = struct.unpack_from("<H", buf, off)[0]
        pl = buf[off + 2:off + 2 + ln]
        off += 2 + ln
        pc = pl[5]
        events.append({
            "time": struct.unpack_from("<f", pl, 0)[0],
            "type": pl[4],
            "runner_index": struct.unpack_from("<I", pl, 6)[0],
            "skill_id": struct.unpack_from("<I", pl, 10)[0] if pc >= 2 else None,
            "start_distance": struct.unpack_from("<f", pl, 7 + 4 * pc)[0],
        })
    assert off == len(buf)
    return events


def real_events(buf, dec):
    """技能/机制事件。日服布局自带发动距离；国服布局没有，按帧位置插值。"""
    if dec["events"] is None:
        return decode_events_full(buf)
    times = [t for t, _ in dec["frames"]]
    pos = [[hs[k][0] for _, hs in dec["frames"]] for k in range(len(dec["results"]))]
    return [{"time": e["time_sec"], "type": e["type_raw"], "runner_index": e["runner_index"],
             "skill_id": e["skill_id"],
             "start_distance": er.interp(times, pos[e["runner_index"]], e["time_sec"])}
            for e in dec["events"]]


def _init(horses, cfg):
    global _HORSES, _CFG
    _HORSES, _CFG = horses, cfg


def _run(task):
    variant, seed = task
    from engine import simulate
    cfg = dict(_CFG, **VARIANTS[variant])
    res = simulate(cfg, _HORSES, seed=seed)
    samples = res["samples"]
    stimes = [s["time"] for s in samples]
    per = {}
    for row in res["rankings"]:
        k = int(row["name"].replace("runner", ""))
        per[k] = {"rank": row["rank"], "time": row["time"],
                  "hp_max": row["hp_max"], "hp_left": row["hp_left"],
                  "skills_fired": row["skills_fired"],
                  "temptation": row["temptation"],
                  "extra_spurt": row["extra_spurt"],
                  "conserve_released": row["conserve_released"]}
    for k in range(len(_HORSES)):
        hp = [s["horses"][k]["hp"] for s in samples]
        spd = [s["horses"][k]["speed"] for s in samples]
        pos = [s["horses"][k]["pos"] for s in samples]
        per[k]["speed_peak"] = round(max(spd), 2)
        per[k]["blocked_sec"] = round(
            sum(1 for s in samples if s["horses"][k]["blocked"]) * 0.2, 2)
        per[k]["hp_at_finish"] = round(
            er.interp(stimes, hp, per[k]["time"] or stimes[-1]), 1)
        per[k]["mode_frac"] = {
            m: round(sum(1 for s in samples
                         if s["horses"][k]["mode"] == m) / len(samples), 3)
            for m in ("speedup", "paceup", "paceup_ex", "pasedown")}
        per[k]["_cp"] = {str(cp): {
            "hp": er.interp(stimes, hp, cp),
            "speed": er.interp(stimes, spd, cp),
            "pos": er.interp(stimes, pos, cp)} for cp in CHECKPOINTS}
    events = [{"runner_index": int(e["horse"].replace("runner", "")),
               "skill_id": e.get("skill_id"), "time": e["time"]}
              for e in res["skill_events"] if e.get("type") == "skill"]
    return {"variant": variant, "seed": seed,
            "per_runner": [per[k] for k in sorted(per)],
            "skill_events": events,
            "stub_hits": res["meta"]["stub_hits"]}


def mean_sd(xs):
    return {"mean": round(statistics.mean(xs), 3),
            "sd": round(statistics.pstdev(xs), 3) if len(xs) > 1 else 0.0}


def main():
    global _HORSES, _CFG
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default=er.DEFAULT_PKG)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--course-id", type=int, default=None, help="包内没有赛道时必填")
    ap.add_argument("--out", default=os.path.join(
        ROOT, "validation", "engine-calib-second-summary.json"))
    ap.add_argument("--only", default=None, help="逗号分隔变体子集，合并进已有 summary")
    args = ap.parse_args()

    if not os.path.isfile(args.package):
        ap.error(f"找不到真实回放包 {args.package}，请用 --package 指定")
    rri, rows, buf = er.load_package(args.package)
    base_seed = int(rri["random_seed"])
    dec = er.decode_real_scenario(buf)
    real = er.real_metrics(dec, CHECKPOINTS)
    horses, composition = er.build_horses(rows, rri.get("single_mode"))
    events_full = real_events(buf, dec)
    n = len(horses)
    course_id = args.course_id or rri.get("course_id")
    if not course_id:
        ap.error("包内没有赛道，请用 --course-id 指定")
    from engine import simulate
    from engine.course import load_course
    course = load_course({"course_id": int(course_id)})
    if course.stub:
        ap.error(f"courses.json 中没有赛道 {course_id}")
    dist = course.distance

    # 真实距离曲线（事件 startDistance + 冲线点）
    real_dist_cp = {}
    for cp in CHECKPOINTS:
        lead = 0.0
        for k in range(n):
            pts = [(0.0, 0.0)] + sorted(
                (e["time"], e["start_distance"]) for e in events_full
                if e["runner_index"] == k and e["time"] > 0)
            pts.append((real["per_runner"][k]["sim_time"], dist))
            # 去重保单调（同 t 取大距离）
            xs, ys = [], []
            for t, d in pts:
                if xs and t <= xs[-1]:
                    ys[-1] = max(ys[-1], d)
                else:
                    xs.append(t)
                    ys.append(max(d, ys[-1] if ys else 0.0))
            lead = max(lead, er.interp(xs, ys, cp))
        real_dist_cp[str(cp)] = round(lead, 1)

    # HP 初值解析拟合：0.8*(half(面板耐力)*干劲+绿耐力)*跑法系数+距离
    # 绿耐力由 base 引擎 hp_max 反推（面板*干劲+绿），取整到 0/40/60 档
    coef = {1: 0.95, 2: 0.89, 3: 1.0, 4: 0.995}
    mot = {1: 0.96, 2: 0.98, 3: 1.0, 4: 1.02, 5: 1.04}
    _CFG = {"course_id": int(course_id),
            "ground_condition": int(rri["ground_condition"]),
            "weather": int(rri["weather"]), "season": int(rri["season"]),
            "sample_every_ticks": 3}
    base = simulate(dict(_CFG, **VARIANTS["base"]), horses, seed=base_seed)
    eng_hp = {r["name"]: r["hp_max"] for r in base["rankings"]}
    hp_fit = []
    for c in composition:
        k, st = c["runner_index"], c["style"]
        stam = c["stats"]["stamina"]
        m = mot[c["motivation"]]
        green = round((eng_hp[f"runner{k}"] - dist) / (0.8 * coef[st]) - stam * m)
        half = stam if stam <= 1200 else 1200 + (stam - 1200) / 2
        pred = 0.8 * (half * m + green) * coef[st] + dist
        hp_fit.append({"runner_index": k, "style": st, "stamina_panel": stam,
                       "motivation": c["motivation"], "green_stamina": green,
                       "real_hp_initial": real["per_runner"][k]["hp_initial"],
                       "pred_hp_initial": round(pred, 1),
                       "err": round(pred - real["per_runner"][k]["hp_initial"], 1)})

    _HORSES = horses
    sel = args.only.split(",") if args.only else list(VARIANTS)
    tasks = [(v, base_seed + i) for v in sel for i in range(args.seeds)]
    runs = []
    with Pool(args.procs, initializer=_init, initargs=(horses, _CFG)) as pool:
        for i, r in enumerate(pool.imap_unordered(_run, tasks, chunksize=1), 1):
            runs.append(r)
            print(f"progress {i}/{len(tasks)} {r['variant']} seed={r['seed']}",
                  flush=True)

    # 真实主动技能对（同第一轮口径）
    from engine import skills as sk
    passive_ids = set()
    for h in horses:
        for s in h["skills"]:
            if sk.is_passive(sk.normalize_skill(s, dist, set())):
                passive_ids.add(s.get("id"))
    real_active = [e for e in events_full
                   if e["type"] == 3 and e["skill_id"] not in passive_ids]
    real_pairs = {(e["runner_index"], e["skill_id"]) for e in real_active}
    real_first = {}
    for e in sorted(real_active, key=lambda e: e["time"]):
        real_first.setdefault((e["runner_index"], e["skill_id"]), e["time"])

    out = {"seeds": args.seeds, "base_seed": base_seed,
           "real": {
               "winner_runner": min(real["per_runner"],
                                    key=lambda p: p["rank"])["runner_index"],
               "winner_time": min(p["sim_time"] for p in real["per_runner"]),
               "spread": round(max(p["sim_time"] for p in real["per_runner"])
                               - min(p["sim_time"] for p in real["per_runner"]), 3),
               "per_runner": [{kk: p[kk] for kk in
                               ("runner_index", "rank", "sim_time", "hp_initial",
                                "hp_at_finish_interp", "speed_peak_mps",
                                "blocked_frames", "blocked_sec_est")}
                              for p in real["per_runner"]],
               "leader_dist_cp_event": real_dist_cp,
               "leader_pos_cp_framepos": {str(cp): real["curves"][str(cp)]["leader_pos"]
                                          for cp in CHECKPOINTS},
               "hp_mean_cp": {str(cp): real["curves"][str(cp)]["hp_mean"]
                              for cp in CHECKPOINTS},
               "speed_mean_cp": {str(cp): real["curves"][str(cp)]["speed_mean"]
                                 for cp in CHECKPOINTS},
               "hp_finish_mean": round(statistics.mean(
                   p["hp_at_finish_interp"] for p in real["per_runner"]), 1),
               "blocked_sec_total_est": round(sum(
                   p["blocked_sec_est"] for p in real["per_runner"]), 1),
               "active_skill_events": len(real_active)},
           "hp_fit": hp_fit,
           "variants": {}}
    for v in sel:
        vr = [r for r in runs if r["variant"] == v]
        winners = [min(r["per_runner"], key=lambda p: p["time"]) for r in vr]
        winner_idx = [r["per_runner"].index(w) for r, w in zip(vr, winners)]
        recalls, jaccards, within2, ev_counts = [], [], [], []
        for r in vr:
            ep = {(e["runner_index"], e["skill_id"]) for e in r["skill_events"]}
            recalls.append(len(real_pairs & ep) / max(1, len(real_pairs)))
            jaccards.append(len(real_pairs & ep) / max(1, len(real_pairs | ep)))
            ev_counts.append(len(r["skill_events"]))
            eng_first = {}
            for e in sorted(r["skill_events"], key=lambda e: e["time"]):
                eng_first.setdefault((e["runner_index"], e["skill_id"]), e["time"])
            diffs = [eng_first[p] - real_first[p] for p in real_pairs & ep
                     if real_first[p] > 0]
            within2.append(sum(1 for d in diffs if abs(d) <= 2) / max(1, len(diffs)))
        per = {}
        for k in range(n):
            rows = [r["per_runner"][k] for r in vr]
            per[str(k)] = {
                "rank_mean": round(statistics.mean(x["rank"] for x in rows), 2),
                "p_rank1": round(sum(1 for x in rows if x["rank"] == 1) / len(rows), 2),
                "time": mean_sd([x["time"] for x in rows]),
                "time_diff_vs_real": round(
                    statistics.mean(x["time"] for x in rows)
                    - real["per_runner"][k]["sim_time"], 2),
                "hp_max": rows[0]["hp_max"],
                "hp_at_finish": mean_sd([x["hp_at_finish"] for x in rows]),
                "speed_peak": mean_sd([x["speed_peak"] for x in rows]),
                "blocked_sec": mean_sd([x["blocked_sec"] for x in rows]),
                "mode_frac_mean": {m: round(statistics.mean(
                    x["mode_frac"][m] for x in rows), 3)
                    for m in rows[0]["mode_frac"]}}
        out["variants"][v] = {
            "cfg_overrides": VARIANTS[v],
            "winner_counts": dict(collections.Counter(winner_idx)),
            "winner_time": mean_sd([w["time"] for w in winners]),
            "spread": mean_sd([max(p["time"] for p in r["per_runner"])
                               - min(p["time"] for p in r["per_runner"]) for r in vr]),
            "per_runner": per,
            "hp_finish_mean": round(statistics.mean(
                p["hp_at_finish"] for r in vr for p in r["per_runner"]), 1),
            "blocked_sec_total": mean_sd([
                sum(p["blocked_sec"] for p in r["per_runner"]) for r in vr]),
            "temptation_per_race": mean_sd([
                sum(1 for p in r["per_runner"] if p["temptation"]) for r in vr]),
            "extra_entered_per_race": mean_sd([
                sum(1 for p in r["per_runner"] if p["extra_spurt"]) for r in vr]),
            "conserve_released_per_race": mean_sd([
                sum(1 for p in r["per_runner"] if p["conserve_released"])
                for r in vr]),
            "skill_events": mean_sd(ev_counts),
            "skill_recall": mean_sd(recalls),
            "skill_jaccard": mean_sd(jaccards),
            "skill_time_within2s": mean_sd(within2),
            "leader_pos_cp": {str(cp): round(statistics.mean(
                max(r["per_runner"][k]["_cp"][str(cp)]["pos"] for k in range(n))
                for r in vr), 1) for cp in CHECKPOINTS},
            "hp_mean_cp": {str(cp): round(statistics.mean(
                statistics.mean(r["per_runner"][k]["_cp"][str(cp)]["hp"]
                                for k in range(n)) for r in vr), 1)
                for cp in CHECKPOINTS},
            "speed_mean_cp": {str(cp): round(statistics.mean(
                statistics.mean(r["per_runner"][k]["_cp"][str(cp)]["speed"]
                                for k in range(n)) for r in vr), 2)
                for cp in CHECKPOINTS},
            "stub_hits_seed0": vr[0]["stub_hits"]}
    if args.only:
        prev_path = args.out
        if os.path.isfile(prev_path):
            prev = json.load(open(prev_path, encoding="utf-8"))
            prev["variants"].update(out["variants"])
            out = prev
    text = json.dumps(out, ensure_ascii=False, indent=1)
    for bad in er.FORBIDDEN_SUBSTRINGS:
        assert bad not in text, bad
    path = args.out
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print("wrote", path)
    for v, d in out["variants"].items():
        print(v, "winner", d["winner_counts"], "wtime", d["winner_time"],
              "spread", d["spread"]["mean"], "hp_fin", d["hp_finish_mean"],
              "blocked", d["blocked_sec_total"]["mean"],
              "recall", d["skill_recall"]["mean"],
              "within2", d["skill_time_within2s"]["mean"],
              "extra", d["extra_entered_per_race"]["mean"],
              "conserve", d["conserve_released_per_race"]["mean"])
    print("real leader_dist_cp", real_dist_cp)
    print("real leader_framepos_cp", out["real"]["leader_pos_cp_framepos"])
    for v, d in out["variants"].items():
        print(v, "leader_cp", d["leader_pos_cp"])


if __name__ == "__main__":
    main()
