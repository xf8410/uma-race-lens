#!/usr/bin/env python3
"""缺失技能合成判别 + 矩阵补格（MISSING-SYNTHETIC.md 的可复现脚本）。

范围（任务口径）：外道超越 is_behind_in 14 技能/16 处、前列突围
behind_near_lane_time_set1 2 技能/2 处、全力冲刺 is_run_at_full_speed
2 技能/2 处、绿计数 activate_count_param_skill 1 技能/1 处；
合计 19 条技能记录、21 处条件出现（=21 个分支单元）。
注意与「真阻塞 4 键」（is_behind_in / remain_distance_viewer_id /
popularity_top / activate_count_param_skill，见 SKILL-4KEYS-HACHIMI.md）
不是同一分组：本线 behind_near 已有推断实现、is_run_at_full_speed
为 opt-in，另两键仍恒 False。

三部分：
 A 合成 episode 网格：确定性几何/计数网格上扫候选假设（判定对象 ×
   横向阈值区间 × 纵向窗口等），给出触发覆盖率与假设间分歧率，
   即真实采集应瞄准的判别区。网格均匀覆盖是设计量，不是真实
   发生率；合成阈值不冒充真实阈值。
 B 矩阵补格：沿用 matrix.py 协议（8 代表赛道、焦点属性、固定
   8 对手、5 seed CRN 配对），把 21 个分支单元逐个注入其合法格
   （多数从未进过矩阵池），假设轴经引擎 cfg
   hypothesis_missing_keys（默认关）注入；default 变体即现行口径。
 C 合成引擎 episode：代表技在人为构成（外道保持填充技、绿技
   填充计数、全开开关）下扫假设轴，看发动/Δ 对假设的敏感性。

Δ 用时为模型内相对量，非真实胜率。发动 force=True 关发动率抽签
（与矩阵同口径），期望另乘发动率时须标注。
"""
import collections, copy, itertools, json, os, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import matrix as mx  # noqa: E402
import exhaustive as ex  # noqa: E402

SEEDS = list(range(5))
KEYS = ["is_behind_in", "behind_near_lane_time_set1",
        "is_run_at_full_speed", "activate_count_param_skill"]
KEY_LABEL = {"is_behind_in": "外道超越", "behind_near_lane_time_set1": "前列突围",
             "is_run_at_full_speed": "全力冲刺",
             "activate_count_param_skill": "绿计数"}

# ---------------------------------------------------------------- A 网格
def part_a():
    out = {}
    # A1 is_behind_in：episode = 一次最终弯超越几何。
    # 变量：被超越马相对焦点 (lane_diff=焦点lane-对方lane 道宽, gap m)、
    # 名次后一名是否为被超越马本身（否则其 lane_diff/gap 另取）、
    # 是否另有任意后方内侧马。假设：对象 × lane_delta × window。
    hyps_a1 = [
        ("behind1/符号/∞", "behind1", 0.0, float("inf")),
        ("behind1/δ0.1/W5", "behind1", 0.1, 5.0),
        ("behind1/δ0.2/W2.5", "behind1", 0.2, 2.5),
        ("any/符号/∞", "any_behind", 0.0, float("inf")),
        ("any/δ0.1/W5", "any_behind", 0.1, 5.0),
        ("overtaken/符号/∞", "overtaken", 0.0, float("inf")),
        ("overtaken/δ0.1/W5", "overtaken", 0.1, 5.0),
        ("overtaken/δ0.2/W2.5", "overtaken", 0.2, 2.5),
        ("overtaken/δ0.3/W2.5", "overtaken", 0.3, 2.5),
    ]
    episodes = []
    for ld in [x / 20 for x in range(-6, 13)]:        # -0.30..0.60 道宽
        for gap in (0.0, 1.0, 2.5, 5.0, 10.0, 20.0):
            for behind1_same in (True, False):
                for b_ld, b_gap in (((ld, gap),) if behind1_same else
                                    ((-0.2, 1.0), (0.0, 1.0), (0.2, 5.0))):
                    for extra_inside in (False, True):
                        episodes.append((ld, gap, b_ld, b_gap, extra_inside))
    def trig_a1(ep, obj, delta, win):
        ld, gap, b_ld, b_gap, extra = ep
        if obj == "overtaken":
            return gap <= win and ld > delta
        if obj == "behind1":
            return b_gap <= win and b_ld > delta
        return (b_gap <= win and b_ld > delta) or extra or \
               (gap <= win and ld > delta)
    res_a1, preds = {}, {}
    for name, obj, delta, win in hyps_a1:
        p = [trig_a1(ep, obj, delta, win) for ep in episodes]
        preds[name] = p
        res_a1[name] = round(sum(p) / len(p), 4)
    dis_a1 = {}
    for a, b in itertools.combinations(preds, 2):
        d = sum(x != y for x, y in zip(preds[a], preds[b])) / len(episodes)
        if d >= 0.05:
            dis_a1[f"{a} vs {b}"] = round(d, 4)
    out["A1_is_behind_in"] = {
        "episodes": len(episodes), "trigger_coverage": res_a1,
        "pairwise_disagreement_ge5pct": dis_a1,
        "grid": "被超越马 lane_diff -0.30..0.60道宽(步0.05) × gap{0,1,2.5,5,10,20}m "
                "× 后一名同/异马 × 另有内侧后方马有/无，均匀网格"}
    # A2 behind_near_lane_time_set1：身后马 (gap, |lane_diff|) 持续 dur 秒，
    # 计时>=1s 触发。假设 (Distance, LaneDistance)：现行推断 (5,0.15)、
    # 近邻参数 (2.5,0.0556)、宽松 (10,0.416) 等，数值取自 paramdefine
    # 邻近参数组，仅作区间端点候选、非实测。
    hyps_a2 = [("D2.5/L0.0556(近邻组)", 2.5, 0.0556),
               ("D5/L0.15(现行推断)", 5.0, 0.15),
               ("D5/L0.25", 5.0, 0.25),
               ("D7.5/L0.15", 7.5, 0.15),
               ("D10/L0.416(宽松端)", 10.0, 0.416)]
    eps2 = [(g / 2, l / 40, dur) for g in range(0, 25)
            for l in range(0, 21) for dur in (0.5, 1.0, 1.5, 2.0)]
    res_a2, preds2 = {}, {}
    for name, D, L in hyps_a2:
        p = [dur >= 1.0 and 0 < gap <= D and ld < L for gap, ld, dur in eps2]
        preds2[name] = p
        res_a2[name] = round(sum(p) / len(p), 4)
    dis_a2 = {f"{a} vs {b}": round(
        sum(x != y for x, y in zip(preds2[a], preds2[b])) / len(eps2), 4)
        for a, b in itertools.combinations(preds2, 2)}
    out["A2_behind_near_set1"] = {
        "episodes": len(eps2), "trigger_coverage": res_a2,
        "pairwise_disagreement": dis_a2,
        "grid": "gap 0..12m(步0.5) × |lane_diff| 0..0.5道宽(步0.025) × 持续{0.5,1,1.5,2}s"}
    # A3 is_run_at_full_speed：终盘状态 episode (vel/冲刺速比, extra_active,
    # lastspurt)。假设：extra 状态 / vel_ratio 阈值 / lastspurt 状态。
    hyps_a3 = [("extra状态(现行opt-in)", lambda r, e, s: bool(e)),
               ("vel>=0.98", lambda r, e, s: r >= 0.98),
               ("vel>=0.99", lambda r, e, s: r >= 0.99),
               ("vel>=1.00", lambda r, e, s: r >= 1.00),
               ("lastspurt状态", lambda r, e, s: bool(s))]
    eps3 = [(r / 200, e, s) for r in range(188, 205)
            for e in (0, 1) for s in (0, 1)]
    res_a3, preds3 = {}, {}
    for name, fn in hyps_a3:
        p = [fn(*ep) for ep in eps3]
        preds3[name] = p
        res_a3[name] = round(sum(p) / len(p), 4)
    dis_a3 = {f"{a} vs {b}": round(
        sum(x != y for x, y in zip(preds3[a], preds3[b])) / len(eps3), 4)
        for a, b in itertools.combinations(preds3, 2)}
    out["A3_is_run_at_full_speed"] = {
        "episodes": len(eps3), "trigger_coverage": res_a3,
        "pairwise_disagreement": dis_a3,
        "grid": "vel/冲刺速 0.94..1.02(步0.005) × extra有/无 × lastspurt有/无；"
                "三状态在真实进程中相关，网格独立取值只为判别区定位"}
    # A4 activate_count_param_skill>=7：构筑 episode
    # (持有绿数, 已发动绿数, 额外被动数)。计数口径三候选。
    hyps_a4 = [("owned_green(持有属性类)", lambda og, ag, xp: og >= 7),
               ("owned_passive(持有被动类)", lambda og, ag, xp: og + xp >= 7),
               ("activated_green_log(已发动绿)", lambda og, ag, xp: ag >= 7)]
    eps4 = [(og, ag, xp) for og in range(0, 11) for ag in range(0, 11)
            for xp in (0, 2, 4)]
    res_a4, preds4 = {}, {}
    for name, fn in hyps_a4:
        p = [fn(*ep) for ep in eps4]
        preds4[name] = p
        res_a4[name] = round(sum(p) / len(p), 4)
    dis_a4 = {f"{a} vs {b}": round(
        sum(x != y for x, y in zip(preds4[a], preds4[b])) / len(eps4), 4)
        for a, b in itertools.combinations(preds4, 2)}
    out["A4_activate_count_param_skill"] = {
        "episodes": len(eps4), "trigger_coverage": res_a4,
        "pairwise_disagreement": dis_a4,
        "grid": "持有绿0..10 × 已发动绿0..10 × 额外被动{0,2,4}"}
    return out

# ---------------------------------------------------------------- 单元/变体
def branch_units(skills, ura):
    """21 个分支单元：含目标键的 (技能, 分支)。"""
    units = []
    for row in skills:
        for b in ex.branches_of(row, 2400):
            text = b["precondition"] + "&" + b["condition"]
            for k in KEYS:
                if k in text:
                    units.append({"skill_id": row["id"], "rarity": row["rarity"],
                                  "name": ura.get(row["id"]) or f"(ura无名 {row['id']})",
                                  "branch": b["index"], "key": k,
                                  "precondition": b["precondition"],
                                  "condition": b["condition"]})
    return units

def unit_cells(unit):
    """合法格：(course_id, ground, dt, style) 列表。跑法取条件指定者，
    无指定取代表跑法（外道固有/继承=差3、前列=先2、全力=先2、绿=先2/差3）。"""
    cells = []
    for ground, dt, course_id in mx.COURSES:
        if unit["key"] == "is_run_at_full_speed" and dt not in (1, 2):
            continue
        if unit["key"] == "activate_count_param_skill" and not (ground == 1 and dt in (3, 4)):
            continue
        styles = [2, 3] if unit["key"] == "activate_count_param_skill" else \
            [4] if "running_style==4" in unit["condition"] else \
            [3] if unit["key"] == "is_behind_in" else [2]
        for style in styles:
            cells.append((course_id, ground, dt, style))
    return cells

GREEN_FILLER = lambda i: {  # 合成绿填充：属性类被动，仅为计数构筑
    "id": None, "name": f"synthetic-green-{i}", "precondition": "",
    "condition": "always==1", "duration": 0, "cooldown": 5000, "force": True,
    "effects": [{"type": 1 + (i % 5), "value": 100000, "target_type": 1}]}

def variants_for(unit):
    """(变体名, cfg_extra, 条件改写 or None, 绿填充数, 基线组)"""
    k = unit["key"]
    if k == "is_behind_in":
        return [
            ("default(恒False)", {}, None, 0, "plain"),
            ("any/符号", {"hypothesis_missing_keys":
                          {"is_behind_in": {"object": "any_behind"}}}, None, 0, "plain"),
            ("overtaken/δ0.2/W2.5", {"hypothesis_missing_keys":
                          {"is_behind_in": {"object": "overtaken",
                                            "lane_delta": 0.2, "window_m": 2.5}}},
             None, 0, "plain"),
            ("upper(always代入)", {}, "always", 0, "plain"),
        ]
    if k == "behind_near_lane_time_set1":
        return [
            ("default(D5/L0.15推断)", {}, None, 0, "plain"),
            ("strict(D2.5/L0.0556)", {"hypothesis_missing_keys":
                          {"behind_near_lane_time_set1":
                           {"distance": 2.5, "lane_distance": 0.0556}}}, None, 0, "plain"),
            ("loose(D10/L0.416/any)", {"hypothesis_missing_keys":
                          {"behind_near_lane_time_set1":
                           {"distance": 10.0, "lane_distance": 0.416,
                            "object": "any_behind"}}}, None, 0, "plain"),
        ]
    if k == "is_run_at_full_speed":
        return [
            ("default(extra关)", {}, None, 0, "plain"),
            ("extra开", {"extra_spurt": True}, None, 0, "extra"),
            ("vel>=0.98", {"hypothesis_missing_keys":
                           {"is_run_at_full_speed": {"mode": "vel_ratio",
                                                     "ratio": 0.98}}}, None, 0, "plain"),
            ("vel>=1.00", {"hypothesis_missing_keys":
                           {"is_run_at_full_speed": {"mode": "vel_ratio",
                                                     "ratio": 1.0}}}, None, 0, "plain"),
        ]
    return [  # activate_count_param_skill：焦点另带 7 个合成绿填充
        ("default(恒False,+7绿)", {}, None, 7, "green7"),
        ("owned_green(+7绿)", {"hypothesis_missing_keys":
                          {"activate_count_param_skill": {"mode": "owned_green"}}},
         None, 7, "green7"),
        ("owned_passive(+7绿)", {"hypothesis_missing_keys":
                          {"activate_count_param_skill": {"mode": "owned_passive"}}},
         None, 7, "green7"),
        ("activated_green_log(+7绿)", {"hypothesis_missing_keys":
                          {"activate_count_param_skill":
                           {"mode": "activated_green_log"}}}, None, 7, "green7"),
    ]

def spec_for(unit, row, dist, ura, rewrite=None):
    b = next(x for x in ex.branches_of(row, dist) if x["index"] == unit["branch"])
    pre, cond = b["precondition"], b["condition"]
    if rewrite == "always":
        pre = pre.replace("is_behind_in==1", "always==1")
        cond = cond.replace("is_behind_in==1", "always==1")
    return {"id": row["id"], "name": ura.get(row["id"]) or f"skill{row['id']}",
            "precondition": pre, "condition": cond,
            "duration": b["duration_s"], "cooldown": b["cooldown_s"],
            "force": True,
            "effects": [{"type": e["type"], "value": e["raw_value"],
                         "target_type": e["target_type"]} for e in b["effects"]]}

# ---------------------------------------------------------------- B/C 引擎
def _run_one(task):
    """task: dict(kind, course_id, style, specs, cfg_extra, baselines)"""
    from engine import simulate
    cfg = {"course_id": task["course_id"], "temptation": False,
           "start_delay": False, "sample_every_ticks": 99999,
           "wiz_buff_types": ex.WIZ_BUFF_TYPES}
    cfg.update(task["cfg_extra"])
    deltas, fired, events_n, stub, trig = [], 0, 0, set(), []
    times = []
    for seed in SEEDS:
        r = simulate(cfg, mx.field(task["style"], copy.deepcopy(task["specs"])),
                     seed=seed)
        f = next(x for x in r["rankings"] if x["name"] == "焦点")
        times.append(f["time"])
        if task.get("baselines"):
            deltas.append(task["baselines"][str(seed)] - f["time"])
        ev = [e for e in r["skill_events"] if e.get("horse") == "焦点"
              and e.get("skill_id") == task.get("skill_id")]
        if ev:
            fired += 1
            trig += [e["pos"] for e in ev]
        events_n += len(ev)
        stub |= set(r["meta"].get("stub_hits", []))
    return {"task_id": task["task_id"], "times": [round(t, 4) for t in times],
            "deltas": [round(d, 4) for d in deltas],
            "delta_median": round(statistics.median(deltas), 4) if deltas else None,
            "delta_mean": round(statistics.mean(deltas), 4) if deltas else None,
            "fired_seeds": fired, "events": events_n,
            "trigger_pos_median": round(statistics.median(trig), 1) if trig else None,
            "stub_hits": sorted(stub)}

CACHE = os.path.join(HERE, "missing-synthetic-cache.jsonl")

def run_tasks(tasks, workers=3):
    """断点缓存：已完成 task_id 从 jsonl 恢复（脚本/引擎改动后须删缓存重跑）。"""
    out = {}
    if os.path.exists(CACHE):
        for line in open(CACHE, encoding="utf-8"):
            r = json.loads(line)
            out[r["task_id"]] = r
    todo = [t for t in tasks if t["task_id"] not in out]
    print(f"  cache命中 {len(tasks)-len(todo)}/{len(tasks)}", flush=True)
    if todo:
        with ProcessPoolExecutor(max_workers=workers) as pool, \
                open(CACHE, "a", encoding="utf-8") as cf:
            futs = {pool.submit(_run_one, t): t["task_id"] for t in todo}
            for i, fut in enumerate(as_completed(futs), 1):
                r = fut.result()
                out[r["task_id"]] = r
                cf.write(json.dumps(r, ensure_ascii=False) + "\n")
                cf.flush()
                if i % 50 == 0:
                    print(f"  ...{i}/{len(todo)}", flush=True)
    return out

def part_b(skills, ura, courses):
    units = branch_units(skills, ura)
    by_id = {r["id"]: r for r in skills}
    # 基线组：plain / extra(全开开) / green7(带7绿填充)，按格缓存
    base_tasks, base_meta = [], {}
    jobs = []
    for unit in units:
        for course_id, ground, dt, style in unit_cells(unit):
            for vname, cfg_extra, rewrite, ngreen, bgroup in variants_for(unit):
                bkey = (bgroup, course_id, style)
                if bgroup == "plain":
                    pass  # 基线复用矩阵 cells 的 baseline_times_s（同协议同seed）
                elif bkey not in base_meta:
                    base_meta[bkey] = f"base:{bgroup}:{course_id}:s{style}"
                    bspecs = [GREEN_FILLER(i) for i in range(7)] if bgroup == "green7" else []
                    bcfg = {"extra_spurt": True} if bgroup == "extra" else {}
                    base_tasks.append({"task_id": base_meta[bkey],
                                       "course_id": course_id, "style": style,
                                       "specs": bspecs, "cfg_extra": bcfg,
                                       "skill_id": None})
                jobs.append((unit, course_id, ground, dt, style,
                             vname, cfg_extra, rewrite, ngreen, bkey))
    print(f"B 基线 {len(base_tasks)} 组...", flush=True)
    base_res = run_tasks(base_tasks)
    baselines = {k: {str(s): base_res[base_meta[k]]["times"][i]
                     for i, s in enumerate(SEEDS)} for k in base_meta}
    for ground, dt, course_id in mx.COURSES:
        for style in (1, 2, 3, 4):
            cell = json.load(open(os.path.join(
                HERE, "cells", mx.cell_key(ground, dt, style) + ".json"),
                encoding="utf-8"))
            baselines[("plain", course_id, style)] = cell["baseline_times_s"]
    tasks = []
    for n, (unit, course_id, ground, dt, style,
            vname, cfg_extra, rewrite, ngreen, bkey) in enumerate(jobs):
        if vname.startswith("default") and unit["key"] != "behind_near_lane_time_set1":
            continue  # 解析行：分支恒不发动（stub/恒0），CRN配对Δ恒0，见报告

        dist = courses[course_id]["distance_m"]
        spec = spec_for(unit, by_id[unit["skill_id"]], dist, ura, rewrite)
        specs = [GREEN_FILLER(i) for i in range(ngreen)] + [spec]
        tasks.append({"task_id": f"B{n}", "course_id": course_id, "style": style,
                      "specs": specs, "cfg_extra": cfg_extra,
                      "skill_id": unit["skill_id"],
                      "baselines": baselines[bkey]})
    print(f"B 补格 {len(tasks)} 个单元-格-变体 × {len(SEEDS)} seed...", flush=True)
    res = run_tasks(tasks)
    rows = []
    for n, (unit, course_id, ground, dt, style,
            vname, cfg_extra, rewrite, ngreen, bkey) in enumerate(jobs):
        if vname.startswith("default") and unit["key"] != "behind_near_lane_time_set1":
            stub = {"is_behind_in": ["cond-var:is_behind_in"],
                    "activate_count_param_skill":
                        ["cond-var:activate_count_param_skill"],
                    "is_run_at_full_speed": []}[unit["key"]]
            r = {"deltas": [0.0] * len(SEEDS), "delta_median": 0.0,
                 "delta_mean": 0.0, "fired_seeds": 0, "events": 0,
                 "trigger_pos_median": None, "stub_hits": stub}
        else:
            r = res[f"B{n}"]
        rows.append({"key": unit["key"], "key_label": KEY_LABEL[unit["key"]],
                     "skill_id": unit["skill_id"], "name": unit["name"],
                     "branch": unit["branch"], "rarity": unit["rarity"],
                     "cell": mx.cell_key(ground, dt, style),
                     "course_id": course_id, "style": style,
                     "variant": vname, **{k: r[k] for k in
                     ("deltas", "delta_median", "delta_mean", "fired_seeds",
                      "events", "trigger_pos_median", "stub_hits")}})
    return units, rows

def part_c(skills, ura, courses):
    """合成引擎 episode：代表技 × 人为构成 × 假设轴（东京2400 草，差/先）。"""
    by_id = {r["id"]: r for r in skills}
    hold = {"id": None, "name": "outer-hold-synthetic", "precondition": "",
            "condition": "remain_distance<=900", "duration": 60,
            "cooldown": 5000, "force": True,
            "effects": [{"type": 35, "value": 5000, "target_type": 1}]}
    units = {(u["skill_id"], u["branch"]): u for u in branch_units(skills, ura)}
    jobs = []  # (label, unit, style, specs, cfg_extra, baseline_label)
    def add(label, sid, br, style, extra_specs, cfg_extra, base_label,
            cond_rewrite=None):
        unit = units[(sid, br)]
        spec = spec_for(unit, by_id[sid], 2400, ura)
        if cond_rewrite:
            spec = dict(spec,
                        precondition=cond_rewrite(spec["precondition"]),
                        condition=cond_rewrite(spec["condition"]))
        jobs.append((label, unit, style, extra_specs + [spec], cfg_extra,
                     base_label))
    # C1 外道：外道保持填充 + 符号轴 × 对象/阈值轴（升龙 200611）
    flip = lambda s: s.replace("change_order_onetime<0", "change_order_onetime>0")
    for sign_name, rw in (("chg<0(现行符号)", None), ("chg>0(字典符号)", flip)):
        for obj_name, hyp in (
                ("any/符号", {"object": "any_behind"}),
                ("behind1/符号", {"object": "behind1"}),
                ("overtaken/符号", {"object": "overtaken"}),
                ("overtaken/δ0.2/W2.5", {"object": "overtaken",
                                          "lane_delta": 0.2, "window_m": 2.5})):
            add(f"C1 升龙 {sign_name} {obj_name} +外道保持", 200611, 1, 3,
                [hold], {"hypothesis_missing_keys": {"is_behind_in": hyp}},
                "C1基线(仅外道保持)", rw)
    # C2 前列：富士奇石固有，阈值三档（先2，东京2400）
    for vname, cfg_extra, _, _, _ in variants_for(units[(100051, 1)]):
        add(f"C2 煌星 {vname}", 100051, 1, 2, [], cfg_extra, "C2基线(无技)")
    # C3 全力：112102111 分支1 在东京1600（单独 course，见下方特判）
    # C4 绿计数：填充绿数 0/3/6/7/8 × 计数口径（鲁道夫进化分支1，差3）
    for ngreen in (0, 3, 6, 7, 8):
        for mode in ("owned_green", "activated_green_log"):
            add(f"C4 热烈峻严 +{ngreen}绿 {mode}", 101703211, 1, 3,
                [GREEN_FILLER(i) for i in range(ngreen)],
                {"hypothesis_missing_keys":
                 {"activate_count_param_skill": {"mode": mode}}},
                f"C4基线(+{ngreen}绿)")
    base_defs = {"C1基线(仅外道保持)": (10606, 3, [hold], {}),
                 "C2基线(无技)": (10606, 2, [], {})}
    for ngreen in (0, 3, 6, 7, 8):
        base_defs[f"C4基线(+{ngreen}绿)"] = (
            10606, 3, [GREEN_FILLER(i) for i in range(ngreen)], {})
    base_tasks = [{"task_id": f"CB:{k}", "course_id": c, "style": s,
                   "specs": specs, "cfg_extra": cfg, "skill_id": None}
                  for k, (c, s, specs, cfg) in base_defs.items()]
    # C3 单独：东京1600 先2，全力分支1 变体 + extra 基线
    c3_unit = units[(112102111, 1)]
    c3_jobs = []
    for vname, cfg_extra, _, _, bgroup in variants_for(c3_unit):
        spec = spec_for(c3_unit, by_id[112102111], 1600, ura)
        c3_jobs.append((f"C3 全力 {vname}", c3_unit, 2, [spec], cfg_extra,
                        "C3基线(extra开)" if bgroup == "extra" else "C3基线(无技)"))
    base_tasks += [
        {"task_id": "CB:C3基线(无技)", "course_id": 10602, "style": 2,
         "specs": [], "cfg_extra": {}, "skill_id": None},
        {"task_id": "CB:C3基线(extra开)", "course_id": 10602, "style": 2,
         "specs": [], "cfg_extra": {"extra_spurt": True}, "skill_id": None}]
    print(f"C 基线 {len(base_tasks)} 组...", flush=True)
    base_res = run_tasks(base_tasks)
    baselines = {k: {str(s): base_res[f"CB:{k}"]["times"][i]
                     for i, s in enumerate(SEEDS)}
                 for k in list(base_defs) + ["C3基线(无技)", "C3基线(extra开)"]}
    all_jobs = [(label, unit, style, specs, cfg, bl, 10606)
                for label, unit, style, specs, cfg, bl in jobs] + \
               [(label, unit, style, specs, cfg, bl, 10602)
                for label, unit, style, specs, cfg, bl in c3_jobs]
    tasks = [{"task_id": f"C{n}", "course_id": course_id, "style": style,
              "specs": specs, "cfg_extra": cfg,
              "skill_id": unit["skill_id"], "baselines": baselines[bl]}
             for n, (label, unit, style, specs, cfg, bl, course_id)
             in enumerate(all_jobs)]
    print(f"C episode {len(tasks)} 个 × {len(SEEDS)} seed...", flush=True)
    res = run_tasks(tasks)
    rows = []
    for n, (label, unit, style, specs, cfg, bl, course_id) in enumerate(all_jobs):
        r = res[f"C{n}"]
        rows.append({"label": label, "skill_id": unit["skill_id"],
                     "course_id": course_id, "style": style,
                     **{k: r[k] for k in ("deltas", "delta_median", "delta_mean",
                                          "fired_seeds", "events",
                                          "trigger_pos_median", "stub_hits")}})
    return rows

def main():
    t0 = time.time()
    skills, need, ura, courses, rcs, base_of = mx.load_data()
    a = part_a()
    print("A 网格完成", flush=True)
    units, b_rows = part_b(skills, ura, courses)
    c_rows = part_c(skills, ura, courses)
    # B 汇总：键 × 变体
    agg = collections.defaultdict(list)
    for r in b_rows:
        agg[(r["key_label"], r["variant"])].append(r)
    summary = {}
    for (label, variant), rows in sorted(agg.items()):
        summary[f"{label} / {variant}"] = {
            "unit_cells": len(rows),
            "fired_unit_cells": sum(1 for r in rows if r["fired_seeds"] > 0),
            "fired_seeds_total": sum(r["fired_seeds"] for r in rows),
            "seeds_total": len(rows) * len(SEEDS),
            "delta_median_of_medians": round(statistics.median(
                [r["delta_median"] for r in rows]), 4),
            "delta_median_max": max(r["delta_median"] for r in rows)}
    out = {"protocol": "matrix.py 同口径: 8代表赛道/焦点速2200耐1700力1700根1300智1700/"
                       "固定8对手/5seed CRN/force关发动率抽签; Δ为模型内相对量非胜率; "
                       "合成假设阈值不冒充真实阈值",
           "units": units, "A_synthetic_episode_grid": a,
           "B_matrix_supplement_summary": summary, "B_rows": b_rows,
           "C_synthetic_engine_episodes": c_rows,
           "elapsed_s": round(time.time() - t0, 1)}
    path = os.path.join(HERE, "missing-synthetic-results.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("C:")
    for r in c_rows:
        print(f"  {r['label']}: fired {r['fired_seeds']}/5 "
              f"Δmed {r['delta_median']}s trig {r['trigger_pos_median']}")
    print(f"done {out['elapsed_s']}s -> {path}")

if __name__ == "__main__":
    main()
