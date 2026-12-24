#!/usr/bin/env python3
"""多赛道多跑法穷举扩展：草/泥 × 短/英/中/长 × 逃/先/差/追 = 32 格矩阵。

沿用 exhaustive/exhaustive.py 的证据口径与 CRN 配对协议：
  - 技能条件/效果/持续/冷却：data/master-cdn/skill_data.json 实物
  - 成本：single_mode_skill_need_point.json；进化技无成本记录者推断标注
  - 三限制过滤：ground_type / distance_type / running_style 静态真实求值
    （另含 track_id / course_distance / rotation 静态量）
  - 单技能配对：同 seed 基线 vs 加一技，force 关发动率抽签、期望另乘发动率；
    CRN 子流按 (seed, slot, stream) 键控，内联技能带 id 使随机点流按技能键控
  - 有效性三层：能发动 / 效果生效 / 产生收益；能发动但无收益 = 无效，标注原因
与单格版（东京芝1600差）的差异（明示，不可直接混比）：
  - 焦点属性改为任务口径 速2200/耐1700/力1700/根1300/智1700（旧版焦点速1700级）
  - 对手场固定 8 匹（逃2先2差2追2，同属性、速度 ±20 确定性微扰），焦点槽位固定；
    旧版 9 人场构成随焦点跑法为逃1先3差3追2
  - seeds 5（旧版 9），判定阈值按比例调整；每格池统一 80 个
    （专项池分层抽样 72 + 进化抽样 8；专项不足 72 时全取、进化补足至 80）
  - rotation/up_slope_random(_later_half) 原样透传引擎原生求值
    （2026-12-22 基线重跑修复：删除旧翻译 rotation→always 恒真/恒假、
    up_slope_random→slope==1 坡段窗口近似；依据 engine/course.py
    turn=race_course_set.turn 1右/2左[推断 S-22]、engine/sim.py 随机点
    预抽 S-10、engine/CONDITION-KEYS-UPDATE.md §2.4/§2.5，与
    exhaustive.py 同口径。旧翻译错处：rotation 仅 ==1/==2 时恰好等价，
    turn=4 赛道/非 == 运算符会误译且绕过原生 ctx；up_slope 窗口近似
    把「上坡段内预抽随机点、跨点一帧暴露」改成整段窗口（入坡即满足、
    可重复满足），且 later_half 的后半程限制被丢弃）
Δ 用时为模型内相对量，非真实胜率。
"""
import collections, datetime, hashlib, json, os, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
EX_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(EX_DIR)
DATA = os.path.join(ROOT, "data")
sys.path.insert(0, ROOT)
sys.path.insert(0, EX_DIR)
import exhaustive as ex  # noqa: E402  复用静态求值/分支/分类/代理等已验证逻辑

SEEDS = list(range(5))
BUDGET = 1500
POOL_SIZE = 80
EVOLVED_N = 8
STATS = {"speed": 2200, "stamina": 1700, "power": 1700, "guts": 1300, "wiz": 1700}
WIZ = 1700
STYLE_NAME = {1: "逃", 2: "先", 3: "差", 4: "追"}
GROUND_NAME = {1: "草(芝)", 2: "泥(ダート)"}
DT_NAME = {1: "短", 2: "英", 3: "中", 4: "长"}
DT_LABEL = {1: "短距離", 2: "マイル/英里", 3: "中距離", 4: "長距離"}

# 代表赛道：同场配对优先（中山短 草/泥1200、东京英 草/泥1600、东京中 草/泥2400），
# 草长取京都3200（经典长距离）；泥长全表仅 2500m 两条（中山/新潟），取中山2500，
# 与草长距离不对齐是数据结构事实，报告中明示。
COURSES = [
    # (ground_type, distance_type, course_id)
    (1, 1, 10501),  # 中山 芝1200
    (1, 2, 10602),  # 東京 芝1600（与单格版锚点同赛道）
    (1, 3, 10606),  # 東京 芝2400
    (1, 4, 10811),  # 京都 芝3200
    (2, 1, 10508),  # 中山 ダート1200
    (2, 2, 10611),  # 東京 ダート1600
    (2, 3, 10613),  # 東京 ダート2400
    (2, 4, 10511),  # 中山 ダート2500（泥长上限）
]

def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def load_data():
    skills = _load(os.path.join(DATA, "master-cdn", "skill_data.json"))
    need = {r["id"]: r["need_skill_point"]
            for r in _load(os.path.join(DATA, "master-cdn", "single_mode_skill_need_point.json"))}
    ura = {r["Id"]: r["Name"] for r in _load(os.path.join(DATA, "ura", "skill_data.json"))}
    courses = {c["course_id"]: c for c in _load(os.path.join(DATA, "courses.json"))["courses"]}
    rcs = {r["id"]: r for r in _load(os.path.join(DATA, "master-cdn", "race_course_set.json"))}
    talent = _load(os.path.join(DATA, "ura", "talent_skill_sets.json"))
    base_of = {}
    for card, rows in talent.items():
        for row in rows:
            for k in row.get("UpgradeSkills", {}):
                base_of[int(k)] = row["SkillId"]
    return skills, need, ura, courses, rcs, base_of

def cell_key(ground, dt, style):
    return f"g{ground}-d{dt}-s{style}"

def static_ctx(ground, dt, style, course, rcs_row):
    return {"ground_type": ground, "running_style": style, "distance_type": dt,
            "track_id": rcs_row["race_track_id"], "course_distance": course["distance_m"],
            "rotation": rcs_row["turn"]}  # turn: 1右 2左（与 courses.rotation 文本对账）

def specific_tokens(ground, dt, style, track_id):
    return (f"running_style=={style}", f"distance_type=={dt}",
            f"ground_type=={ground}", f"track_id=={track_id}")

def filter_cell(skills, need, ground, dt, style, course, rcs_row):
    """三限制（场地/距离/跑法）+ track/rotation/course_distance 静态过滤。
    返回 (specific_rows, evolved_rows, audit)。行带 _branches/_compat/_cost。"""
    ctx = static_ctx(ground, dt, style, course, rcs_row)
    dist = course["distance_m"]
    toks = specific_tokens(ground, dt, style, rcs_row["race_track_id"])
    stats, kept = collections.Counter(), []
    for row in skills:
        if row["rarity"] not in (1, 2):
            stats["稀有度非白/金(固有/继承/进化等)"] += 1; continue
        if not row["is_general_skill"]:
            stats["非通用技能(is_general_skill=0)"] += 1; continue
        if row["id"] not in need:
            stats["无技能点成本记录"] += 1; continue
        brs = ex.branches_of(row, dist)
        eff = [e for b in brs for e in b["effects"]]
        if row["icon_id"] % 10 == 4 or any(e["value"] < 0 and e["target_type"] == 1 for e in eff):
            stats["紫技/负面(自身负效果)"] += 1; continue
        if any(e["target_type"] != 1 for e in eff):
            stats["妨害类(目标为他人,本池排除)"] += 1; continue
        if not any(e["type"] in ex.POSITIVE_SELF_TYPES and e["value"] > 0 for e in eff):
            stats["无正向自身效果"] += 1; continue
        compat = [b for b in brs if ex.static_eval(b["precondition"], ctx)
                  and ex.static_eval(b["condition"], ctx)]
        if not compat:
            killers = [v for v in ("ground_type", "running_style", "distance_type", "track_id")
                       if not any(ex.static_eval(b["precondition"], {v: ctx[v]})
                                  and ex.static_eval(b["condition"], {v: ctx[v]}) for b in brs)]
            stats["静态条件不满足:" + ("+".join(killers) if killers else "组合")] += 1; continue
        r = dict(row); r["_branches"] = brs; r["_compat"] = compat; r["_cost"] = need[row["id"]]
        kept.append(r)
    best = {}
    for r in kept:
        g = r["group_id"]
        if g not in best or r["rarity"] > best[g]["rarity"]:
            best[g] = r
    specific, generic = [], 0
    for r in best.values():
        text = " ".join(b["precondition"] + " " + b["condition"] for b in r["_compat"])
        if any(t in text for t in toks):
            specific.append(r)
        else:
            generic += 1
    evolved = []
    for row in skills:
        if row["rarity"] != 6:
            continue
        brs = ex.branches_of(row, dist)
        eff = [e for b in brs for e in b["effects"]]
        if any(e["target_type"] != 1 or e["value"] < 0 for e in eff):
            continue
        if not any(e["type"] in ex.POSITIVE_SELF_TYPES and e["value"] > 0 for e in eff):
            continue
        compat = [b for b in brs if ex.static_eval(b["precondition"], ctx)
                  and ex.static_eval(b["condition"], ctx)]
        if not compat:
            continue
        text = " ".join(b["precondition"] + " " + b["condition"] for b in compat)
        if not any(t in text for t in toks):
            continue
        r = dict(row); r["_branches"] = brs; r["_compat"] = compat
        evolved.append(r)
    audit = {"compatible": len(kept), "dedup_groups": len(best),
             "specific_pool": len(specific), "generic_excluded_by_scope": generic,
             "evolved_specific_pool": len(evolved),
             "filter_stats": dict(stats), "ctx": ctx, "specific_tokens": list(toks)}
    return specific, evolved, audit

def _hash_rank(skill_id):
    return hashlib.sha256(f"uma-matrix-pool:{skill_id}".encode()).hexdigest()

def _stratum(row):
    branch = ex.choose_branch(row)
    cond = (branch["precondition"] + " " + branch["condition"]).strip()
    effects = [{"type": e["type"]} for e in branch["effects"]]
    kind = "继承固有" if 900000 <= row["id"] < 1000000 else (
        "进化" if row["rarity"] == 6 else "普通")
    return (kind, row["rarity"], ex.skill_class(cond, effects))

def stratified_sample(rows, n):
    """按 (种类,稀有度,条件类) 分层、配额比例最大余数法、层内按 id 哈希确定性排序。
    哈希与格无关：跨格重叠技能倾向同进同出，便于跨格对照。"""
    if n >= len(rows):
        return list(rows), dict(collections.Counter(_stratum_key(_stratum(r)) for r in rows))
    strata = collections.defaultdict(list)
    for r in rows:
        strata[_stratum(r)].append(r)
    quotas, remainders = {}, []
    for k, members in strata.items():
        exact = n * len(members) / len(rows)
        quotas[k] = int(exact)
        remainders.append((exact - int(exact), k))
    left = n - sum(quotas.values())
    for _, k in sorted(remainders, reverse=True)[:left]:
        quotas[k] += 1
    picked = []
    for k, members in strata.items():
        members_sorted = sorted(members, key=lambda r: _hash_rank(r["id"]))
        picked += members_sorted[:quotas[k]]
    # 配额取整可能少 1-2（层大小截断时），按全局哈希补足
    if len(picked) < n:
        rest = sorted((r for r in rows if r not in picked), key=lambda r: _hash_rank(r["id"]))
        picked += rest[:n - len(picked)]
    return picked, dict(collections.Counter(_stratum_key(_stratum(r)) for r in picked))

def _stratum_key(k):
    return "/".join(str(x) for x in k)

def build_pool(skills, need, base_of, ground, dt, style, course, rcs_row):
    specific, evolved, audit = filter_cell(skills, need, ground, dt, style, course, rcs_row)
    n_spec = min(POOL_SIZE - EVOLVED_N, len(specific))
    spec_picked, spec_strata = stratified_sample(specific, n_spec)
    n_ev = POOL_SIZE - len(spec_picked)
    ev_picked, ev_strata = stratified_sample(evolved, n_ev)
    for r in ev_picked:
        base = base_of.get(r["id"])
        r["_base_skill_id"] = base
        r["_cost"] = need.get(base, 200) if base else 200
        r["_cost_source"] = "原技need_point" if base in need else "推断200(无need_point记录)"
    pool = sorted(spec_picked + ev_picked, key=lambda r: r["id"])
    audit.update({"pool_size": len(pool), "pool_specific": len(spec_picked),
                  "pool_evolved": len(ev_picked),
                  "pool_inherited": sum(1 for r in pool if 900000 <= r["id"] < 1000000),
                  "pool_rarity": dict(collections.Counter(r["rarity"] for r in pool)),
                  "sample_strata_specific": spec_strata, "sample_strata_evolved": ev_strata,
                  "sampling": "专项池分层抽样(种类/稀有度/条件类,层内id哈希)72 + 进化分层抽样8；"
                              "专项<72全取、进化补足至80。通用技不在本池，不冒充全集。"})
    return pool, audit

def engine_condition(cond, rotation=None):
    """master 条件原样透传引擎（condkeys-v2，与 exhaustive.py 同口径）：
    rotation 由引擎 ctx 原生提供（engine/course.py turn=race_course_set.turn，
    1右/2左[推断 S-22]，engine/sim.py ctx["rotation"]），
    up_slope_random(_later_half) 由引擎随机点机制原生求值（开赛在上坡段内
    预抽触发点、later_half 限后半程，跨点一帧暴露，STUB S-10）。
    旧翻译（rotation→always 恒真/恒假、up_slope_random→slope==1 窗口近似）
    已删除，不得恢复。rotation 参数保留仅为调用方兼容，不再使用。"""
    return cond or ""

def inline_skill(row, ura, rotation):
    b = ex.choose_branch(row)
    return {"id": row["id"],  # CRN 随机点流按 skill_id 键控
            "name": ura.get(row["id"]) or f"skill{row['id']}",
            "precondition": engine_condition(b["precondition"], rotation),
            "condition": engine_condition(b["condition"], rotation),
            "duration": b["duration_s"], "cooldown": b["cooldown_s"], "force": True,
            "effects": [{"type": e["type"], "value": e["raw_value"],
                         "target_type": e["target_type"]} for e in b["effects"]]}

def field(focal_style, focal_skills):
    """焦点 + 固定 8 对手（逃2先2差2追2）。全员任务属性，对手速度 ±20 确定性微扰。"""
    opponents = [(1, -20), (1, 10), (2, -10), (2, 0), (3, -10), (3, 10), (4, 0), (4, 20)]
    horses = []
    for i, (style, dsp) in enumerate(opponents):
        st = dict(STATS); st["speed"] += dsp
        horses.append({"name": f"对手{i+1}{STYLE_NAME[style]}", "style": style,
                       "stats": st, "skills": []})
    focal = {"name": "焦点", "style": focal_style, "stats": dict(STATS), "skills": focal_skills}
    horses.insert(4, focal)  # 焦点槽位固定（gate/CRN slot 跨格一致）
    return horses

def paired_eval(simulate, course_id, style, skill_specs, baselines):
    cfg = {"course_id": course_id, "temptation": False, "start_delay": False,
           "sample_every_ticks": 99999, "wiz_buff_types": ex.WIZ_BUFF_TYPES}
    deltas, events, stub, fired_seeds = [], [], set(), 0
    for seed in SEEDS:
        r = simulate(cfg, field(style, skill_specs), seed=seed)
        focal = next(x for x in r["rankings"] if x["name"] == "焦点")
        deltas.append(baselines[seed] - focal["time"])
        ev = [e for e in r["skill_events"] if e.get("horse") == "焦点"]
        if ev:
            fired_seeds += 1
        events += [dict(e, seed=seed) for e in ev]
        stub |= set(r["meta"].get("stub_hits", []))
    return deltas, events, stub, fired_seeds

def evaluate_cell(task):
    ground, dt, style, course_id = task
    from engine import simulate
    skills, need, ura, courses, rcs, base_of = load_data()
    course, rcs_row = courses[course_id], rcs[course_id]
    assert rcs_row["ground"] == ground and rcs_row["distance"] == course["distance_m"]
    pool, audit = build_pool(skills, need, base_of, ground, dt, style, course, rcs_row)
    rotation = rcs_row["turn"]
    cfg = {"course_id": course_id, "temptation": False, "start_delay": False,
           "sample_every_ticks": 99999, "wiz_buff_types": ex.WIZ_BUFF_TYPES}
    baselines, base_rank = {}, {}
    for seed in SEEDS:
        r = simulate(cfg, field(style, []), seed=seed)
        f = next(x for x in r["rankings"] if x["name"] == "焦点")
        baselines[seed] = f["time"]; base_rank[seed] = f.get("rank")
    lot = ex.lot_probability(WIZ)
    results = []
    for row in pool:
        spec = inline_skill(row, ura, rotation)
        branch = ex.choose_branch(row)
        is_passive = bool(branch["effects"]) and all(
            e["type"] in (1, 2, 3, 4, 5) for e in branch["effects"])
        deltas, events, stub, fired = paired_eval(simulate, course_id, style, [spec], baselines)
        med = statistics.median(deltas)
        reasons = collections.Counter()
        for e in events:
            for rr in e.get("ineffective_reasons", []):
                reasons[next((k for k, pat in ex.REASON_TAXONOMY if pat in rr), rr)] += 1
            if e.get("mode") == "pasedown":
                reasons["放缓PaseDown中发动"] += 1
        if is_passive:
            fired = len(SEEDS)  # 引擎常驻无条件结算(STUB)，计为恒发动
            expected = med
            verdict = "有效(常驻)" if med > 0.01 else "能发动但无效(常驻无收益)"
            if med <= 0.01:
                reasons["常驻属性未转化为用时收益(体力/属性非瓶颈)"] += 1
        elif fired == 0:
            expected = 0.0
            verdict = "不能发动(条件窗口不存在/未满足)"
            reasons["条件窗口不存在或本场进程未满足"] += 1
        else:
            expected = med * lot * min(1.0, fired / (len(SEEDS) * 2 / 3))
            if med > 0.01 and fired >= 3:
                verdict = "有效"
            elif med > 0.01:
                verdict = "有效但发动不稳定"
            else:
                verdict = "能发动但无效"
                if not reasons:
                    reasons["发动后用时无改善(位置/封堵/进程稀释)"] += 1
        trig_pos = [e["pos"] for e in events]
        benefit_m = [e["benefit_m"] for e in events if e.get("benefit_m")]
        cond = (branch["precondition"] + " " + branch["condition"]).strip()
        results.append({
            "id": row["id"], "name": ura.get(row["id"]) or f"(ura无名 id={row['id']})",
            "kind": ("进化固有/进化技" if row["rarity"] == 6 else
                     "继承固有" if 900000 <= row["id"] < 1000000 else "普通白/金"),
            "base_skill_id": row.get("_base_skill_id"),
            "cost_source": row.get("_cost_source", "need_point实物"),
            "rarity": row["rarity"], "group_id": row["group_id"], "cost": row["_cost"],
            "class": ex.skill_class(cond, [{"type": e["type"]} for e in branch["effects"]]),
            "precondition": branch["precondition"], "condition": branch["condition"],
            "duration_s": round(branch["duration_s"], 3),
            "effects": [{"type": e["type"], "kind": ex.EFFECT_NAME.get(e["type"], f"type{e['type']}"),
                         "value": e["value"], "wiz_boost_eligible": e["type"] in ex.WIZ_BUFF_TYPES}
                        for e in branch["effects"]],
            "passive": is_passive, "fired_seeds": fired,
            "effective_events": sum(1 for e in events if e.get("effective")),
            "trigger_pos_median": round(statistics.median(trig_pos), 1) if trig_pos else None,
            "delta_time_median_s": round(med, 4),
            "delta_time_mean_s": round(statistics.mean(deltas), 4),
            "deltas_s": [round(d, 4) for d in deltas],
            "expected_delta_s": round(expected, 4),
            "benefit_m_median": round(statistics.median(benefit_m), 3) if benefit_m else None,
            "verdict": verdict, "reasons": dict(reasons), "stub_hits": sorted(stub),
            "efficiency_per_100pt": round(expected / row["_cost"] * 100, 5) if row["_cost"] else None,
        })
    results.sort(key=lambda x: -x["expected_delta_s"])
    # 组合搜索：代理束搜索/贪心（沿用 exhaustive surrogate/beam/greedy）+ 引擎配对复核
    beam_best, _ = ex.beam_search(results, budget=BUDGET)
    greedy_best = ex.greedy(results, budget=BUDGET)
    by_id = {r["id"]: r for r in results}
    pool_by_id = {r["id"]: r for r in pool}
    def verify(ids):
        specs = [inline_skill(pool_by_id[i], ura, rotation) for i in ids]
        deltas, events, stub, fired = paired_eval(simulate, course_id, style, specs, baselines)
        return {"ids": list(ids), "cost": sum(by_id[i]["cost"] for i in ids),
                "names": [by_id[i]["name"] for i in ids],
                "surrogate_delta_s": round(ex.surrogate([by_id[i] for i in ids]), 4),
                "paired_delta_median_s": round(statistics.median(deltas), 4),
                "paired_delta_mean_s": round(statistics.mean(deltas), 4),
                "paired_deltas_s": [round(d, 4) for d in deltas],
                "events_fired": len(events), "stub_hits": sorted(stub)}
    combos = {"beam": verify(beam_best[1])}
    combos["greedy"] = (dict(combos["beam"], same_as_beam=True)
                        if tuple(greedy_best[1]) == tuple(beam_best[1]) else verify(greedy_best[1]))
    verdict_counts = collections.Counter(r["verdict"] for r in results)
    reason_counts = collections.Counter()
    for r in results:
        if "无效" in r["verdict"] or "不能发动" in r["verdict"]:
            for k in r["reasons"]:
                reason_counts[k] += 1
    cell = {
        "key": cell_key(ground, dt, style),
        "ground_type": ground, "ground_label": GROUND_NAME[ground],
        "distance_type": dt, "distance_label": DT_LABEL[dt],
        "style": style, "style_label": STYLE_NAME[style],
        "course": {"course_id": course_id, "title": course["title"],
                   "distance_m": course["distance_m"], "surface": course["surface"],
                   "rotation": course["rotation"], "rotation_code": rotation,
                   "track_id": rcs_row["race_track_id"]},
        "audit": audit,
        "baseline_times_s": {str(k): round(v, 4) for k, v in baselines.items()},
        "baseline_median_s": round(statistics.median(baselines.values()), 4),
        "baseline_ranks": {str(k): v for k, v in base_rank.items()},
        "verdict_counts": dict(verdict_counts),
        "invalid_reason_counts_by_skill": dict(reason_counts),
        "skills": results, "combos": combos,
    }
    out = os.path.join(HERE, "cells", cell["key"] + ".json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(cell, f, ensure_ascii=False, indent=1)
    return cell["key"], dict(verdict_counts), combos["beam"]["paired_delta_median_s"]

def agg_verdict(vc):
    eff = sum(v for k, v in vc.items() if k.startswith("有效"))
    ineff = sum(v for k, v in vc.items() if "能发动但无效" in k)
    never = sum(v for k, v in vc.items() if "不能发动" in k)
    return eff, ineff, never

def build_report(cells):
    cells = sorted(cells, key=lambda c: (c["ground_type"], c["distance_type"], c["style"]))
    L = []
    L.append("# 多赛道多跑法穷举矩阵（MATRIX-REPORT）\n")
    L.append("> **折半默认重录横幅（2026-12-24）**：本报告与 `results.json`/`cells/`（32 格）为口径 "
             "`stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24`（第五批 patches01-06+gallop 基座 + mioX 购买层合法性/"
             "inert 消融 + lane_type 真求值，12 项恒 False 转真求值，阻塞 4 键/21 项仍恒 False；"
             "前方封堵梯形 + 原始属性>1200折半默认开，722 STATUS_THRESHOLD=1200、真实包HP 9/9对账，见 `../../MODEL-ITERATION-THIRD.md`）。"
             "Δ/名次均为**模型内相对量，非真实胜率**；折半前数值（有效率 42.1%）及更早基线仅对照、**不得混比**。"
             "重录过程与新旧分开标注见 `../../MODEL-ITERATION-THIRD.md`。\n")
    L.append("草/泥 × 短/英/中/长 × 逃/先/差/追 = 32 格。每格合法技能池 80 个"
             "（三限制过滤后专项池分层抽样 72 + 进化抽样 8；草短逃专项仅 69 全取、进化补至 11），单技能 CRN 配对 5 seed，"
             "焦点属性 速2200/耐1700/力1700/根1300/智1700，预算 1500 组合束搜索+引擎复核。\n")
    L.append("> **口径**：Δ 用时/期望 Δ 均为模型内相对量，**非真实胜率**；"
             "发动率期望含智力 1700 系数 0.85、发动率 0.9471（社区公式 STUB），"
             "智力增幅对象以 paramdefine `WizLimitBreakBuff.TargetAbilityTypeArray=[27,22]` 实物为准。"
             "与单格版 `../EXHAUSTIVE.md`（东京芝1600差、旧属性/旧场构成/9 seed/100 池）不可直接混比，"
             "差异见 `matrix.py` 头注。\n")
    L.append("## 代表赛道\n")
    L.append("| 地面 | 距离类 | course_id | 赛道 | 距离 | 方向 | track_id |")
    L.append("|---|---|---:|---|---:|---|---:|")
    seen = set()
    for c in cells:
        k = (c["ground_type"], c["distance_type"])
        if k in seen:
            continue
        seen.add(k)
        co = c["course"]
        L.append(f"| {c['ground_label']} | {c['distance_label']} | {co['course_id']} | {co['title']} "
                 f"| {co['distance_m']}m | {co['rotation']} | {co['track_id']} |")
    L.append("\n选道原则：同场配对优先（中山短草/泥 1200、东京英草/泥 1600、东京中草/泥 2400），"
             "草长京都 3200；**泥长全表仅 2500m**（中山/新潟两条），取中山 2500，"
             "与草长 3200 距离不对齐——泥长格的持续时间/体力结论不可与草长直接比距离效应。\n")
    L.append("## 方法\n")
    L.append("- **三限制过滤**：`ground_type`/`distance_type`/`running_style`（另含 track_id、"
             "course_distance、rotation）对 master-cdn 条件串静态真实求值（@=OR、&=AND、!=NOT）；"
             "白/金通用技、need_point 有成本、非紫技、自身正向效果、同 group 去重保留最高稀有度；"
             "相容分支含跑法/距离/地面/赛场专项条件者为专项池，通用技（288-304 组/格）不在本池、明示不冒充全集；"
             "继承固有（9xxxxx，成本 200）在专项池内；进化技（rarity=6）专项相容池另抽 8 个，成本无记录者推断标注。")
    L.append("- **抽样**：专项池 69-174 个/格，统一分层抽样至 72（种类/稀有度/条件类配额、层内 id 哈希确定性，"
             "哈希与格无关以利跨格对照）；专项不足 72 的格全取、进化补足至 80。各格池构成见 results.json `audit`。")
    L.append("- **配对协议（CRN 沿用）**：同 seed 基线 vs 加一技，随机子流按 (seed, slot, stream) 键控、"
             "内联技能带 id 使随机点流按技能键控，加技不扰动他人随机流；force 关发动率抽签，期望 Δ 另乘发动率与发动稳定性折扣；"
             "焦点 + 固定 8 对手（逃2先2差2追2，同任务属性、速度 ±20 微扰），焦点槽位固定；焦躁/起跑延迟关。")
    L.append("- **判定三层**：有效（Δ中位>0.01s 且发动≥3/5，含常驻有效/发动不稳定单列）、"
             "能发动但无效（含常驻无收益）、不能发动（5 seed 条件窗口未满足）。原因按技能数计。")
    L.append("- **组合**：代理目标（单技期望叠加+窗口重叠 0.7 折扣 STUB）束搜索/贪心，预算 1500，"
             "经 exhaustive 购买层合法性约束（同 group/进化-原技/同原技多进化互斥，不再产出进化+原技同选），"
             "终局引擎配对复核；组合消融主口径 inert（只去效果保留发动）。\n")
    # 矩阵总表
    L.append("## 矩阵总表（每格：有效 / 能发动但无效 / 不能发动，池=80）\n")
    for ground in (1, 2):
        L.append(f"### {GROUND_NAME[ground]}\n")
        L.append("| 距离类（赛道） | 逃 | 先 | 差 | 追 |")
        L.append("|---|---|---|---|---|")
        for dt in (1, 2, 3, 4):
            row_cells = [c for c in cells if c["ground_type"] == ground and c["distance_type"] == dt]
            co = row_cells[0]["course"]
            vals = []
            for c in sorted(row_cells, key=lambda x: x["style"]):
                e, i, n = agg_verdict(c["verdict_counts"])
                vals.append(f"{e} / {i} / {n}")
            L.append(f"| {DT_NAME[dt]}（{co['title']}） | " + " | ".join(vals) + " |")
        L.append("")
    # 汇总
    def summary_table(title, keyfn, order):
        L.append(f"### {title}\n")
        L.append("| 组 | 格数 | 技能数 | 有效 | 能发动但无效 | 不能发动 | 有效率 |")
        L.append("|---|---:|---:|---:|---:|---:|---:|")
        for k in order:
            grp = [c for c in cells if keyfn(c) == k]
            vc = collections.Counter()
            for c in grp:
                vc.update(c["verdict_counts"])
            e, i, n = agg_verdict(vc)
            tot = e + i + n
            L.append(f"| {k} | {len(grp)} | {tot} | {e} | {i} | {n} | {e/tot:.1%} |")
        L.append("")
    L.append("## 分组汇总\n")
    summary_table("按地面", lambda c: c["ground_label"], [GROUND_NAME[1], GROUND_NAME[2]])
    summary_table("按距离类", lambda c: DT_NAME[c["distance_type"]], ["短", "英", "中", "长"])
    summary_table("按跑法", lambda c: c["style_label"], ["逃", "先", "差", "追"])
    total_vc = collections.Counter()
    total_reasons = collections.Counter()
    for c in cells:
        total_vc.update(c["verdict_counts"])
        total_reasons.update(c["invalid_reason_counts_by_skill"])
    e, i, n = agg_verdict(total_vc)
    L.append(f"全矩阵 32 格 × 80 = 2560 次单技能评估：有效 {e}（{e/2560:.1%}）、"
             f"能发动但无效 {i}（{i/2560:.1%}）、不能发动 {n}（{n/2560:.1%}）。"
             f"判定明细 {dict(total_vc)}。\n")
    L.append("## 无效/不能发动原因分布（全矩阵，按技能-格计）\n")
    L.append("| 原因 | 次数 |")
    L.append("|---|---:|")
    for k, v in total_reasons.most_common():
        L.append(f"| {k} | {v} |")
    L.append("")
    # 每格详情
    L.append("## 每格详情（池构成 / 判定 / 原因 Top / 有效 Top5 / 推荐组合）\n")
    for c in cells:
        e, i, n = agg_verdict(c["verdict_counts"])
        a = c["audit"]
        L.append(f"### {c['ground_label']}·{DT_NAME[c['distance_type']]}·{c['style_label']} "
                 f"（{c['course']['title']}，course_id={c['course']['course_id']}）")
        L.append(f"- 池：静态相容 {a['compatible']} → 去重 {a['dedup_groups']} 组 → 专项池 {a['specific_pool']}"
                 f"（通用排除 {a['generic_excluded_by_scope']} 组）+ 进化专项 {a['evolved_specific_pool']}；"
                 f"抽样入池 80（专项 {a['pool_specific']} + 进化 {a['pool_evolved']}，含继承固有 {a['pool_inherited']}，"
                 f"稀有度 {a['pool_rarity']}）。基线用时中位 {c['baseline_median_s']}s。")
        L.append(f"- 判定：有效 {e} / 能发动但无效 {i} / 不能发动 {n}（明细 {c['verdict_counts']}）")
        reasons = sorted(c["invalid_reason_counts_by_skill"].items(), key=lambda x: -x[1])[:5]
        L.append("- 无效原因 Top5：" + "；".join(f"{k} {v}" for k, v in reasons))
        top = [s for s in c["skills"] if s["verdict"].startswith("有效")][:5]
        if top:
            L.append("- 有效 Top5：" + "；".join(
                f"{s['name']}({s['id']},成本{s['cost']},期望Δ{s['expected_delta_s']}s,发动{s['fired_seeds']}/5)"
                for s in top))
        else:
            L.append("- 有效 Top5：无（本格无技能达有效阈值）")
        b = c["combos"]["beam"]; g = c["combos"]["greedy"]
        L.append(f"- 推荐组合（beam，预算1500）：成本 {b['cost']}，配对Δ中位 {b['paired_delta_median_s']}s"
                 f"（各seed {b['paired_deltas_s']}）；{'、'.join(b['names'])}")
        if g.get("same_as_beam"):
            L.append("- greedy 与 beam 同组合。")
        else:
            L.append(f"- greedy 对照：成本 {g['cost']}，配对Δ中位 {g['paired_delta_median_s']}s；{'、'.join(g['names'])}")
        L.append("")
    # 跨格一致性
    by_skill = collections.defaultdict(list)
    for c in cells:
        for s in c["skills"]:
            by_skill[s["id"]].append((c, s))
    multi = {sid: v for sid, v in by_skill.items() if len(v) >= 8}
    ranked = sorted(multi.items(),
                    key=lambda kv: -sum(1 for _, s in kv[1] if s["verdict"].startswith("有效")) / len(kv[1]))
    L.append("## 跨格一致性（入池 ≥8 格的技能，有效率 Top10 / Bottom5）\n")
    L.append("| id | 技能 | 入池格 | 有效 | 能发动但无效 | 不能发动 | 期望Δ中位s |")
    L.append("|---|---|---:|---:|---:|---:|---:|")
    for sid, v in ranked[:10] + ranked[-5:]:
        vc = collections.Counter()
        for _, s in v:
            vc[s["verdict"]] += 1
        ee, ii, nn = agg_verdict(vc)
        L.append(f"| {sid} | {v[0][1]['name']} | {len(v)} | {ee} | {ii} | {nn} | "
                 f"{round(statistics.median([s['expected_delta_s'] for _, s in v]), 4)} |")
    L.append("")
    # 解读（由 cells 动态计算）
    def _rate(cells_sub):
        vc = collections.Counter()
        for c in cells_sub:
            vc.update(c["verdict_counts"])
        ee, ii, nn = agg_verdict(vc)
        return ee, ii, nn, ee / max(1, ee + ii + nn)
    L.append("## 矩阵要点（模型内解读，非真实胜率）\n")
    by_style = {s: _rate([c for c in cells if c["style"] == s]) for s in (1, 2, 3, 4)}
    by_dt = {d: _rate([c for c in cells if c["distance_type"] == d]) for d in (1, 2, 3, 4)}
    L.append("- **跑法梯度**：有效率逃 %.1f%%、先 %.1f%%、差 %.1f%%、追 %.1f%%；"
             "不能发动数逃 %d、先 %d、差 %d、追 %d（各 /640），追的 order_rate/位置条件窗口"
             "在本场构成（逃2先2差2追2）下最常不满足，能发动也多被封堵/进程稀释。"
             % (by_style[1][3]*100, by_style[2][3]*100, by_style[3][3]*100, by_style[4][3]*100,
                by_style[1][2], by_style[2][2], by_style[3][2], by_style[4][2]))
    L.append("- **距离梯度**：有效率短 %.1f%%、英 %.1f%%、中 %.1f%%、长 %.1f%%。"
             "持续时间按距离/1000 缩放，中长距离单技 Δ 更易越过 0.01s 有效阈值；"
             "短/英的差追格有效数最低，这类格单技收益普遍在噪声量级，组合 Δ 中位也最小。"
             % (by_dt[1][3]*100, by_dt[2][3]*100, by_dt[3][3]*100, by_dt[4][3]*100))
    by_ground = {g: _rate([c for c in cells if c["ground_type"] == g]) for g in (1, 2)}
    L.append("- **地面**：草有效率 %.1f%%、泥 %.1f%%（差 %+.1f 个百分点）。"
             "泥长为 2500m（数据上限）与草长 3200m 不对齐，勿直接比。"
             % (by_ground[1][3]*100, by_ground[2][3]*100,
                (by_ground[1][3]-by_ground[2][3])*100))
    combo_ds = sorted(c["combos"]["beam"]["paired_delta_median_s"] for c in cells)
    worst = min(cells, key=lambda c: c["combos"]["beam"]["paired_delta_median_s"])
    worst_d = worst["combos"]["beam"]["paired_delta_median_s"]
    L.append("- **组合**：32 格 beam 组合（预算 1500）配对 Δ 中位的中位数 %.3fs，范围 %.3f~%.3fs；"
             "最弱格 %s（%s·%s·%s）Δ中位 %.3fs%s"
             % (statistics.median(combo_ds), combo_ds[0], combo_ds[-1], worst["key"],
                worst["ground_label"], DT_NAME[worst["distance_type"]], worst["style_label"],
                worst_d,
                "——代理目标为正但引擎复核不为正，该格推荐组合不可靠，须以复核 Δ 为准、代理仅作搜索启发。"
                if worst_d <= 0 else "。"))
    L.append("- **无效主因**：能发动但无效占 %.1f%%（含常驻无收益），原因 Top5（按技能-格计）：%s；"
             "不能发动占 %.1f%%。能发动≠有效在全矩阵成立。"
             % (i/2560*100,
                "、".join(f"{k} {v}" for k, v in total_reasons.most_common(5)),
                n/2560*100))
    L.append("- **一致性**：入池 ≥8 格且全有效者见上表（多为距离/地面专项的目标速度/加速度技）；"
             "全不能发动者多为条件窗口在本场进程不存在（如 is_behind_in 等未支持键、名次历史条件），"
             "不应解读为技能本身无用。\n")
    L.append("## STUB 与局限\n")
    L.append("- 封堵/位置意识/冲刺规划为引擎简化模型；多分支只注入效果量最大一支；"
             "常驻绿技引擎无条件结算（条件不门控，STUB S-16）；rotation 引擎原生求值"
             "（=race_course_set.turn 1右/2左，推断 S-22）、up_slope_random(_later_half) "
             "引擎随机点原生求值（STUB S-10）；坡度数值未入物理（SLOPE_GRADE 固定）。")
    L.append("- 5 seed 中位 Δ 噪声约 ±0.01s 量级，阈值附近判定（有效/无效）不稳定，"
             "跨格比较看分布与 Top 组合、不看单技名次小数。")
    L.append("- 对手无技能、同属性：技能收益未含对手技能互动与适性差异（默认 A 级口径）；"
             "妨害类、紫技、通用技不在池内。")
    L.append("- 泥长 2500 vs 草长 3200 距离不对齐（数据上限）；代表赛道各 1 条，"
             "同距离类内赛道几何差异（弯道/坡/终直）未覆盖。")
    L.append("- lane_type（2026-12-23）：ctx lane_type 按 722 CalcLane 阈值 lane/LANE_SCALE "
             "<=0.2→0 Uti、<=0.4→1、<=0.6→2、否则 3 真求值（LANE_SCALE=11.25 推断换算）；"
             "阻塞 4 键/21 项（is_behind_in16、remain_distance_viewer_id2、popularity_top2、"
             "activate_count_param1）阈值无实物不猜，仍恒 False。")
    L.append("- 碰撞梯形（2026-12-23）：前方封堵半宽由旧矩形 0.969m 改梯形 "
             "(1-0.6*gap/2)*FrontBlockLaneGap*LANE_SCALE（gap=0 时 0.469m、gap→2 时 0.188m，"
             "722 `_CheckFrontBlock` 实读，LANE_SCALE=11.25 推断换算）；物理封堵与技能条件 "
             "blocked_front 同走 `is_front_blocked`。侧面封堵执行层、cap 作用层、变道目标 STUB 未改，"
             "残余堵车暴露不可外推为游戏堵车率。")
    L.append("- 复现：`python3 exhaustive/matrix/matrix.py --workers=4`（全量重算，覆盖 cells/ 检查点；"
             "--resume 仅在同引擎哈希下复用检查点，跨引擎版本不得 resume）；"
             "明细 `results.json`（全矩阵，meta 含引擎哈希）与 `cells/*.json`（每格）。")
    return "\n".join(L) + "\n"

def main():
    resume = "--resume" in sys.argv
    workers = 4
    for a in sys.argv:
        if a.startswith("--workers="):
            workers = int(a.split("=")[1])
    tasks = [(g, dt, s, cid) for (g, dt, cid) in COURSES for s in (1, 2, 3, 4)]
    # 长距离先行排队，均衡 worker 负载
    dist = {cid: d for (_, _, cid), d in zip(COURSES, [1200, 1600, 2400, 3200, 1200, 1600, 2400, 2500])}
    tasks.sort(key=lambda t: -dist[t[3]])
    todo = []
    for t in tasks:
        p = os.path.join(HERE, "cells", cell_key(t[0], t[1], t[2]) + ".json")
        if resume and os.path.isfile(p):
            print("skip (checkpoint)", p, flush=True)
        else:
            todo.append(t)
    t0 = time.time()
    if todo:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(evaluate_cell, t): t for t in todo}
            for fut in as_completed(futs):
                key, vc, combo_delta = fut.result()
                print(f"[{time.time()-t0:.0f}s] {key} {vc} comboΔmed={combo_delta}", flush=True)
    cells = []
    for (g, dt, cid) in COURSES:
        for s in (1, 2, 3, 4):
            cells.append(_load(os.path.join(HERE, "cells", cell_key(g, dt, s) + ".json")))
    out = {
        "meta": {
            "matrix": "草/泥 × 短/英/中/长 × 逃/先/差/追 = 32格",
            "courses": [{"ground_type": g, "distance_type": dt, "course_id": cid}
                        for (g, dt, cid) in COURSES],
            "stats": STATS, "budget": BUDGET, "seeds": SEEDS, "pool_size_per_cell": POOL_SIZE,
            "field": "焦点+固定8对手(逃2先2差2追2,同属性速度±20微扰),焦点槽位固定",
            "protocol": "CRN配对:同seed基线vs加一技,force关抽签期望另乘发动率;组合代理束搜索+引擎复核",
            "note": "Δ为模型内相对量,非真实胜率;与单格版EXHAUSTIVE口径差异见matrix.py头注",
            "caliber": "stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24（batch5 patches01-06+gallop基座"
                       "+mioX购买层合法性/inert消融口径+lane_type真求值[722 CalcLane阈值"
                       "0.2/0.4/0.6,LANE_SCALE=11.25推断换算,12项恒False转真求值；"
                       "阻塞4键/21项仍恒False]+前方封堵梯形判定[722 _CheckFrontBlock实读,"
                       "半宽=(1-0.6*gap/2)*FrontBlockLaneGap*LANE_SCALE,COLLISION-TRAPEZOID-FIX.md]；"
                       "原始属性>1200折半默认开[722 STATUS_THRESHOLD=1200+真实包HP 9/9对账,MODEL-ITERATION-THIRD.md]；折半前42.1%及更早矩阵仅对照不得混比）",
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "engine_sha256": {f"engine/{n}": hashlib.sha256(
                open(os.path.join(ROOT, "engine", n), "rb").read()).hexdigest()
                for n in sorted(os.listdir(os.path.join(ROOT, "engine")))
                if n.endswith(".py")},
            "matrix_py_sha256": hashlib.sha256(open(__file__, "rb").read()).hexdigest(),
            "exhaustive_py_sha256": hashlib.sha256(
                open(os.path.join(EX_DIR, "exhaustive.py"), "rb").read()).hexdigest(),
            "sources": {"skill_data": "data/master-cdn/skill_data.json",
                        "need_point": "data/master-cdn/single_mode_skill_need_point.json",
                        "courses": "data/courses.json + race_course_set对账",
                        "paramdefine": "data/race-paramdefine.json WizLimitBreakBuff"},
        },
        "cells": cells,
    }
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(HERE, "MATRIX-REPORT.md"), "w", encoding="utf-8") as f:
        f.write(build_report(cells))
    print(f"done {len(cells)} cells in {time.time()-t0:.0f}s")

if __name__ == "__main__":
    main()
