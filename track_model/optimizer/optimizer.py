#!/usr/bin/env python3
"""构筑优化闭环原型（optimizer）。

把 research/OPTIMIZATION-LOOP.md 的设计落成可运行原型：
  输入  赛道(场地/距离类或 course_id) / 跑法 / 五维属性 / 技能点预算
  过滤  三限制(ground_type/distance_type/running_style, 另含 track_id/
        course_distance/rotation)静态真实求值，master-cdn 实物；
        专项池 + 通用池 + 进化抽样（矩阵只含专项+进化，本原型按闭环设计
        §2.2 补入通用技分层抽样，并明示仍非全集）
  评估  CRN 配对：同 seed 基线 vs 加技，随机子流按 (seed,slot,stream) 键控、
        内联技能带 id（沿用 exhaustive/matrix 已验证协议），force 关发动率
        抽签、期望另乘发动率（社区公式 STUB，标注）
  搜索  真引擎贪心（效率型/绝对型两路，逐轮配对评估边际收益）+ 局部搜索
        （删/加/换邻域，换邻域先用单技期望代理预筛、引擎复核）
  输出  帕累托候选（成本 vs Δ，确认块复核后算前沿）、无效技能清单与原因、
        与矩阵推荐组合的同协议对比、holdout 终审（只报不选）

种子登记 V2（与矩阵 0-4、V1 的 2000-2209 均不重叠，互不挪用）：
  screen  3000-3019（20，单技边际 + 搜索）
  confirm 3100-3129（30，帕累托前沿与矩阵组合复核，出前沿排序）
  holdout 3200-3249（50，终审：对全部 confirm 点跑一次量化选择偏差，
           只报不选、不据此改选拐点）
  search  确定性（无随机算子；平局按 skill_id 升序）

口径：Δ 用时/J 均为模型内相对量，非真实胜率。对手无技能、同属性
（速度 ±20 微扰），焦点槽位固定；妨害/紫技排除并登记。
可习得性 V2 已接入（master-cdn.mdb 实物表，见 load_learnability）：
技能来源分支援卡提示/种马因子提示（白/绿/比赛/剧本）/卡自带 talent/
进化（卡/剧本/继承）/剧本直给；分 direct（表内直达该 skill_id）与
group_lower（同 group 下位技有来源，如金技←白技提示、金/◎的直达
路径表内未查到）与 unknown（表内未查到来源，不等于不可习得）。
默认 --learnability filter：unknown 技不进搜索候选（单技仍评估登记）；
效率型贪心用稀缺加权成本（模型内相对量，参数 SCARCITY_WEIGHT）。
V3 稀缺分级：按最易得通道分 通用/支援卡(中)/支援卡限定(代理)/
卡自带(中)/卡自带限定/种马因子/种马因子·绿/进化·剧本/进化·卡/
剧本直给/unknown，类权重 CLASS_WEIGHT 为设计参数（非游戏事实），
排序与阈值依据 master 实物分布（见 load_learnability 头注与
OPTIMIZER-V3.md）；group_lower 推断另加 INFERENCE_WEIGHT。
V3 联合约束（combo_legal 硬约束）：进化·卡/继承进化与 talent-only
技须同属一张育成卡、剧本进化须同一 scenario_id——一张育成只能是
一张卡/一个剧本（结构约束，非概率模型）。支援卡覆盖改精确
set-cover（位掩码 DP）；推荐构筑逐技能审计（可习得/联合/三层
无效风险/种子稳定性/leave-one-out 边际）见 build_full_audit。
仍非完整联合可习得池：支援卡槽位构成/因子触发概率/提示折扣率/
金技事件提示表内无数值，标未知，见 OPTIMIZER-V3.md 局限。
购买层与消融口径（2026-12-22 夜间，借 mioX 思想、GPL 不搬代码，
见 MIOX-PURCHASE-ABLATION.md）：--background 背景技能（已学/固有）
参战不计预算、基线=仅背景；--actual-prices 实际价（从零总价含下位
前置）优先，增量价=总价-背景被替换前置总价（前置抵扣）；金/白与
○/◎同 group 替换不叠加、同原技多进化方向互斥、不降级/重复购背景技。
列表价抵扣为模型估计（need_point 金价≈白价实物），零增量标
price_uncertain 须实际价复核。构筑审计 LOO 主口径 inert 只去效果
保留发动（整技删除作对照），dependent_ids 标注发动史依赖者；
前提依赖技单技期望低不永久剔除，额外纳入候选。穷举侧同口径见
exhaustive/exhaustive.py purchase_* 与组合 ablation。

用法：
  python3 optimizer.py run --ground turf --distance-type mile --style sashi
  python3 optimizer.py run --course-id 10508 --style nige --budget 1500 \
      --stats 2200,1700,1700,1300,1700 --out results/dirt-short-nige.json
  python3 optimizer.py report results/a.json results/b.json --out OPTIMIZER-REPORT.md
"""
import argparse, collections, hashlib, json, math, os, sqlite3, statistics, sys, time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "exhaustive"))
sys.path.insert(0, os.path.join(ROOT, "exhaustive", "matrix"))
import exhaustive as ex          # noqa: E402  静态求值/分支/分类/发动率（已验证逻辑）
import matrix as mx              # noqa: E402  数据装载/分层抽样/内联技能/代表赛道

SEED_BLOCKS = {
    "screen": list(range(3000, 3020)),    # 20
    "confirm": list(range(3100, 3130)),   # 30
    "holdout": list(range(3200, 3250)),   # 50
}
# V1 种子块（2000-2004/2100-2109/2200-2209）已退役，不再使用，避免与旧结果混读。
SCARCITY_WEIGHT = 0.5   # 广度稀缺项系数（设计参数，模型内相对量，非游戏事实）
# V3 稀缺类权重（设计参数！只有效率型贪心/性价比排序/加权成本用，
# 预算仍按原始 need_point）。排序依据 master 实物分布（2026-12-22 直读
# master-cdn.mdb）：支援提示 393 技、卡数中位 7、<=2 张者 83 技(21%)、
# 仅 rarity3 卡者 78 技；talent 595 技、卡数中位 2、单卡 209 技(35%)；
# 白因子 457 技每技 1-2 个因子组；绿因子 276 技每技恰 1 组(=card_id)；
# 卡进化 647 技每技恰 1 张卡(rank3/5/7)；剧本进化 53 技/9 剧本。
# 「限定」在 master 无字段可查（support_card_data 无限定标记，
# card_data.limited_chara 仅 2/278），故支援卡限定=少卡/仅rarity3 的代理口径。
CLASS_WEIGHT = {"通用": 0.0, "剧本直给": 0.10, "支援卡(中)": 0.15,
                "卡自带(中)": 0.20, "支援卡限定(代理)": 0.30,
                "卡自带限定": 0.35, "种马因子": 0.40, "进化·剧本": 0.45,
                "种马因子·绿": 0.50, "进化·卡": 0.55, "unknown": 0.75}
INFERENCE_WEIGHT = 0.15  # 最易得通道为 group_lower 推断时的附加（设计参数）
# 通用阈值（设计参数，锚点=提示卡数中位 7）：最易得通道覆盖 >=6 个来源
# 视为通用；支援提示 <=2 张或仅 rarity3 卡视为限定代理。
GENERIC_MIN_SOURCES, SUPPORT_LIMITED_MAX = 6, 2
# 运行时取舍（V2 预注册）：种子数 4-5 倍于 V1，故搜索候选/邻域收窄，
# 否则单场景模拟量 >9000 场。候选 Top16 期望 ∪ Top10 性价比（V1: 24∪12）；
# 局部搜索加一 Top8 / 换一池 Top16 预筛 Top12（V1: 15/20/24）。
CAND_TOP_EXPECTED, CAND_TOP_EFF = 16, 10
LOCAL_ADD_TOP, LOCAL_SWAP_POOL, LOCAL_SWAP_PRESCREEN = 8, 16, 12
STYLE_NAME = {1: "逃", 2: "先", 3: "差", 4: "追"}
GROUND_NAME = {1: "草(芝)", 2: "泥(ダート)"}
DT_NAME = {1: "短", 2: "英", 3: "中", 4: "长"}
DEFAULT_STATS = {"speed": 2200, "stamina": 1700, "power": 1700, "guts": 1300, "wiz": 1700}
# 搜索目标（预注册于此，跑后改 = 新实验）：J = 0.7*Δ中位 + 0.3*Δ均值（force 口径）
J_MED_W, J_MEAN_W = 0.7, 0.3
KNEE_LAMBDA_PER_PT = 0.0002   # 拐点推荐交换率：100 点 ≙ 0.02s
GREEDY_MIN_MARGINAL_J = 0.003
LOCAL_MIN_IMPROVE_J = 0.005

GROUND_ALIASES = {"1": 1, "turf": 1, "grass": 1, "草": 1, "芝": 1,
                  "2": 2, "dirt": 2, "泥": 2, "ダート": 2}
DT_ALIASES = {"1": 1, "short": 1, "短": 1, "2": 2, "mile": 2, "英": 2, "マイル": 2,
              "3": 3, "middle": 3, "中": 3, "4": 4, "long": 4, "长": 4, "長": 4}
STYLE_ALIASES = {"1": 1, "nige": 1, "逃": 1, "逃げ": 1, "2": 2, "senko": 2, "先": 2,
                 "先行": 2, "3": 3, "sashi": 3, "差": 3, "差し": 3,
                 "4": 4, "oikomi": 4, "追": 4, "追込": 4}


def parse_alias(value, table, what):
    if isinstance(value, int) and value in table.values():
        return value
    key = str(value).strip().lower()
    if key in table:
        return table[key]
    raise ValueError(f"{what}={value!r} 不可识别，可选 {sorted(table)}")


def distance_type_of(distance_m):
    """距离类划分（与矩阵代表赛道一致：2500 泥=长，2400=中）。"""
    if distance_m <= 1400:
        return 1
    if distance_m <= 1800:
        return 2
    if distance_m <= 2400:
        return 3
    return 4


def resolve_course(courses, rcs, ground=None, dt=None, course_id=None):
    """返回 (ground, dt, course_id)。给 course_id 时由实物反推地面/距离类；
    只给地面+距离类时取矩阵代表赛道（同场配对原则）。"""
    if course_id is not None:
        if course_id not in courses or course_id not in rcs:
            raise ValueError(f"course_id={course_id} 不在 courses.json/race_course_set 实物中")
        g, d = rcs[course_id]["ground"], distance_type_of(courses[course_id]["distance_m"])
        if ground is not None and ground != g:
            raise ValueError(f"--ground 与 course_id={course_id} 实物地面 {g} 不一致")
        if dt is not None and dt != d:
            raise ValueError(f"--distance-type 与 course_id={course_id} 距离类 {d} 不一致")
        return g, d, course_id
    if ground is None or dt is None:
        raise ValueError("须给 --course-id，或同时给 --ground 与 --distance-type")
    for g, d, cid in mx.COURSES:
        if g == ground and d == dt:
            return g, d, cid
    raise ValueError(f"无代表赛道 ground={ground} dt={dt}")


def parse_stats(text):
    if text is None:
        return dict(DEFAULT_STATS)
    parts = [int(x) for x in str(text).split(",")]
    if len(parts) != 5 or any(p <= 0 for p in parts):
        raise ValueError("--stats 须为 速,耐,力,根,智 五个正整数，如 2200,1700,1700,1300,1700")
    return dict(zip(("speed", "stamina", "power", "guts", "wiz"), parts))


# ---------------- 合法技能池：三限制过滤（含通用技） ----------------

def filter_pool(skills, need, ground, dt, style, course, rcs_row):
    """三限制静态过滤。逻辑沿用 matrix.filter_cell，差别：通用技不再丢弃，
    单独返回供分层抽样（闭环设计 §2.2：通用技是构筑主体，只作分层标签）。
    返回 (specific, generic, evolved, audit)。行带 _branches/_compat/_cost。"""
    ctx = mx.static_ctx(ground, dt, style, course, rcs_row)
    dist = course["distance_m"]
    toks = mx.specific_tokens(ground, dt, style, rcs_row["race_track_id"])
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
    specific, generic = [], []
    for r in best.values():
        text = " ".join(b["precondition"] + " " + b["condition"] for b in r["_compat"])
        (specific if any(t in text for t in toks) else generic).append(r)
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
             "specific_pool": len(specific), "generic_pool": len(generic),
             "evolved_specific_pool": len(evolved),
             "filter_stats": dict(stats), "ctx": ctx, "specific_tokens": list(toks)}
    return specific, generic, evolved, audit


def build_pool(skills, need, base_of, ground, dt, style, course, rcs_row,
               n_specific=72, n_generic=24, n_evolved=8):
    """专项/通用/进化三层分层抽样（层内 id 哈希确定性，沿用 matrix）。
    专项 72 + 进化 8 与矩阵同抽样口径，故矩阵池 ⊂ 本池，可直接对比。"""
    specific, generic, evolved, audit = filter_pool(
        skills, need, ground, dt, style, course, rcs_row)
    spec_picked, spec_strata = mx.stratified_sample(specific, min(n_specific, len(specific)))
    gen_picked, gen_strata = mx.stratified_sample(generic, min(n_generic, len(generic)))
    ev_picked, ev_strata = mx.stratified_sample(evolved, min(n_evolved, len(evolved)))
    for r in spec_picked:
        r["_pool_layer"] = "专项"
    for r in gen_picked:
        r["_pool_layer"] = "通用"
    for r in ev_picked:
        r["_pool_layer"] = "进化"
        base = base_of.get(r["id"])
        r["_base_skill_id"] = base
        r["_cost"] = need.get(base, 200) if base else 200
        r["_cost_source"] = "原技need_point" if base in need else "推断200(无need_point记录)"
    pool = sorted(spec_picked + gen_picked + ev_picked, key=lambda r: r["id"])
    audit.update({
        "pool_size": len(pool), "pool_specific": len(spec_picked),
        "pool_generic": len(gen_picked), "pool_evolved": len(ev_picked),
        "pool_inherited": sum(1 for r in pool if 900000 <= r["id"] < 1000000),
        "pool_rarity": {str(k): v for k, v in collections.Counter(r["rarity"] for r in pool).items()},
        "sample_strata_specific": spec_strata, "sample_strata_generic": gen_strata,
        "sample_strata_evolved": ev_strata,
        "sampling": "专项分层抽样72 + 通用分层抽样24 + 进化分层抽样8（种类/稀有度/条件类，"
                    "层内id哈希）；专项/进化口径与矩阵一致，通用为本原型新增。"
                    "仍为抽样池、非全集（通用全集见 audit.generic_pool）。"})
    return pool, audit


# ---------------- 可习得性：技能来源（master-cdn.mdb 实物表） ----------------
# 字段查明（2026-12-22 直读 data/master-cdn.mdb，644 表）：
#  支援卡提示 single_mode_hint_gain(5294行): hint_gain_type=0 时
#    hint_value_1=skill_id（全为 rarity1 白技，393 种）、hint_value_2=1（提示等级）；
#    type=1 为属性提示（value_1 小整数）。按 support_card_id 关联
#    support_card_data（542/572 张有提示行；type2/3 友人/团队卡 30 张无）。
#    注：support_card_data.skill_set_id(908xxxx) 不是 skill_set 表的 id，
#    在 skill_set(6490行) 中查不到；hint_id 与之相等但同角色多卡共用，
#    必须按 support_card_id 取行。金技（rarity2）在提示表无直达行，
#    只有同 group 白技提示 -> group_lower，金技事件提示路径表内未知。
#  种马因子 succession_factor(2679) x succession_factor_effect(6977):
#    target_type=41 时 value_1=skill_id、value_2=提示等级(1-5)；
#    factor_type 3=绿(固有继承276种) 4=白(457) 5=比赛白(19) 6=剧本(2) 9=新剧本系(6)。
#    因子触发概率不在 master 表内（PARENT-FACTOR-MODEL.md），未知。
#  卡自带 available_skill_set(1946): available_skill_set_id=card_data 同名字段，
#    skill_id + need_rank(0/2/3/4/5/6/7)；595 种（白344+金251）。
#  进化 rarity6 共703 = skill_upgrade_description 647（card_id+rank3/5/7）
#    + skill_upgrade_speciality 53（scenario_id7-15, base_skill_id）
#    + skill_upgrade_succession_skill 3（继承固有进化, base_skill_id），三表不重叠。
#  剧本直给 single_mode_14_finals_gain_skill 3 行、heroes_skill 7 行（联赛）。
#  提示折扣率：skill_exp 仅 type1 level1-10 scale=50*level，语义未定案，
#    不用作折扣数值（未知）；加权成本只用来源广度稀缺度（模型内相对量）。

FACTOR_TYPE_NAME = {3: "绿因子(固有继承)", 4: "白因子", 5: "比赛白因子",
                    6: "剧本因子", 9: "新剧本系因子(type9,名称未知)"}


def load_learnability(mdb_path=None):
    """返回 (per_skill, support_cover, audit)。per_skill[sid]=来源 dict；
    support_cover[card_id]=该支援卡提示覆盖的 skill_id 集（含同 group 上位技，
    供构筑级 set-cover 审计）。mdb 缺失时全部 unknown 并在 audit 明示。"""
    mdb_path = mdb_path or os.path.join(ROOT, "data", "master-cdn.mdb")
    audit = {"source": "data/master-cdn.mdb (sqlite, read-only)", "tables": {}}
    # 数据行统一成 list[dict]：优先 mdb 本体，缺失时读随仓打包的 JSON 导出
    # （master-cdn.mdb 46MB 未入仓，所需表在 data/master-cdn*/、data/succession/）
    _tables = ("single_mode_hint_gain", "support_card_data", "succession_factor",
              "succession_factor_effect", "available_skill_set", "card_data",
              "skill_upgrade_description", "skill_upgrade_speciality",
              "skill_upgrade_succession_skill", "single_mode_14_finals_gain_skill",
              "heroes_skill", "skill_data")
    rows = {}
    if os.path.isfile(mdb_path):
        con = sqlite3.connect(f"file:{mdb_path}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        for t in _tables:
            rows[t] = [dict(r) for r in con.execute(f"SELECT * FROM {t}")]
        con.close()
    else:
        _json_src = {
            "single_mode_hint_gain": "data/master-cdn-extra/single_mode_hint_gain.json",
            "support_card_data": "data/master-cdn/support_card_data.json",
            "succession_factor": "data/succession/succession_factor.json",
            "succession_factor_effect": "data/succession/succession_factor_effect.json",
            "available_skill_set": "data/master-cdn/available_skill_set.json",
            "card_data": "data/master-cdn/card_data.json",
            "skill_upgrade_description": "data/master-cdn/skill_upgrade_description.json",
            "skill_upgrade_speciality": "data/master-cdn-extra/skill_upgrade_speciality.json",
            "skill_upgrade_succession_skill": "data/succession/skill_upgrade_succession_skill.json",
            "single_mode_14_finals_gain_skill": "data/master-cdn-extra/single_mode_14_finals_gain_skill.json",
            "heroes_skill": "data/master-cdn-extra/heroes_skill.json",
            "skill_data": "data/master-cdn/skill_data.json",
        }
        missing = [rel for rel in _json_src.values()
                   if not os.path.isfile(os.path.join(ROOT, rel))]
        if missing:
            audit["error"] = f"mdb 不存在且 JSON 导出缺失: {missing}，全部技能来源标 unknown"
            return {}, {}, audit
        for t, rel in _json_src.items():
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                rows[t] = json.load(f)
        audit["source"] = "data/ JSON 导出（master-cdn.mdb 未入仓时的回退）"
    for t in _tables:
        audit["tables"][t] = len(rows[t])
    group_of, rarity_of = {}, {}
    group_members = collections.defaultdict(list)
    for r in rows["skill_data"]:
        sid, rar, gid = int(r["id"]), r["rarity"], r["group_id"]
        group_of[sid], rarity_of[sid] = gid, rar
        group_members[gid].append(sid)
    support_rarity = {int(r["id"]): r["rarity"] for r in rows["support_card_data"]}
    sup_direct = collections.defaultdict(set)
    card_hints = collections.defaultdict(set)
    for r in rows["single_mode_hint_gain"]:
        if int(r["hint_gain_type"]) == 0:
            card_id, sid = int(r["support_card_id"]), int(r["hint_value_1"])
            sup_direct[sid].add(card_id)
            card_hints[card_id].add(sid)
    _fac_by_group = {int(r["factor_group_id"]): r for r in rows["succession_factor"]}
    fac_direct = collections.defaultdict(lambda: {"types": set(), "groups": set(),
                                                  "max_hint_level": 0})
    for e in rows["succession_factor_effect"]:
        if int(e["target_type"]) != 41:
            continue
        f = _fac_by_group.get(int(e["factor_group_id"]))
        if f is None:
            continue
        sid, lvl = int(e["value_1"]), int(e["value_2"])
        d = fac_direct[sid]
        d["types"].add(f["factor_type"]); d["groups"].add(f["factor_group_id"])
        d["max_hint_level"] = max(d["max_hint_level"], lvl)
    _avail = collections.defaultdict(list)
    for a in rows["available_skill_set"]:
        _avail[int(a["available_skill_set_id"])].append(a)
    talent = collections.defaultdict(list)
    for c in rows["card_data"]:
        for a in _avail.get(int(c["available_skill_set_id"]), []):
            talent[int(a["skill_id"])].append((int(c["id"]), a["need_rank"]))
    evolved = {}
    for r in rows["skill_upgrade_description"]:
        evolved[int(r["skill_id"])] = {"kind": "卡进化", "card_id": int(r["card_id"]), "rank": r["rank"]}
    for r in rows["skill_upgrade_speciality"]:
        evolved[int(r["skill_id"])] = {"kind": "剧本进化", "scenario_id": r["scenario_id"], "base_skill_id": r["base_skill_id"]}
    for r in rows["skill_upgrade_succession_skill"]:
        evolved[int(r["skill_id"])] = {"kind": "继承固有进化", "card_id": int(r["card_id"]), "base_skill_id": r["base_skill_id"]}
    scenario_gain = {}
    for r in rows["single_mode_14_finals_gain_skill"]:
        scenario_gain[int(r["skill_id"])] = "剧本14决赛直给(single_mode_14_finals_gain_skill)"
    for r in rows["heroes_skill"]:
        scenario_gain[int(r["skill_id"])] = "联赛直给(heroes_skill)"

    def group_lower(sid, direct):
        """同 group 其他成员在 direct 中 -> (成员列表, 合并计数集)。"""
        members = [m for m in group_members.get(group_of.get(sid), [])
                   if m != sid and m in direct]
        return members

    per_skill = {}
    all_ids = set(group_of)
    for sid in all_ids:
        channels, breadth = [], 0
        sup_cards = sup_direct.get(sid, set())
        sup_lower = group_lower(sid, sup_direct)
        sup_lower_cards = set().union(*(sup_direct[m] for m in sup_lower)) if sup_lower else set()
        if sup_cards:
            channels.append("支援卡提示(direct)")
            breadth += len(sup_cards)
        elif sup_lower_cards:
            channels.append("支援卡提示(同group下位技)")
            breadth += len(sup_lower_cards)
        fac = fac_direct.get(sid)
        fac_lower = group_lower(sid, fac_direct)
        fac_lower_groups = set().union(*(fac_direct[m]["groups"] for m in fac_lower)) if fac_lower else set()
        fac_types = sorted(fac["types"]) if fac else []
        if fac:
            channels += [FACTOR_TYPE_NAME.get(t, f"因子type{t}") + "(direct)"
                         for t in fac_types]
            breadth += len(fac["groups"])
        elif fac_lower_groups:
            channels.append("因子提示(同group下位技)")
            breadth += len(fac_lower_groups)
        tal = talent.get(sid, [])
        if tal:
            channels.append("卡自带talent(direct)")
            breadth += len({c for c, _ in tal})
        ev = evolved.get(sid)
        if ev:
            channels.append(f"进化:{ev['kind']}(direct)")
            breadth += 1
        if sid in scenario_gain:
            channels.append("剧本/联赛直给(direct)")
            breadth += 1
        direct = bool(sup_cards or fac or tal or ev or sid in scenario_gain)
        tier = "direct" if direct else ("group_lower" if channels else "unknown")
        # V3 稀缺分级：枚举各通道候选 (类权重, -广度, 类名, 通道标签, 是否推断)，
        # 取最易得通道定级（多通道技不因另有稀缺通道被罚）。
        sup_n = len(sup_cards or sup_lower_cards)
        sup_ssr = sum(1 for c in (sup_cards or sup_lower_cards)
                      if support_rarity.get(c) == 3)
        tal_cards = {c for c, _ in tal}
        cand = []
        if sup_n:
            if sup_n >= GENERIC_MIN_SOURCES and sup_ssr < sup_n:
                cls = "通用"
            elif sup_n <= SUPPORT_LIMITED_MAX or sup_ssr == sup_n:
                cls = "支援卡限定(代理)"
            else:
                cls = "支援卡(中)"
            cand.append((CLASS_WEIGHT[cls], -sup_n, cls,
                         f"支援卡提示{'(同group下位技)' if not sup_cards else ''}"
                         f"{sup_n}张卡(rarity3:{sup_ssr})", not sup_cards))
        if tal_cards:
            cls = ("通用" if len(tal_cards) >= GENERIC_MIN_SOURCES else
                   "卡自带限定" if len(tal_cards) <= 2 else "卡自带(中)")
            cand.append((CLASS_WEIGHT[cls], -len(tal_cards), cls,
                         f"卡自带talent{len(tal_cards)}张卡"
                         f"(need_rank最低{min(r for _, r in tal)})", False))
        if fac or fac_lower_groups:
            ftypes = fac_types or []
            cls = "种马因子·绿" if 3 in ftypes else "种马因子"
            fn = len(fac["groups"]) if fac else len(fac_lower_groups)
            cand.append((CLASS_WEIGHT[cls], -fn, cls,
                         f"因子提示{'(同group下位技)' if not fac else ''}{fn}个因子组",
                         not fac))
        if ev:
            cls = "进化·卡" if ev.get("card_id") else "进化·剧本"
            cand.append((CLASS_WEIGHT[cls], -1, cls,
                         f"进化:{ev['kind']}"
                         + (f"卡{ev['card_id']} rank{ev.get('rank')}" if ev.get("card_id")
                            else f"剧本{ev.get('scenario_id')}"), False))
        if sid in scenario_gain:
            cand.append((CLASS_WEIGHT["剧本直给"], -1, "剧本直给",
                         scenario_gain[sid], False))
        if cand:
            cw, neg_b, scarcity_class, best_channel, best_inferred = min(cand)
            breadth_best = -neg_b
        else:
            cw, scarcity_class, best_channel, best_inferred = (
                CLASS_WEIGHT["unknown"], "unknown", "表内未查到来源", False)
            breadth_best = 0
        scarcity = 1.0 / (1.0 + math.log1p(breadth_best)) if breadth_best else 1.0
        per_skill[sid] = {
            "tier": tier, "channels": channels, "breadth": breadth,
            "breadth_best": breadth_best,
            "scarcity_class": scarcity_class, "class_weight": cw,
            "best_channel": best_channel, "best_channel_inferred": best_inferred,
            "inference_weight": INFERENCE_WEIGHT if best_inferred else 0.0,
            "scarcity": round(scarcity, 4),
            "support_card_count": len(sup_cards or sup_lower_cards),
            "support_ssr_count": sum(1 for c in (sup_cards or sup_lower_cards)
                                     if support_rarity.get(c) == 3),
            "support_via_group_lower": bool(not sup_cards and sup_lower_cards),
            "factor_types": fac_types,
            "factor_group_count": len(fac["groups"]) if fac else len(fac_lower_groups),
            "factor_max_hint_level": fac["max_hint_level"] if fac else None,
            "factor_via_group_lower": bool(not fac and fac_lower_groups),
            "talent_card_count": len({c for c, _ in tal}),
            "talent_card_ids": sorted({c for c, _ in tal}),
            "talent_min_need_rank": min((r for _, r in tal), default=None),
            "factor_group_ids": sorted(fac["groups"]) if fac else [],
            "evolved": ev, "scenario_gain": scenario_gain.get(sid),
        }
    # 支援卡覆盖集（含同 group 上位技：提示白技的卡视为可覆盖金/◎，标注为推断口径）
    support_cover = {}
    for card_id, hints in card_hints.items():
        cover = set(hints)
        for h in hints:
            cover |= set(group_members.get(group_of.get(h), []))
        support_cover[card_id] = {"skills": cover,
                                  "rarity": support_rarity.get(card_id)}
    audit.update({
        "support_hint_skills": len(sup_direct),
        "support_cards_with_hints": len(card_hints),
        "factor_hint_skills": len(fac_direct),
        "talent_skills": len(talent), "evolved_skills": len(evolved),
        "tier_counts_all_skills": dict(collections.Counter(
            v["tier"] for v in per_skill.values())),
        "unknown_note": "unknown=上述 master 表内未查到来源（如部分◎绿技），"
                        "不等于游戏内不可习得；剧本事件/活动等路径表内无完整登记。",
        "hint_discount_note": "提示折扣率表内无定案数值（skill_exp scale 语义未知），未建模。",
        "scarcity_class_counts_all_skills": dict(collections.Counter(
            v["scarcity_class"] for v in per_skill.values())),
        "class_weight_design_params": dict(CLASS_WEIGHT),
        "class_weight_note": "类权重/阈值为设计参数（非游戏事实）；排序依据 master "
            "分布：提示卡数中位7、<=2张83/393、仅rarity3卡78/393；talent卡数"
            "中位2、单卡209/595；白因子每技1-2组；绿因子每技恰1组(=card_id)；"
            "卡进化每技恰1卡；剧本进化53技/9剧本。限定无 master 字段，"
            "支援卡限定为少卡/仅rarity3代理口径。",
        "factor_probability_note": "因子触发概率不在 master 表内，未建模。",
    })
    return per_skill, support_cover, audit


def learnability_of(per_skill, sid, cost, scarcity_weight=SCARCITY_WEIGHT):
    """单技可习得性条目 + 稀缺加权成本。per_skill 无此 id -> unknown。"""
    base = per_skill.get(sid) or {"tier": "unknown", "channels": [], "breadth": 0,
                                  "breadth_best": 0, "scarcity_class": "unknown",
                                  "class_weight": CLASS_WEIGHT["unknown"],
                                  "best_channel": "表内未查到来源",
                                  "best_channel_inferred": False,
                                  "inference_weight": 0.0,
                                  "scarcity": 1.0, "support_card_count": 0,
                                  "support_ssr_count": 0, "factor_types": [],
                                  "factor_group_count": 0, "factor_group_ids": [],
                                  "talent_card_count": 0, "talent_card_ids": [],
                                  "talent_min_need_rank": None, "evolved": None,
                                  "scenario_gain": None,
                                  "support_via_group_lower": False,
                                  "factor_via_group_lower": False,
                                  "factor_max_hint_level": None}
    out = dict(base)
    # V3 加权成本 = cost*(1 + 类权重 + 推断附加 + 系数*广度稀缺)，全为设计参数
    out["weighted_cost"] = round(cost * (1.0 + base.get("class_weight", 0.0)
                                         + base.get("inference_weight", 0.0)
                                         + scarcity_weight * base["scarcity"]), 1)
    return out


def _cover_skills(entry):
    return entry["skills"] if isinstance(entry, dict) else entry


def exact_support_cover(need_cover, support_cover):
    """精确最小支援卡覆盖（位掩码 DP；次目标 rarity3 卡最少）。
    need_cover 为构筑内有支援提示来源的技能集（通常 <=10）。
    返回 (chosen_card_ids, uncovered_ids)。贪心上界见 V2，V3 改精确。"""
    need = sorted(need_cover)
    if not need:
        return [], []
    idx = {sid: i for i, sid in enumerate(need)}
    cards = []
    for cid, entry in support_cover.items():
        mask = 0
        for sid in _cover_skills(entry):
            if sid in idx:
                mask |= 1 << idx[sid]
        if mask:
            rarity = entry.get("rarity") if isinstance(entry, dict) else None
            cards.append((cid, mask, 1 if rarity == 3 else 0))
    # 同 mask 只留 rarity3 最少的一张（精确性不变，大幅减 DP 规模）
    by_mask = {}
    for cid, mask, is_r3 in cards:
        if mask not in by_mask or is_r3 < by_mask[mask][2]:
            by_mask[mask] = (cid, mask, is_r3)
    cards = list(by_mask.values())
    full = (1 << len(need)) - 1
    # dp[mask] = (卡数, rarity3数, 末卡, 前驱mask)
    dp = {0: (0, 0, None, None)}
    for cid, cmask, is_r3 in cards:
        for mask, (n, r3, _, _) in list(dp.items()):
            nm = mask | cmask
            cand = (n + 1, r3 + is_r3)
            if nm not in dp or cand < dp[nm][:2]:
                dp[nm] = (cand[0], cand[1], cid, mask)
    best_mask = max(dp, key=lambda m: (bin(m).count("1"), -dp[m][0], -dp[m][1]))
    chosen, m = [], best_mask
    while m:
        _, _, cid, prev = dp[m]
        chosen.append(cid)
        m = prev
    uncovered = [need[i] for i in range(len(need)) if not (best_mask >> i) & 1]
    return sorted(chosen), uncovered


def joint_card_feasibility(ids, per_skill):
    """联合可习得性结构检查：一张育成只能是一张卡、一个剧本。
    进化·卡/继承进化锁定 card_id；talent 为唯一通道的技锁定其卡集；
    剧本进化锁定 scenario_id。返回 (feasible, forced_card, detail dict)。
    支援卡/因子通道不锁定育成卡，不在此判（概率/槽位未知，只登记）。"""
    evo_cards, talent_only, scenarios = {}, {}, {}
    for i in ids:
        e = per_skill.get(i, {})
        ev = e.get("evolved") or {}
        if ev.get("card_id"):
            evo_cards[i] = ev["card_id"]
        if ev.get("scenario_id") is not None:
            scenarios[i] = ev["scenario_id"]
        if e.get("channels") == ["卡自带talent(direct)"]:
            talent_only[i] = set(e.get("talent_card_ids", []))
    forced = set(evo_cards.values())
    feasible, reason = True, "无锁定冲突"
    if len(forced) > 1:
        feasible, reason = False, f"进化技分属多张卡 {sorted(forced)}，一张育成不可兼得"
    elif talent_only:
        common = set.intersection(*talent_only.values()) if talent_only else set()
        if forced and not (forced & common):
            feasible, reason = False, (f"进化锁定卡 {sorted(forced)} 不在 talent-only "
                                       f"技共同卡集 {sorted(common)} 内")
        elif not forced and not common:
            feasible, reason = False, "talent-only 技无共同育成卡"
        elif not forced:
            forced = set(common)
    if len(set(scenarios.values())) > 1:
        feasible, reason = False, f"剧本进化分属多剧本 {sorted(set(scenarios.values()))}"
    return feasible, sorted(forced), {
        "evolved_card_by_skill": {str(k): v for k, v in evo_cards.items()},
        "talent_only_ids": sorted(talent_only),
        "scenario_evolved_by_skill": {str(k): v for k, v in scenarios.items()},
        "reason": reason}


def build_learnability_audit(ids, per_skill, support_cover):
    """构筑级可习得性审计：unknown/绿因子/进化卡/精确支援卡覆盖/
    联合卡可行性/稀缺类构成。支援卡槽位通常 6 张、因子触发为概率
    事件——只登记量级与结构冲突，不判概率可行性。"""
    entries = {i: per_skill.get(i, {"tier": "unknown", "channels": []}) for i in ids}
    unknown = [i for i in ids if entries[i]["tier"] == "unknown"]
    group_lower = [i for i in ids if entries[i]["tier"] == "group_lower"]
    green = [i for i in ids if 3 in entries[i].get("factor_types", [])]
    white_fac = [i for i in ids if entries[i].get("factor_types")
                 and 3 not in entries[i]["factor_types"]]
    cards = set()
    for i in ids:
        ev = entries[i].get("evolved") or {}
        if ev.get("card_id"):
            cards.add(ev["card_id"])
    need_cover = {i for i in ids if entries[i].get("support_card_count")}
    chosen, uncovered = exact_support_cover(need_cover, support_cover)
    chosen_r3 = sum(1 for c in chosen
                    if isinstance(support_cover.get(c), dict)
                    and support_cover[c].get("rarity") == 3)
    feasible, forced_cards, joint = joint_card_feasibility(ids, per_skill)
    return {"unknown_source_ids": unknown,
            "group_lower_ids": group_lower,
            "green_factor_ids": green, "green_factor_count": len(green),
            "green_factor_group_card_ids": sorted(
                g for i in green for g in entries[i].get("factor_group_ids", [])),
            "white_factor_ids": white_fac,
            "evolved_card_ids": sorted(cards),
            "support_coverable_ids": sorted(need_cover),
            "min_support_cards_exact": len(chosen),
            "min_support_cards_greedy": len(chosen),  # 兼容 V2 字段名，值已为精确解
            "support_cover_card_ids": chosen,
            "support_cover_rarity3_count": chosen_r3,
            "support_cover_over_6_slots": len(chosen) > 6,
            "support_uncovered_ids": uncovered,
            "joint_feasible": feasible, "forced_card_ids": forced_cards,
            "joint_detail": joint,
            "scarcity_class_counts": dict(collections.Counter(
                entries[i].get("scarcity_class", "unknown") for i in ids)),
            "note": "支援覆盖为精确 set-cover（次目标 rarity3 最少），但只覆盖"
                    "有提示来源的技；其余技靠因子/talent/进化通道。"
                    "绿因子每技恰1个因子组(=card_id)，多绿须血统链同时含"
                    "对应卡，触发概率表内未知。联合可行性只查卡/剧本锁定"
                    "结构冲突，不含概率与槽位构成。"}


# ---------------- 配对评估（CRN） ----------------

def make_field(stats, style, focal_skills):
    """焦点 + 固定 8 对手（逃2先2差2追2，同属性、速度 ±20 确定性微扰，
    焦点槽位固定）——与矩阵场构成一致，仅属性参数化。"""
    opponents = [(1, -20), (1, 10), (2, -10), (2, 0), (3, -10), (3, 10), (4, 0), (4, 20)]
    horses = []
    for i, (st, dsp) in enumerate(opponents):
        s = dict(stats); s["speed"] += dsp
        horses.append({"name": f"对手{i+1}{STYLE_NAME[st]}", "style": st,
                       "stats": s, "skills": []})
    horses.insert(4, {"name": "焦点", "style": style, "stats": dict(stats),
                      "skills": focal_skills})
    return horses


_W = {}  # worker 全局：course_id/style/stats/specs


def _worker_init(course_id, style, stats, specs, background=None, meta=None):
    _W.update(course_id=course_id, style=style, stats=stats, specs=specs,
              background=background or {}, meta=meta or {})


def _eval_task(task):
    """task=(ids, inert_ids, seeds, baselines) → 配对 Δ 与事件汇总。
    ids=购买选择；实际参战=背景+选择替换合成（effective_ids）；
    inert_ids=消融只去效果保留发动的技能（LOO 主口径）。"""
    from engine import simulate
    ids, inert_ids, seeds, baselines = task
    cfg = {"course_id": _W["course_id"], "temptation": False, "start_delay": False,
           "sample_every_ticks": 99999, "wiz_buff_types": ex.WIZ_BUFF_TYPES}
    eff = ex.effective_ids(list(_W["background"]), list(ids), _W["meta"])
    specs = []
    for i in eff:
        spec = _W["background"][i] if i in _W["background"] else _W["specs"][i]
        specs.append(ex.inert_spec(spec) if i in inert_ids else spec)
    deltas, ranks, stub = [], [], set()
    per_skill = {i: {"fired_seeds": 0, "effective_events": 0, "reasons": collections.Counter(),
                     "trigger_pos": [], "benefit_m": [], "pasedown_events": 0} for i in ids}
    for seed, base in zip(seeds, baselines):
        r = simulate(cfg, make_field(_W["stats"], _W["style"], specs), seed=seed)
        focal = next(x for x in r["rankings"] if x["name"] == "焦点")
        deltas.append(base - focal["time"])
        ranks.append(focal.get("rank"))
        stub |= set(r["meta"].get("stub_hits", []))
        fired_here = set()
        for e in r["skill_events"]:
            if e.get("horse") != "焦点":
                continue
            sid = e.get("skill_id", e.get("id"))
            if sid not in per_skill:  # 事件无 id 时按名称回退匹配
                sid = next((i for i in ids if _W["specs"][i]["name"] == e.get("skill")), None)
            if sid is None:
                continue
            ps = per_skill[sid]
            fired_here.add(sid)
            if e.get("effective"):
                ps["effective_events"] += 1
            for rr in e.get("ineffective_reasons", []):
                ps["reasons"][next((k for k, pat in ex.REASON_TAXONOMY if pat in rr), rr)] += 1
            if e.get("mode") == "pasedown":
                ps["pasedown_events"] += 1
            if e.get("pos") is not None:
                ps["trigger_pos"].append(e["pos"])
            if e.get("benefit_m"):
                ps["benefit_m"].append(e["benefit_m"])
        for sid in fired_here:
            per_skill[sid]["fired_seeds"] += 1
    for ps in per_skill.values():
        ps["reasons"] = dict(ps["reasons"])
    return {"ids": list(ids), "deltas": deltas, "ranks": ranks,
            "stub_hits": sorted(stub), "per_skill": {str(k): v for k, v in per_skill.items()}}


def objective(deltas):
    return J_MED_W * statistics.median(deltas) + J_MEAN_W * statistics.mean(deltas)


def summarize_eval(raw, cost):
    d = raw["deltas"]
    sd = statistics.stdev(d) if len(d) > 1 else 0.0
    se = sd / math.sqrt(len(d)) if d else 0.0
    return {"ids": raw["ids"], "cost": cost, "n_seeds": len(d),
            "delta_median_s": round(statistics.median(d), 4),
            "delta_mean_s": round(statistics.mean(d), 4),
            "delta_sd_s": round(sd, 4), "delta_mean_se_s": round(se, 4),
            "delta_mean_ci95_s": [round(statistics.mean(d) - 1.96 * se, 4),
                                  round(statistics.mean(d) + 1.96 * se, 4)],
            "delta_min_s": round(min(d), 4), "delta_max_s": round(max(d), 4),
            "J": round(objective(d), 4),
            "deltas_s": [round(x, 4) for x in d], "ranks": raw["ranks"],
            "rank_median": statistics.median([r for r in raw["ranks"] if r is not None]),
            "stub_hits": raw["stub_hits"]}


class Evaluator:
    """带缓存的批量配对评估。同一 (技能集, 种子块) 只跑一次。"""

    def __init__(self, course_id, style, stats, specs, cost_of, workers=4,
                 cache_path=None, background=None, meta=None):
        """background={id:spec} 背景技能（参战不计预算，基线=仅背景）；
        meta=购买层元数据（替换合成用）。cost_of 为增量价。"""
        self.course_id, self.style, self.stats = course_id, style, stats
        self.specs, self.cost_of, self.workers = specs, cost_of, workers
        self.background, self.meta = background or {}, meta or {}
        self.cache = {}
        self.baselines = {}   # seed -> baseline time
        self.n_sims = 0
        self.n_cache_hits = 0
        self._pool = None
        self.cache_path = cache_path
        _worker_init(course_id, style, stats, specs, self.background, self.meta)
        if cache_path:
            self._load_cache()

    def _fingerprint(self):
        h = hashlib.sha256()
        h.update(json.dumps([self.course_id, self.style, self.stats],
                            sort_keys=True).encode())
        h.update(json.dumps({str(k): v for k, v in sorted(self.specs.items())},
                            sort_keys=True, ensure_ascii=False,
                            default=str).encode())
        h.update(json.dumps({str(k): v for k, v in
                             sorted(self.background.items())},
                            sort_keys=True, ensure_ascii=False,
                            default=str).encode())
        h.update(json.dumps({str(k): v for k, v in sorted(self.meta.items())},
                            sort_keys=True, ensure_ascii=False,
                            default=str).encode())
        for fn in ("sim.py", "course.py", "params.py", "skills.py", "rng.py"):
            with open(os.path.join(ROOT, "engine", fn), "rb") as f:
                h.update(f.read())
        return h.hexdigest()

    def _load_cache(self):
        """断点续跑缓存（JSONL 追加）：指纹含赛道/跑法/属性/技能规格/
        引擎哈希，指纹不符整文件作废。同种子确定性，命中不改变数值。"""
        fp = self._fingerprint()
        self._cache_fp = fp
        if os.path.isfile(self.cache_path):
            try:
                with open(self.cache_path, encoding="utf-8") as f:
                    head = json.loads(f.readline())
                    if head.get("fingerprint") == fp:
                        for line in f:
                            e = json.loads(line)
                            if "baseline" in e:
                                self.baselines[e["baseline"][0]] = e["baseline"][1]
                            else:
                                self.cache[(tuple(e["ids"]),
                                            tuple(e.get("inert", [])),
                                            tuple(e["seeds"]))] = e["eval"]
                        return
            except Exception:
                pass
            self.cache, self.baselines = {}, {}
        os.makedirs(os.path.dirname(os.path.abspath(self.cache_path)),
                    exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"fingerprint": fp}) + "\n")

    def _append_cache(self, entries):
        if not self.cache_path:
            return
        with open(self.cache_path, "a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")

    def close(self):
        if self._pool is not None:
            self._pool.shutdown()
            self._pool = None

    def ensure_baselines(self, seeds):
        missing = [s for s in seeds if s not in self.baselines]
        if not missing:
            return
        from engine import simulate
        cfg = {"course_id": self.course_id, "temptation": False, "start_delay": False,
               "sample_every_ticks": 99999, "wiz_buff_types": ex.WIZ_BUFF_TYPES}
        for s in missing:
            r = simulate(cfg, make_field(
                self.stats, self.style,
                [self.background[i] for i in self.background]), seed=s)
            self.baselines[s] = next(x for x in r["rankings"] if x["name"] == "焦点")["time"]
            self.n_sims += 1
            self._append_cache([{"baseline": [s, self.baselines[s]]}])

    def eval_many(self, id_sets, seeds, inert_sets=None):
        """id_sets: list[tuple]；inert_sets 与之同序（消融只去效果保留发动
        的技能集，缺省空）。返回同序 summarize_eval 列表（含 raw 事件）。"""
        self.ensure_baselines(seeds)
        inert_sets = inert_sets or [()] * len(id_sets)
        keys = [(tuple(sorted(ids)), tuple(sorted(inert)), tuple(seeds))
                for ids, inert in zip(id_sets, inert_sets)]
        todo = [k for k in dict.fromkeys(keys) if k not in self.cache]
        # 分块评估+逐块落盘缓存：VM 重启最多丢一块（8 构筑），数值不变
        for i in range(0, len(todo), 8):
            chunk = todo[i:i + 8]
            tasks = [(ids, inert, sd, tuple(self.baselines[s] for s in sd))
                     for ids, inert, sd in chunk]
            if self.workers > 1 and len(tasks) > 1:
                if self._pool is None:
                    self._pool = ProcessPoolExecutor(
                        max_workers=self.workers, initializer=_worker_init,
                        initargs=(self.course_id, self.style, self.stats,
                                  self.specs, self.background, self.meta))
                raws = list(self._pool.map(_eval_task, tasks))
            else:
                raws = [_eval_task(t) for t in tasks]
            self.n_sims += sum(len(sd) for _, _, sd in chunk)
            entries = []
            for k, raw in zip(chunk, raws):
                cost = sum(self.cost_of[i] for i in k[0])
                self.cache[k] = dict(summarize_eval(raw, cost), per_skill=raw["per_skill"])
                entries.append({"ids": list(k[0]), "inert": list(k[1]),
                                "seeds": list(k[2]), "eval": self.cache[k]})
            self._append_cache(entries)
        self.n_cache_hits += len(keys) - len(todo)
        return [self.cache[k] for k in keys]

    def eval_one(self, ids, seeds, inert=()):
        return self.eval_many([tuple(ids)], seeds, [tuple(inert)])[0]


# ---------------- 单技能判定 / 组合合法性 / 帕累托 ----------------

def classify_single(row, ev, n_seeds, lot):
    """三层判定（有效 Δ中位>0.01 且发动≥60% 种子，V1 的 3/5 同比例推广）。"""
    branch = ex.choose_branch(row)
    is_passive = bool(branch["effects"]) and all(
        e["type"] in (1, 2, 3, 4, 5) for e in branch["effects"])
    ps = ev["per_skill"].get(str(row["id"]), {})
    fired = ps.get("fired_seeds", 0)
    reasons = collections.Counter(ps.get("reasons", {}))
    if ps.get("pasedown_events"):
        reasons["放缓PaseDown中发动"] += ps["pasedown_events"]
    med = ev["delta_median_s"]
    if is_passive:
        fired = n_seeds
        expected = med
        verdict = "有效(常驻)" if med > 0.01 else "能发动但无效(常驻无收益)"
        if med <= 0.01:
            reasons["常驻属性未转化为用时收益(体力/属性非瓶颈)"] += 1
    elif fired == 0:
        expected = 0.0
        verdict = "不能发动(条件窗口不存在/未满足)"
        reasons["条件窗口不存在或本场进程未满足"] += 1
        if ex.dependency_info(branch["precondition"],
                              branch["condition"])["history_dependent"]:
            reasons["前提依赖发动史(单技/背景下前提未满足,不等于真不能发动)"] += 1
    else:
        expected = med * lot * min(1.0, fired / (n_seeds * 2 / 3))
        if med > 0.01 and fired >= math.ceil(n_seeds * 3 / 5):
            verdict = "有效"
        elif med > 0.01:
            verdict = "有效但发动不稳定"
        else:
            verdict = "能发动但无效"
            if not reasons:
                reasons["发动后用时无改善(位置/封堵/进程稀释)"] += 1
    trig = ps.get("trigger_pos", [])
    benefit = ps.get("benefit_m", [])
    return {"passive": is_passive, "fired_seeds": fired,
            "effective_events": ps.get("effective_events", 0),
            "trigger_pos_median": round(statistics.median(trig), 1) if trig else None,
            "benefit_m_median": round(statistics.median(benefit), 3) if benefit else None,
            "expected_delta_s": round(expected, 4), "verdict": verdict,
            "reasons": dict(reasons)}


def combo_legal(ids, pool_by_id, budget, background_ids=(), meta=None):
    """增量预算 + 购买层替换约束（金/白/○/◎同 group 不叠加、进化/原技
    互斥、同原技多进化方向互斥、不重复/降级购背景技；委托
    exhaustive.purchase_legal）+ V3 联合卡/剧本锁定（pool 行无 _learn
    时跳过联合检查，供纯逻辑测试）。_cost 已是增量价。"""
    if sum(pool_by_id[i]["_cost"] for i in ids) > budget:
        return False
    if meta is None:
        meta = {i: ex.purchase_meta_of(pool_by_id[i]) for i in pool_by_id}
    if not ex.purchase_legal(list(ids), list(background_ids), meta)[0]:
        return False
    if ids and all("_learn" in pool_by_id[i] for i in ids):
        per = {i: pool_by_id[i]["_learn"] for i in ids}
        feasible, _, _ = joint_card_feasibility(ids, per)
        if not feasible:
            return False
    return True


def pareto_front(points):
    """points: list[dict(cost, J, ...)] → 非支配集（成本↓、J↑），按成本升序。
    同成本只留 J 最高者。"""
    best_by_cost = {}
    for p in points:
        c = p["cost"]
        if c not in best_by_cost or p["J"] > best_by_cost[c]["J"]:
            best_by_cost[c] = p
    front, best_j = [], -math.inf
    for c in sorted(best_by_cost):
        p = best_by_cost[c]
        if p["J"] > best_j:
            front.append(p)
            best_j = p["J"]
    return front


# ---------------- 搜索：贪心 + 局部搜索 ----------------

def greedy_path(ev, candidates, pool_by_id, budget, seeds, mode, archive):
    """真引擎贪心：逐轮对每个可加候选做 CRN 配对评估，取边际最优者。
    mode='eff' 按边际J/sqrt(稀缺加权成本/100)，mode='abs' 按边际J。
    预算约束用增量价（无背景/实际价时=need_point，combo_legal）。"""
    cur, cur_ev = (), ev.eval_one((), seeds)
    archive[tuple(sorted(cur))] = dict(cur_ev, source=f"greedy-{mode}-prefix0")
    path = []
    for step in range(12):
        feasible = [c for c in candidates
                    if c not in cur and combo_legal(
                        cur + (c,), pool_by_id, budget,
                        background_ids=tuple(ev.background), meta=ev.meta or None)]
        if not feasible:
            break
        evals = ev.eval_many([cur + (c,) for c in feasible], seeds)
        scored = []
        for c, e in zip(feasible, evals):
            marginal = e["J"] - cur_ev["J"]
            wcost = pool_by_id[c].get("_weighted_cost", pool_by_id[c]["_cost"])
            # 增量价可为 0（抵扣估计，price_uncertain 标注）：效率分母下限
            # 10pt 防免费技能支配搜索，结论须实际价复核（见 purchase 口径）
            score = (marginal / math.sqrt(max(wcost, 10.0) / 100.0)
                     if mode == "eff" else marginal)
            scored.append((score, marginal, -c, c, e))
        scored.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        score, marginal, _, pick, pick_ev = scored[0]
        if marginal <= GREEDY_MIN_MARGINAL_J:
            break
        cur = tuple(sorted(cur + (pick,)))
        cur_ev = pick_ev
        path.append({"step": step + 1, "added": pick, "marginal_J": round(marginal, 4),
                     "cost": cur_ev["cost"], "J": cur_ev["J"],
                     "delta_median_s": cur_ev["delta_median_s"]})
        archive[cur] = dict(cur_ev, source=f"greedy-{mode}-prefix{step + 1}")
    return cur, cur_ev, path


def local_search(ev, start, candidates, pool_by_id, budget, seeds, single_expected,
                 archive, label, max_iter=3):
    """局部搜索：删一 / 加一 / 换一邻域。换邻域数量大，先按单技期望差代理
    预筛 Top12 再引擎复核（代理只做候选生成，不做结论）。"""
    cur, cur_ev = tuple(sorted(start)), ev.eval_one(start, seeds)
    history = []
    for it in range(max_iter):
        neighbors = {}  # ids -> move 描述
        for out_id in cur:
            neighbors[tuple(x for x in cur if x != out_id)] = f"删{out_id}"
        for c in candidates[:LOCAL_ADD_TOP]:
            if c not in cur and combo_legal(cur + (c,), pool_by_id, budget):
                neighbors[tuple(sorted(cur + (c,)))] = f"加{c}"
        swaps = []
        for out_id in cur:
            for c in candidates[:LOCAL_SWAP_POOL]:
                if c in cur:
                    continue
                cand = tuple(sorted([x for x in cur if x != out_id] + [c]))
                if combo_legal(cand, pool_by_id, budget,
                               background_ids=tuple(ev.background),
                               meta=ev.meta or None):
                    gain = single_expected.get(c, 0) - single_expected.get(out_id, 0)
                    swaps.append((gain, cand, f"换{out_id}->{c}"))
        for _, cand, desc in sorted(swaps, key=lambda x: -x[0])[:LOCAL_SWAP_PRESCREEN]:
            neighbors.setdefault(cand, desc)
        neighbors.pop(cur, None)
        if not neighbors:
            break
        id_sets = list(neighbors)
        evals = ev.eval_many(id_sets, seeds)
        best_i = max(range(len(id_sets)), key=lambda i: evals[i]["J"])
        history.append({"iter": it + 1, "neighbors_evaluated": len(id_sets),
                        "best_move": neighbors[id_sets[best_i]],
                        "best_J": evals[best_i]["J"], "cur_J": cur_ev["J"]})
        if evals[best_i]["J"] - cur_ev["J"] <= LOCAL_MIN_IMPROVE_J:
            break
        cur, cur_ev = id_sets[best_i], evals[best_i]
        archive[cur] = dict(cur_ev, source=f"{label}-iter{it + 1}")
    return cur, cur_ev, history


# ---------------- 场景运行 ----------------

def _j_of(deltas):
    return round(objective(deltas), 4) if deltas else None


def selection_bias(confirm_points, singles, archive):
    """选择偏差量化（预注册口径，只报不选）：
    A) confirm 点三块 J 差：screen-confirm / screen-holdout / confirm-holdout
       （confirm 点由 screen 前沿+搜索选出，差值即条件选择偏差的实测收缩）；
    B) 5-seed 赢家诅咒复演：单技按 screen 前5 seed 的 J 排名取 Top10，
       对比其前5 J 与其余15 seed J（同批数据切分，无额外模拟）；
    C) 构筑同法：archive 全部已评估构筑按前5 J 取 Top10 对比其余15。"""
    def diffs(key_a, key_b):
        vals = [round(p[key_a] - p[key_b], 4) for p in confirm_points
                if p.get(key_a) is not None and p.get(key_b) is not None
                and p["cost"] > 0]
        if not vals:
            return None
        return {"n": len(vals), "mean": round(statistics.mean(vals), 4),
                "median": round(statistics.median(vals), 4),
                "min": min(vals), "max": max(vals), "values": vals}
    out = {"confirm_points_J_diff": {
               "screen_minus_confirm": diffs("screen_J", "J"),
               "screen_minus_holdout": diffs("screen_J", "holdout_J"),
               "confirm_minus_holdout": diffs("J", "holdout_J")},
           "note": "正值=前块高估（选择偏差收缩）；confirm点为screen选出集，"
                   "非随机样本，差值是条件偏差而非无偏估计。holdout只报不选。"}
    def curse(items, label):
        scored = []
        for name, deltas in items:
            if len(deltas) >= 10:
                scored.append((name, _j_of(deltas[:5]), _j_of(deltas[5:])))
        scored.sort(key=lambda x: -x[1])
        top = scored[:10]
        if not top:
            return None
        shrink = [round(a - b, 4) for _, a, b in top]
        return {"label": label, "top10": [{"id_or_ids": n, "J_first5": a,
                                           "J_rest": b} for n, a, b in top],
                "mean_shrinkage": round(statistics.mean(shrink), 4),
                "median_shrinkage": round(statistics.median(shrink), 4)}
    out["five_seed_curse_singles"] = curse(
        [(x["id"], x["deltas_s"]) for x in singles], "单技")
    out["five_seed_curse_builds"] = curse(
        [(list(k), v["deltas_s"]) for k, v in archive.items() if k], "构筑")
    return out


def _block_stability(e):
    d = e["deltas_s"]
    half = len(d) // 2
    return {"n_seeds": len(d), "J": e["J"],
            "delta_median_s": e["delta_median_s"], "delta_mean_s": e["delta_mean_s"],
            "delta_mean_ci95_s": e["delta_mean_ci95_s"],
            "delta_min_s": e["delta_min_s"], "delta_max_s": e["delta_max_s"],
            "positive_rate": round(sum(1 for x in d if x > 0) / len(d), 3) if d else None,
            "rank_median": e["rank_median"],
            "J_first_half": _j_of(d[:half]) if half else None,
            "J_second_half": _j_of(d[half:]) if half else None}


def build_full_audit(ids, label, ev, blocks, singles_by_id, per_skill,
                     support_cover, pool_by_id, ura):
    """推荐构筑逐技能审计（V3）：可习得性（类/通道/tier）+ 联合可习得性
    + 无效风险三层（单技判定/构筑内发动/leave-one-out 边际）+ 种子
    稳定性（三块 J/正率/CI/半块）。LOO 在 confirm+holdout 两块评估，
    边际<=0.005 标冗余风险（阈值同局部搜索最小改进，设计参数）。
    消融主口径 inert 只去效果保留发动（借 mioX 思想）：此前整技删除
    LOO 会连带杀死依赖发动史的技能、把其收益重复记到被删技能头上；
    整技删除边际保留作对照（loo_removal_marginal_J），两口径差=
    发动史/前提耦合。dependent_ids 标注构筑内依赖本技发动史者。"""
    ids = tuple(sorted(ids))
    block_evals = {blk: ev.eval_one(ids, blocks[blk])
                   for blk in ("screen", "confirm", "holdout")}
    # 双口径 LOO 批量评估（同块合并 eval_many 走 worker 并行，数值不变）
    loo = {drop: {} for drop in ids}
    loo_removal = {drop: {} for drop in ids}
    for blk in ("confirm", "holdout"):
        inert_evals = ev.eval_many([ids] * len(ids), blocks[blk],
                                   [(drop,) for drop in ids])
        removal_evals = ev.eval_many(
            [tuple(i for i in ids if i != drop) for drop in ids], blocks[blk])
        for drop, e_inert, e_removed in zip(ids, inert_evals, removal_evals):
            loo[drop][blk] = e_inert
            loo_removal[drop][blk] = e_removed
    cond_by_id = {i: [singles_by_id[i]["precondition"],
                      singles_by_id[i]["condition"]] for i in ids}
    rows = []
    for sid in ids:
        sg = singles_by_id[sid]
        ln = sg["learnability"]
        fired = {}
        for blk in ("confirm", "holdout"):
            ps = block_evals[blk].get("per_skill", {}).get(str(sid), {})
            fired[blk] = {"fired_seeds": ps.get("fired_seeds", 0),
                          "n_seeds": len(blocks[blk]),
                          "effective_events": ps.get("effective_events", 0),
                          "reasons": ps.get("reasons", {})}
        loo_marg = {blk: round(block_evals[blk]["J"] - loo[sid][blk]["J"], 4)
                    for blk in ("confirm", "holdout")}
        loo_removal_marg = {blk: round(
            block_evals[blk]["J"] - loo_removal[sid][blk]["J"], 4)
            for blk in ("confirm", "holdout")}
        dependent = ex.dependent_ids_of(sid, cond_by_id)
        risks = []
        if sg["verdict"].startswith("不能发动"):
            risks.append("单技不能发动(三层:条件窗口不存在/未满足)")
        elif "无效" in sg["verdict"]:
            risks.append("单技发动但无效(三层:效果未转化收益)")
        elif "不稳定" in sg["verdict"]:
            risks.append("单技有效但发动不稳定")
        if not sg["passive"]:
            for blk in ("confirm", "holdout"):
                rate = fired[blk]["fired_seeds"] / max(1, fired[blk]["n_seeds"])
                if rate < 0.6:
                    risks.append(f"构筑内{blk}发动率{rate:.0%}<60%")
        if loo_marg["confirm"] <= LOCAL_MIN_IMPROVE_J and \
                loo_marg["holdout"] <= LOCAL_MIN_IMPROVE_J:
            risks.append("LOO边际双块<=0.005(冗余/被同构筑其他技覆盖)")
        elif loo_marg["confirm"] <= 0 or loo_marg["holdout"] <= 0:
            risks.append("LOO边际单块<=0(种子块间不稳定)")
        if ln["tier"] == "unknown":
            risks.append("来源unknown(表内未查到)")
        if ln.get("best_channel_inferred"):
            risks.append("最易得通道为group_lower推断(非表内直达)")
        if ln.get("class_weight", 0) >= CLASS_WEIGHT["种马因子"]:
            risks.append(f"高稀缺类:{ln['scarcity_class']}")
        rows.append({
            "id": sid, "name": sg["name"], "pool_layer": sg["pool_layer"],
            "cost": sg["cost"], "weighted_cost": ln["weighted_cost"],
            "scarcity_class": ln["scarcity_class"], "class_weight": ln["class_weight"],
            "best_channel": ln["best_channel"], "tier": ln["tier"],
            "channels": ln["channels"],
            "single_verdict": sg["verdict"],
            "single_delta_median_s": sg["delta_median_s"],
            "single_expected_delta_s": sg["expected_delta_s"],
            "single_fired": f"{sg['fired_seeds']}/{len(blocks['screen'])}",
            "single_reasons": sg["reasons"],
            "in_build_fired": fired, "loo_marginal_J": loo_marg,
            "loo_ablation": "inert只去效果保留发动(主口径)",
            "loo_removal_marginal_J": loo_removal_marg,
            "dependent_ids": dependent,
            "list_cost": sg.get("list_cost"), "credit": sg.get("credit"),
            "price_source": sg.get("price_source"),
            "price_uncertain": sg.get("price_uncertain"),
            "dependency": sg.get("dependency"),
            "risk_flags": risks})
    joint = build_learnability_audit(ids, per_skill, support_cover)
    stab = {blk: _block_stability(block_evals[blk]) for blk in block_evals}
    return {"label": label, "ids": list(ids),
            "names": [_name_of(ura, i) for i in ids],
            "cost": sum(pool_by_id[i]["_cost"] for i in ids),
            "weighted_cost": round(sum(pool_by_id[i]["_weighted_cost"] for i in ids), 1),
            "joint_learnability": joint,
            "seed_stability": stab,
            "shrinkage_screen_minus_confirm_J": round(
                stab["screen"]["J"] - stab["confirm"]["J"], 4),
            "shrinkage_confirm_minus_holdout_J": round(
                stab["confirm"]["J"] - stab["holdout"]["J"], 4),
            "per_skill": rows,
            "risk_skill_ids": [r["id"] for r in rows if r["risk_flags"]],
            "note": "Δ/J/发动率均为模型内相对量（force口径），非真实胜率/发动率；"
                    "LOO主口径inert只去效果保留发动，整技删除边际作对照，"
                    "差值=发动史/前提耦合；负边际不等于技能本身有害。"}



def run_scenario(ground, dt, style, course_id, stats, budget, workers=4,
                 n_specific=72, n_generic=24, n_evolved=8,
                 learnability="filter", scarcity_weight=SCARCITY_WEIGHT,
                 seed_blocks=None, cache_path=None, verbose=False,
                 background_ids=(), actual_prices=None):
    t0 = time.time()
    skills, need, ura, courses, rcs, base_of = mx.load_data()
    course, rcs_row = courses[course_id], rcs[course_id]
    assert rcs_row["ground"] == ground and rcs_row["distance"] == course["distance_m"]
    pool, audit = build_pool(skills, need, base_of, ground, dt, style, course, rcs_row,
                             n_specific, n_generic, n_evolved)
    per_skill_learn, support_cover, learn_audit = load_learnability()
    # 购买层（借 mioX 思想）：背景技能参战不计预算、实际价优先、增量价
    # 前置抵扣、金白/○◎/进化方向替换不叠加。_cost 改为增量价（搜索/预算
    # 口径），_list_cost 保留列表价；无背景/实际价时增量价=列表价不变。
    actual_prices = {int(k): v for k, v in (actual_prices or {}).items()}
    background_ids = list(dict.fromkeys(background_ids or ()))
    skills_by_id = {r["id"]: r for r in skills}
    background, meta = {}, {}
    for bid in background_ids:
        if bid not in skills_by_id:
            raise ValueError(f"背景技能 id={bid} 不在 skill_data 实物中")
        background[bid] = ex.background_spec(skills_by_id[bid], ura,
                                             course["distance_m"])
        brow = skills_by_id[bid]
        meta[bid] = {"group_id": brow["group_id"], "rarity": brow["rarity"],
                     "base_skill_id": None, "evolution_key": None,
                     "list_price": need.get(bid)}
    for r in pool:
        ev_info = (per_skill_learn.get(r["id"], {}) or {}).get("evolved") or {}
        if ev_info.get("card_id") and ev_info.get("rank") is not None:
            r["_evolution_key"] = f"card:{ev_info['card_id']}-rank:{ev_info['rank']}"
        elif ev_info.get("scenario_id") is not None:
            r["_evolution_key"] = (f"scenario:{ev_info['scenario_id']}"
                                   f"-base:{ev_info.get('base_skill_id')}")
        elif r.get("_base_skill_id"):
            r["_evolution_key"] = f"base:{r['_base_skill_id']}"
        r["_list_cost"] = r["_cost"]
        meta[r["id"]] = ex.purchase_meta_of(r)
    for r in pool:
        price = ex.purchase_cost([r["id"]], background_ids, meta,
                                 actual_prices)["per_skill"][0]
        legal = ex.purchase_legal([r["id"]], background_ids, meta)
        r["_cost"] = price["incremental_price"]
        r["_credit"] = price["credit"]
        r["_price_source"] = price["price_source"]
        r["_price_uncertain"] = price["price_uncertain"]
        r["_purchasable"] = legal[0]
        r["_purchase_illegal_reason"] = None if legal[0] else legal[1]
        r["_learn"] = learnability_of(per_skill_learn, r["id"], r["_cost"],
                                      scarcity_weight)
        r["_weighted_cost"] = r["_learn"]["weighted_cost"]
    pool_by_id = {r["id"]: r for r in pool}
    specs = {r["id"]: mx.inline_skill(r, ura, rcs_row["turn"]) for r in pool}
    cost_of = {r["id"]: r["_cost"] for r in pool}
    ev = Evaluator(course_id, style, stats, specs, cost_of, workers=workers,
                   cache_path=cache_path, background=background, meta=meta)
    def log(msg):
        if verbose:
            print(f"[{time.time()-t0:.0f}s sims={ev.n_sims} "
                  f"cache_hits={ev.n_cache_hits}] {msg}", flush=True)
    log(f"pool={len(pool)} cache={cache_path}")
    blocks = seed_blocks or SEED_BLOCKS
    screen, confirm, holdout = (blocks[k] for k in ("screen", "confirm", "holdout"))
    lot = ex.lot_probability(stats["wiz"])

    # 1) 单技能边际收益（screen 块 CRN 配对）
    single_evals = ev.eval_many([(r["id"],) for r in pool], screen)
    log("singles done")
    singles = []
    for row, e in zip(pool, single_evals):
        branch = ex.choose_branch(row)
        cond = (branch["precondition"] + " " + branch["condition"]).strip()
        cls = classify_single(row, e, len(screen), lot)
        singles.append({
            "id": row["id"], "name": ura.get(row["id"]) or f"(ura无名 id={row['id']})",
            "pool_layer": row["_pool_layer"],
            "kind": ("进化固有/进化技" if row["rarity"] == 6 else
                     "继承固有" if 900000 <= row["id"] < 1000000 else "普通白/金"),
            "base_skill_id": row.get("_base_skill_id"),
            "cost_source": row.get("_cost_source", "need_point实物"),
            "rarity": row["rarity"], "group_id": row["group_id"], "cost": row["_cost"],
            "list_cost": row["_list_cost"], "credit": row["_credit"],
            "price_source": row["_price_source"],
            "price_uncertain": row["_price_uncertain"],
            "purchasable": row["_purchasable"],
            "purchase_illegal_reason": row["_purchase_illegal_reason"],
            "evolution_key": row.get("_evolution_key"),
            "dependency": ex.dependency_info(branch["precondition"],
                                             branch["condition"]),
            "class": ex.skill_class(cond, [{"type": x["type"]} for x in branch["effects"]]),
            "precondition": branch["precondition"], "condition": branch["condition"],
            "duration_s": round(branch["duration_s"], 3),
            "effects": [{"type": x["type"], "kind": ex.EFFECT_NAME.get(x["type"], f"type{x['type']}"),
                         "value": x["value"], "wiz_boost_eligible": x["type"] in ex.WIZ_BUFF_TYPES}
                        for x in branch["effects"]],
            "delta_median_s": e["delta_median_s"], "delta_mean_s": e["delta_mean_s"],
            "delta_sd_s": e["delta_sd_s"], "delta_mean_ci95_s": e["delta_mean_ci95_s"],
            "deltas_s": e["deltas_s"], "stub_hits": e["stub_hits"], **cls,
            "learnability": row["_learn"],
            "efficiency_per_100pt": round(cls["expected_delta_s"] / row["_cost"] * 100, 5)
            if row["_cost"] else None,
        })
    singles.sort(key=lambda x: -x["expected_delta_s"])
    single_expected = {s["id"]: s["expected_delta_s"] for s in singles}
    verdict_counts = collections.Counter(s["verdict"] for s in singles)
    reason_counts = collections.Counter()
    for s in singles:
        if "无效" in s["verdict"] or "不能发动" in s["verdict"]:
            for k in s["reasons"]:
                reason_counts[k] += 1

    # 2) 贪心（两路）+ 局部搜索（screen 块）
    # 可习得性过滤：unknown 来源技不进候选（filter 模式），被排除者登记；
    # 性价比排序用稀缺加权成本。
    for s in singles:
        s["efficiency_weighted_per_100pt"] = round(
            s["expected_delta_s"] / max(s["learnability"]["weighted_cost"], 10.0)
            * 100, 5)
    cand_ids, excluded_unknown = [], []
    ranked = (singles[:CAND_TOP_EXPECTED] + sorted(
        singles, key=lambda x: -(x["efficiency_weighted_per_100pt"] or 0))[:CAND_TOP_EFF])
    for s in ranked:
        if s["expected_delta_s"] <= 0.005 or s["id"] in cand_ids:
            continue
        if not s["purchasable"]:
            continue
        if learnability == "filter" and s["learnability"]["tier"] == "unknown":
            excluded_unknown.append({"id": s["id"], "name": s["name"],
                                     "expected_delta_s": s["expected_delta_s"]})
            continue
        cand_ids.append(s["id"])
    # 前提依赖技不永久剔除（借 mioX 审计思想）：计数型前提技单技期望可<=0
    # （前提缺失），但随构筑变大价值上升；贪心逐轮重算边际（非永久剔除），
    # 故额外纳入候选（上限8，仍受可习得性过滤与购买合法性约束）。
    dependent_candidates = []
    for s in singles:
        if len(dependent_candidates) >= 8:
            break
        if (s["id"] not in cand_ids and s["purchasable"]
                and s["dependency"]["history_dependent"]
                and not (learnability == "filter"
                         and s["learnability"]["tier"] == "unknown")):
            cand_ids.append(s["id"])
            dependent_candidates.append(s["id"])
    archive = {}
    searches = {}
    for mode in ("eff", "abs"):
        ids, e, path = greedy_path(ev, cand_ids, pool_by_id, budget, screen, mode, archive)
        searches[f"greedy_{mode}"] = {"ids": list(ids), "eval": _strip(e), "path": path}
        log(f"greedy_{mode} done ids={list(ids)}")
    for mode in ("eff", "abs"):
        start = tuple(searches[f"greedy_{mode}"]["ids"])
        ids, e, hist = local_search(ev, start, cand_ids, pool_by_id, budget, screen,
                                    single_expected, archive, f"local-from-greedy-{mode}")
        searches[f"local_from_greedy_{mode}"] = {"ids": list(ids), "eval": _strip(e),
                                                 "history": hist}
        log(f"local_{mode} done ids={list(ids)}")

    # 3) 矩阵推荐组合（同协议复核；矩阵池 ⊂ 本池，ids 必然可评估）
    matrix_cmp = load_matrix_cell(ground, dt, style)
    matrix_ids = {}
    if matrix_cmp:
        for name in ("beam", "greedy"):
            ids = tuple(matrix_cmp["combos"][name]["ids"])
            if all(i in pool_by_id for i in ids) and combo_legal(
                    ids, pool_by_id, budget, background_ids=tuple(background_ids),
                    meta=meta):
                matrix_ids[name] = ids
                archive[ids] = dict(ev.eval_one(ids, screen), source=f"matrix-{name}")

    # 4) 帕累托：screen 前沿 + 关键构筑 → confirm 块复核 → confirm 前沿
    screen_front = pareto_front([dict(v, ids=list(k)) for k, v in archive.items()])
    confirm_candidates = {}
    for p in screen_front:
        confirm_candidates[tuple(p["ids"])] = p["source"]
    for name, s in searches.items():
        confirm_candidates[tuple(s["ids"])] = name
    for name, ids in matrix_ids.items():
        confirm_candidates[ids] = f"matrix-{name}"
    confirm_candidates[()] = "empty-baseline"
    confirm_evals = ev.eval_many(list(confirm_candidates), confirm)
    confirm_points = []
    for ids, e in zip(confirm_candidates, confirm_evals):
        confirm_points.append(dict(
            _strip(e), source=confirm_candidates[ids],
            names=[_name_of(ura, i) for i in ids],
            screen_J=(archive[ids]["J"] if ids in archive else (0.0 if not ids else None)),
            weighted_cost=round(sum(pool_by_id[i]["_weighted_cost"] for i in ids), 1),
            learnability_audit=build_learnability_audit(ids, per_skill_learn,
                                                        support_cover)))
    confirm_front = pareto_front([p for p in confirm_points if p["ids"]])
    for p in confirm_front:
        p["on_pareto_front"] = True
    best_j = max(confirm_points, key=lambda p: p["J"])
    knee = max(confirm_front, key=lambda p: p["J"] - KNEE_LAMBDA_PER_PT * p["cost"]) \
        if confirm_front else best_j

    # 5) holdout 终审（只报不选）：全部 confirm 点跑 holdout 量化选择偏差；
    #    拐点/最优已由 confirm 选定，不因 holdout 改选。
    holdout_all = ev.eval_many([tuple(p["ids"]) for p in confirm_points], holdout)
    for p, e in zip(confirm_points, holdout_all):
        p["holdout_J"] = e["J"]
        p["holdout_delta_median_s"] = e["delta_median_s"]
        p["holdout_delta_mean_ci95_s"] = e["delta_mean_ci95_s"]
    holdout_targets = {"knee_recommended": tuple(knee["ids"]),
                       "confirm_best_J": tuple(best_j["ids"])}
    if "beam" in matrix_ids:
        holdout_targets["matrix_beam"] = matrix_ids["beam"]
    holdout_evals = ev.eval_many(list(holdout_targets.values()), holdout)
    holdout_out = {name: dict(_strip(e), names=[_name_of(ura, i) for i in ids])
                   for (name, ids), e in zip(holdout_targets.items(), holdout_evals)}
    log("confirm+holdout done")
    bias = selection_bias(confirm_points, singles, archive)

    # 6) V3 构筑审计：拐点 + confirm 最优逐技能审计（含 LOO，confirm/holdout）
    singles_by_id = {s["id"]: s for s in singles}
    build_audits = {}
    for label, pt in (("knee_recommended", knee), ("confirm_best_J", best_j)):
        if tuple(pt["ids"]) in [tuple(a["ids"]) for a in build_audits.values()]:
            build_audits[label] = dict(build_audits["knee_recommended"],
                                       label=label, same_as="knee_recommended")
        else:
            build_audits[label] = build_full_audit(
                pt["ids"], label, ev, blocks, singles_by_id, per_skill_learn,
                support_cover, pool_by_id, ura)
    # 稀缺权重敏感性（无额外模拟）：类权重整体缩放后拐点是否改变
    sensitivity = []
    for scale in (0.0, 0.5, 1.0, 2.0):
        def wcost(p, scale=scale):
            return p["cost"] + scale * (p["weighted_cost"] - p["cost"])
        pick = max(confirm_front,
                   key=lambda p: p["J"] - KNEE_LAMBDA_PER_PT * wcost(p)) \
            if confirm_front else knee
        sensitivity.append({"class_weight_scale": scale,
                            "knee_ids": pick["ids"], "knee_cost": pick["cost"],
                            "knee_weighted_cost_scaled": round(wcost(pick), 1),
                            "confirm_J": pick["J"],
                            "same_as_recommended": pick["ids"] == knee["ids"]})
    engine_hashes = {}
    for fn in sorted(os.listdir(os.path.join(ROOT, "engine"))):
        if fn.endswith(".py"):
            with open(os.path.join(ROOT, "engine", fn), "rb") as f:
                engine_hashes[f"engine/{fn}"] = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.abspath(__file__), "rb") as f:
        engine_hashes["optimizer/optimizer.py"] = hashlib.sha256(f.read()).hexdigest()

    ev.close()
    result = {
        "schema": "uma-optimizer/3",
        "engine_hashes": engine_hashes,
        "build_audit": build_audits,
        "scarcity_sensitivity": sensitivity,
        "scenario": {
            "ground_type": ground, "ground_label": GROUND_NAME[ground],
            "distance_type": dt, "distance_label": mx.DT_LABEL[dt],
            "style": style, "style_label": STYLE_NAME[style],
            "course": {"course_id": course_id, "title": course["title"],
                       "distance_m": course["distance_m"], "surface": course["surface"],
                       "rotation": course["rotation"], "track_id": rcs_row["race_track_id"]},
            "stats": stats, "budget": budget,
            "field": "焦点+固定8对手(逃2先2差2追2,同属性速度±20微扰,焦点槽位固定,对手无技能)",
        },
        "seed_registry": {k: list(v) for k, v in blocks.items()},
        "purchase": {"background_ids": background_ids,
                     "background_names": [_name_of(ura, i) for i in background_ids],
                     "actual_prices": {str(k): v for k, v in actual_prices.items()},
                     "dependent_candidates_added": dependent_candidates,
                     "price_uncertain_pool_ids": [r["id"] for r in pool
                                                  if r["_price_uncertain"]],
                     "unpurchasable_pool_ids": [r["id"] for r in pool
                                                if not r["_purchasable"]],
                     "unknown_actual_price_ids": sorted(
                         set(actual_prices) - set(meta)),
                     "note": "背景参战不计预算,基线=仅背景;cost=增量价(实际价=从零总价"
                             "含下位前置,增量=总价-背景被替换前置总价,下限0);"
                             "金白/○◎/进化方向替换不叠加;列表价抵扣为模型估计"
                             "(金价≈白价实物),零增量估计price_uncertain须实际价复核;"
                             "消融LOO主口径inert只去效果保留发动"},
        "learnability_mode": learnability,
        "scarcity_weight": scarcity_weight,
        "learnability_audit": dict(learn_audit,
            pool_tier_counts=dict(collections.Counter(
                r["_learn"]["tier"] for r in pool)),
            pool_channel_counts=dict(collections.Counter(
                ch for r in pool for ch in r["_learn"]["channels"])),
            pool_unknown_ids=[r["id"] for r in pool
                              if r["_learn"]["tier"] == "unknown"],
            excluded_unknown_candidates=excluded_unknown),
        "selection_bias": bias,
        "protocol": {
            "objective_J": f"{J_MED_W}*Δ中位+{J_MEAN_W}*Δ均值（force口径，模型内相对量，非真实胜率）",
            "lot_probability": round(lot, 4),
            "lot_note": "发动率=社区公式100-9000/智力（STUB）；单技期望Δ另乘发动率与发动稳定性折扣，组合J为force口径未乘",
            "wiz_buff_types": ex.WIZ_BUFF_TYPES,
            "wiz_buff_note": "智力增幅对象以paramdefine WizLimitBreakBuff.TargetAbilityTypeArray=[27,22]实物为准",
            "knee_lambda_per_pt": KNEE_LAMBDA_PER_PT,
            "learnability": "master-cdn.mdb 实物表来源分层 direct/group_lower/unknown；"
                            "filter 模式 unknown 不进搜索候选；V3 稀缺加权成本="
                            "cost*(1+类权重+推断附加+"
                            f"{scarcity_weight}*广度稀缺)，类权重/阈值为设计参数"
                            "（非游戏事实，依据见 learnability_audit.class_weight_note）；"
                            "预算约束用增量价（无背景/实际价时=need_point）；联合卡/剧本锁定为硬约束",
            "purchase_ablation": "购买层借 mioX 思想（GPL 不搬代码）：实际价/背景技能/"
                            "金白与○◎替换不叠加/前置抵扣/进化方向互斥；消融只去效果"
                            "保留发动（inert）+dependent_ids，整技删除作对照",
            "search_breadth": f"候选Top{CAND_TOP_EXPECTED}期望∪Top{CAND_TOP_EFF}加权性价比；"
                              f"局部加一Top{LOCAL_ADD_TOP}/换一池Top{LOCAL_SWAP_POOL}"
                              f"预筛Top{LOCAL_SWAP_PRESCREEN}（种子数提升后的运行时取舍）",
            "sources": {"skill_data": "data/master-cdn/skill_data.json",
                        "need_point": "data/master-cdn/single_mode_skill_need_point.json",
                        "courses": "data/courses.json + race_course_set对账",
                        "paramdefine": "data/race-paramdefine.json WizLimitBreakBuff",
                        "learnability_mdb": "data/master-cdn.mdb: single_mode_hint_gain/"
                        "succession_factor(_effect)/available_skill_set/"
                        "skill_upgrade_description/speciality/succession_skill"},
        },
        "pool_audit": audit,
        "baselines_s": {blk: {str(s): round(ev.baselines[s], 4) for s in blocks[blk]}
                        for blk in blocks},
        "verdict_counts": dict(verdict_counts),
        "invalid_reason_counts_by_skill": dict(reason_counts),
        "singles": singles,
        "invalid_skills": [s for s in singles if not s["verdict"].startswith("有效")],
        "search_candidates": cand_ids,
        "searches": searches,
        "screen_pareto": [dict(_strip(p), source=p["source"],
                               names=[_name_of(ura, i) for i in p["ids"]])
                          for p in screen_front],
        "confirm_points": confirm_points,
        "pareto_front_confirm": confirm_front,
        "recommended_knee": knee,
        "confirm_best_J": best_j,
        "holdout": holdout_out,
        "matrix_comparison": matrix_comparison(matrix_cmp, matrix_ids, confirm_points,
                                               holdout_out, knee, singles),
        "n_sims": ev.n_sims, "n_cache_hits": ev.n_cache_hits,
        "elapsed_s": round(time.time() - t0, 1),
    }
    return result


def _strip(e):
    return {k: v for k, v in e.items() if k != "per_skill"}


def _name_of(ura, sid):
    return ura.get(sid) or f"(ura无名 id={sid})"


def load_matrix_cell(ground, dt, style):
    path = os.path.join(ROOT, "exhaustive", "matrix", "cells",
                        f"g{ground}-d{dt}-s{style}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def matrix_comparison(cell, matrix_ids, confirm_points, holdout_out, knee, singles):
    if not cell:
        return None
    by_ids = {tuple(p["ids"]): p for p in confirm_points}
    out = {"cell_key": cell["key"],
           "matrix_protocol": "矩阵: 专项72+进化8池, seeds0-4, 代理束搜索/贪心+引擎复核",
           "optimizer_protocol": "V3: 专项72+通用24+进化8池, screen3000-3019搜索, "
                                 "confirm3100-3129复核, holdout3200-3249终审, 可习得性过滤"
                                 "+稀缺分级加权+联合卡约束；矩阵cells为patches01-03合并前"
                                 "引擎产物，矩阵原Δ/判定与本结果不得混比，组合本身已在本引擎复核",
           "combos": {}}
    for name, ids in matrix_ids.items():
        orig = cell["combos"][name]
        entry = {"ids": list(ids), "names": orig["names"], "cost": orig["cost"],
                 "matrix_paired_delta_median_s": orig["paired_delta_median_s"],
                 "matrix_paired_deltas_s": orig["paired_deltas_s"],
                 "overlap_with_knee": sorted(set(ids) & set(knee["ids"])),
                 "only_in_matrix": sorted(set(ids) - set(knee["ids"])),
                 "only_in_knee": sorted(set(knee["ids"]) - set(ids))}
        if ids in by_ids:
            entry["confirm_J"] = by_ids[ids]["J"]
            entry["confirm_delta_median_s"] = by_ids[ids]["delta_median_s"]
        out["combos"][name] = entry
    out["knee_confirm_J"] = knee["J"]
    out["knee_cost"] = knee["cost"]
    if "matrix_beam" in holdout_out:
        out["holdout_matrix_beam_J"] = holdout_out["matrix_beam"]["J"]
        out["holdout_knee_J"] = holdout_out["knee_recommended"]["J"]
    # 单技判定一致性（重叠池；种子块不同，只看方向一致率）
    mine = {s["id"]: s["verdict"] for s in singles}
    agree = total = 0
    for s in cell["skills"]:
        if s["id"] in mine:
            total += 1
            if mine[s["id"]].startswith("有效") == s["verdict"].startswith("有效"):
                agree += 1
    out["single_verdict_agreement"] = {
        "overlap": total, "agree_effective_or_not": agree,
        "note": "有效/非有效二分一致数；种子块不同(screen3000-3019 vs 矩阵0-4)，阈值附近可翻转"}
    return out


# ---------------- 报告 ----------------

def _fmt_ids(names, ids):
    return "、".join(f"{n}({i})" for n, i in zip(names, ids)) or "（空）"


def build_report(results):
    L = []
    L.append("# 构筑优化闭环 V3 报告（OPTIMIZER-V3：稀缺加权 + 构筑审计，patches01-03 新引擎重跑）\n")
    L.append("实现 `research/OPTIMIZATION-LOOP.md` 的最小闭环：三限制合法池 → CRN 配对单技能"
             "边际收益 → 真引擎贪心 + 局部搜索 → 确认块帕累托前沿 → holdout 终审 → "
             "与矩阵推荐同协议对比。V2 变更：可习得性来源分层/过滤/稀缺加权成本、"
             "种子 screen20/confirm30/holdout50、holdout 全 confirm 点量化选择偏差。"
             "**V3 变更**：主引擎合并 patches01-06（坡度官方表/绿技条件结算/随机区/领头豁免等，第五批口径）"
             "适性·干劲等机制，见 `engine/STUB-CLEARANCE.md`）后旧结果作废，"
             "两场景在新引擎全量重跑；稀缺按来源分级加权（通用/支援卡限定代理/"
             "种马因子/进化等，权重为设计参数）；联合卡/剧本锁定硬约束；"
             "推荐构筑逐技能审计表。代码 `optimizer/optimizer.py`，明细 "
             "`optimizer/results/*-v3.json`；V2 报告与 JSON 为旧引擎口径，"
             "仅作对照、不得与 V3 数值混比。\n")
    L.append("> **口径**：Δ 用时 / J（=0.7·Δ中位+0.3·Δ均值）均为**模型内相对量，非真实胜率**。"
             "force 关发动率抽签，单技期望 Δ 另乘发动率（智力 1700 → 0.9471，社区公式 STUB）"
             "与发动稳定性折扣；组合 J 为 force 口径未乘发动率，跨构筑比较时技能数多者被高估，"
             "须结合 holdout 与技能数看。智力增幅对象以 paramdefine "
             "`WizLimitBreakBuff.TargetAbilityTypeArray=[27,22]` 实物为准。\n")
    if results and results[0].get("engine_hashes"):
        L.append("引擎/代码哈希（结果 JSON meta 同步登记）："
                 + "；".join(f"`{k}` `{v[:12]}…`"
                             for k, v in results[0]["engine_hashes"].items()) + "\n")
    L.append("## 种子登记（互不重叠、互不挪用）\n")
    L.append("| 块 | seeds | 用途 |")
    L.append("|---|---|---|")
    L.append("| screen | 3000-3019（20） | 单技边际 + 贪心/局部搜索 |")
    L.append("| confirm | 3100-3129（30） | 帕累托前沿排序与矩阵组合复核 |")
    L.append("| holdout | 3200-3249（50） | 终审：全部 confirm 点跑一次量化选择偏差，只报不选 |")
    L.append("| search | — | 确定性算子，无随机；平局按 skill_id |")
    L.append("| （矩阵/V1） | 0-4 / 2000-2209 | 旧种子块已退役，与 V2 不重叠 |")
    L.append("")
    L.append("## 方法\n")
    L.append("- **输入**：`--ground/--distance-type`（取矩阵代表赛道）或 `--course-id`（由实物反推"
             "地面/距离类）、`--style`、`--stats 速,耐,力,根,智`、`--budget`。")
    L.append("- **合法池**：`ground_type/distance_type/running_style`（另含 track_id/course_distance/"
             "rotation）对 master-cdn 条件串静态真实求值；白/金通用技、need_point 有成本、非紫技、"
             "自身正向效果、同 group 去重保留最高稀有度。分层抽样：专项 72 + **通用 24（矩阵未含，"
             "本原型按闭环设计 §2.2 补入）** + 进化 8 = 104。专项/进化抽样口径与矩阵一致，"
             "故矩阵池 ⊂ 本池。仍为抽样池非全集（通用全集 288-304 组/格量级，见各场景 audit）。")
    L.append("- **CRN 配对**：同 seed 基线 vs 加技，随机子流按 (seed,slot,stream) 键控、内联技能带 id"
             "使随机点流按技能键控，加技不扰动他人随机流；焦点 + 固定 8 对手（逃2先2差2追2，"
             "同属性速度 ±20 微扰，焦点槽位固定，对手无技能）；焦躁/起跑延迟关。")
    L.append("- **可习得性（V2 新增，master-cdn.mdb 实物表）**：来源分支援卡提示"
             "（`single_mode_hint_gain` type0，393 种白技/542 张卡；金技无直达行、只有同 group 白技提示）、"
             "种马因子提示（`succession_factor×effect` target41：绿276/白457/比赛19/剧本2/type9 6 种）、"
             "卡自带 talent（`available_skill_set` 595 种）、进化（卡647+剧本53+继承3=703）、"
             "剧本/联赛直给（3+7 行）。分层 direct/group_lower/unknown；unknown=表内未查到来源"
             "（不等于不可习得），默认不进搜索候选。构筑级审计登记绿因子数/进化卡/"
             "最少支援卡覆盖（V3 精确 set-cover，次目标 rarity3 卡最少）。")
    L.append("- **稀缺加权（V3）**：按**最易得通道**分级（多通道技不因另有稀缺通道被罚），"
             "加权成本 = 成本×(1+类权重+推断附加0.15[最易得通道为 group_lower 时]"
             "+0.5×广度稀缺)，广度稀缺=1/(1+ln(1+最易得通道来源数))。只用于效率型"
             "贪心与性价比排序，预算仍按原始 need_point。**类权重与阈值是设计参数、"
             "非游戏事实**；排序依据 master 实物分布（2026-12-22 直读 master-cdn.mdb）："
             "支援提示 393 技卡数中位 7、≤2 张 83 技、仅 rarity3 卡 78 技；talent 595 技"
             "卡数中位 2、单卡 209 技；白因子 457 技每技 1-2 个因子组；绿因子 276 技"
             "每技恰 1 组(=card_id)；卡进化 647 技每技恰 1 张卡(rank3/5/7)；剧本进化 "
             "53 技/9 剧本。权重：通用0 / 剧本直给0.10 / 支援卡(中)0.15 / 卡自带(中)0.20 / "
             "支援卡限定(代理)0.30 / 卡自带限定0.35 / 种马因子0.40 / 进化·剧本0.45 / "
             "种马因子·绿0.50 / 进化·卡0.55 / unknown0.75。通用阈值=最易得通道≥6 个来源"
             "（锚点提示中位 7）；支援卡限定=≤2 张卡或仅 rarity3 卡——**master 无限定字段"
             "可查**（support_card_data 无限定标记、card_data.limited_chara 仅 2/278），"
             "故为代理口径，不声称对应游戏内限定池。敏感性：类权重整体×0/0.5/1/2 时"
             "拐点是否改变，见各场景审计节（无额外模拟）。")
    L.append("- **联合可习得性约束（V3 硬约束）**：一张育成只能是一张卡、一个剧本——"
             "进化·卡/继承进化锁定 card_id、talent 为唯一通道的技锁定其卡集、剧本进化"
             "锁定 scenario_id，三者冲突的构筑在搜索中直接判非法（V2 泥短拐点含两张不同"
             "卡的进化技即属此类，V3 已排除）。支援卡覆盖/绿因子数/白因子只登记量级："
             "槽位构成、因子触发概率表内无数值，不判概率可行性。")
    L.append("- **构筑审计（V3）**：拐点与 confirm 最优逐技能审计——可习得性（稀缺类/"
             "最易得通道/tier）、联合约束、三层无效风险（单技判定 + 构筑内 confirm/holdout "
             "发动率 + leave-one-out 边际 J 双块）、种子稳定性（三块 J/Δ正率/CI/半块 J）。")
    L.append("- **搜索**：候选 = 单技期望 Top16 ∪ 加权性价比 Top10（期望>0.005，unknown 已过滤）。"
             "贪心两路逐轮真引擎配对评估：效率型按边际J/√(加权成本/100)、绝对型按边际J，边际 ≤0.003 停。"
             "局部搜索邻域 = 删一/加一 Top8/换一池 Top16 预筛 Top12，改进 >0.005 才接受，最多 3 轮"
             "（候选/邻域较 V1 收窄是种子数 4-5 倍后的运行时取舍，预注册于代码常量）。"
             "组合合法性：增量预算 + 同 group/进化方向替换不叠加 + 不降级购背景技。")
    L.append("- **购买层与消融口径（借 mioX 思想，GPL 不搬代码）**：背景技能（已学/固有）"
             "参战不计预算、基线=仅背景；实际价为从零购入总价（含下位前置），增量价="
             "总价-背景被替换前置总价（前置抵扣，下限0）；金/白与○/◎同 group 替换不叠加、"
             "同原技多进化方向互斥。列表价抵扣为模型估计（need_point 实物金价≈白价，"
             "312/349 组相等），零增量估计标 price_uncertain 须实际价复核，不得当免费技能。"
             "构筑审计 LOO 主口径为 inert 只去效果保留发动（发动史照常记，前提类技能不被"
             "连带杀死），整技删除边际作对照、差值=发动史耦合，dependent_ids 标注依赖者；"
             "前提依赖技单技期望低不永久剔除，额外纳入搜索候选。")
    L.append("- **帕累托**：screen 全部已评估构筑（贪心前缀/局部搜索/矩阵组合）算成本↓×J↑ 前沿，"
             "前沿与关键构筑在 confirm 块（30 seed）复核后重算前沿，对外推荐只看 confirm 前沿；"
             "全部 confirm 点再跑 holdout（50 seed）量化 screen→confirm→holdout 收缩，只报不选。"
             "拐点推荐 = 前沿上最大化 J − 0.0002·成本（100 点 ≙ 0.02s 交换率，预注册于代码）。")
    L.append("- **三层判定**：有效（Δ中位>0.01s 且发动≥60% 种子，含常驻/不稳定单列）、能发动但无效"
             "（含常驻无收益）、不能发动，与矩阵同口径。能发动 ≠ 有效。\n")
    for r in results:
        L += scenario_section(r)
    L.append("## 局限与未实现（证据纪律）\n")
    L.append("- **可习得性仍非完整联合可习得池**：V3 已加卡/剧本锁定硬约束与精确支援覆盖，"
             "但未指定具体 6 张支援卡+血统做联合求解；支援卡槽位构成（类型搭配）、因子触发"
             "概率、提示折扣率（skill_exp scale 语义未定案）、金技事件提示路径均表内无数值，"
             "标未知未建模。group_lower（金技←白技提示等）是同 group 推断口径，不是表内直达"
             "证据。unknown 技被过滤可能误杀剧本事件技（如部分◎绿技）。稀缺类权重为设计参数，"
             "换权重可能换推荐（敏感性见各场景）；支援卡限定为代理口径，master 无限定字段。")
    L.append("- **抽样池非全集**：通用技只抽 24/约 300 组、进化只抽 8；未入池技能未被评估，"
             "「无效清单」只覆盖入池 104 个。")
    L.append("- **对手无技能、同属性**：胜率/名次只作同池相对诊断；妨害/紫技排除，结论标注不含妨害技。")
    L.append("- **样本量**：screen 20 / confirm 30 / holdout 50 seed，较 V1（5/10/10）大幅提升，"
             "但仍非正式闭环的功效量级（OPTIMIZATION-LOOP §1.4 千对量级）；选择偏差以实测收缩登记，"
             "不作显著性声明。")
    L.append("- **引擎 STUB**：封堵/位置意识/冲刺规划为简化模型；多分支只注入效果量最大一支；"
             "常驻绿技无条件结算；rotation/up_slope_random 原生条件透传（2026-12-22 基线修复旧翻译）；"
             "发动率公式为社区理论 STUB。")
    L.append("- **属性固定**：本原型只搜技能子集，五维/适性/因子未联合搜索（闭环 §2.3 二阶段）；"
             "预算 1500 为占位口径，非育成 PT 实测分布。")
    L.append("- 复现：`python3 optimizer/optimizer.py run --ground turf --distance-type mile "
             "--style sashi --out optimizer/results/tokyo-turf-mile-sashi-v2.json`；"
             "`python3 optimizer/optimizer.py run --ground dirt --distance-type short "
             "--style nige --out optimizer/results/dirt-short-nige-v2.json`；"
             "报告由 `optimizer.py report <两份v3 JSON> --out optimizer/OPTIMIZER-V3.md` 生成。"
             "V2 代码备份 `optimizer/backup/optimizer-v2-cc83f172.py`；V1 备份 "
             "`optimizer/backup/optimizer-v1-20085c3c.py`。矩阵 cells 为 patches01-03 "
             "合并前引擎产物，矩阵原 Δ/判定与 V3 不得混比（组合本身已在新引擎复核）。")
    _h = hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()
    L.append(f"- 本报告生成时 `optimizer/optimizer.py` sha256 = `{_h}`。")
    return "\n".join(L) + "\n"


def scenario_section(r):
    sc = r["scenario"]
    co = sc["course"]
    L = []
    L.append(f"## 场景：{co['title']} · {sc['style_label']}马"
             f"（{sc['ground_label']}·{sc['distance_label']}，course_id={co['course_id']}）\n")
    st = sc["stats"]
    L.append(f"属性 速{st['speed']}/耐{st['stamina']}/力{st['power']}/根{st['guts']}/智{st['wiz']}，"
             f"预算 {sc['budget']}，{sc['field']}。模拟 {r['n_sims']} 场，耗时 {r['elapsed_s']}s。")
    a = r["pool_audit"]
    L.append(f"池：静态相容 {a['compatible']} → 去重 {a['dedup_groups']} 组（专项 {a['specific_pool']}"
             f" + 通用 {a['generic_pool']}）+ 进化专项 {a['evolved_specific_pool']}；"
             f"抽样入池 {a['pool_size']}（专项 {a['pool_specific']} + 通用 {a['pool_generic']}"
             f" + 进化 {a['pool_evolved']}，含继承固有 {a['pool_inherited']}）。")
    la = r.get("learnability_audit", {})
    if la:
        L.append(f"可习得性：池内 tier {la.get('pool_tier_counts')}，unknown 技 "
                 f"{la.get('pool_unknown_ids')}；被过滤的 unknown 候选 "
                 f"{la.get('excluded_unknown_candidates')}。通道计数 "
                 f"{la.get('pool_channel_counts')}。")
        import collections as _c
        L.append("池内稀缺类构成：" + str(dict(_c.Counter(
            x["learnability"].get("scarcity_class", "?") for x in r["singles"]))) + "。")
    base = r["baselines_s"]["screen"]
    n_screen = len(r["seed_registry"]["screen"])
    L.append(f"基线用时（screen）中位 {statistics.median(base.values()):.3f}s。")
    vc = r["verdict_counts"]
    eff = sum(v for k, v in vc.items() if k.startswith("有效"))
    ineff = sum(v for k, v in vc.items() if "能发动但无效" in k)
    never = sum(v for k, v in vc.items() if "不能发动" in k)
    L.append(f"单技判定：有效 {eff} / 能发动但无效 {ineff} / 不能发动 {never}"
             f"（池 {a['pool_size']}，明细 {vc}）。")
    reasons = sorted(r["invalid_reason_counts_by_skill"].items(), key=lambda x: -x[1])
    L.append("无效原因分布（按技能计）：" + "；".join(f"{k} {v}" for k, v in reasons) + "。\n")
    L.append("### 单技能边际收益 Top10（screen，期望Δ含发动率折扣）\n")
    L.append("| 技能 | id | 层 | 成本/加权 | 期望Δs | Δ中位s | 发动 | 判定 | 稀缺类/最易得通道 |")
    L.append("|---|---:|---|---:|---:|---:|---|---|---|")
    for s in r["singles"][:10]:
        ln = s.get("learnability", {})
        L.append(f"| {s['name']} | {s['id']} | {s['pool_layer']} | {s['cost']}/{ln.get('weighted_cost')} | "
                 f"{s['expected_delta_s']} | {s['delta_median_s']} | "
                 f"{s['fired_seeds']}/{n_screen} | {s['verdict']} | "
                 f"{ln.get('scarcity_class')}({ln.get('tier')}):{ln.get('best_channel')} |")
    L.append("")
    L.append("### 搜索过程（screen）\n")
    for name, s in r["searches"].items():
        e = s["eval"]
        extra = ""
        if "path" in s:
            extra = "；".join(f"+{p['added']}(边际J{p['marginal_J']})" for p in s["path"])
        if "history" in s:
            extra = "；".join(f"轮{h['iter']}:{h['best_move']} J{h['cur_J']}->{h['best_J']}"
                              f"（邻域{h['neighbors_evaluated']}）" for h in s["history"])
        L.append(f"- {name}：成本 {e['cost']}，J {e['J']}，Δ中位 {e['delta_median_s']}s，"
                 f"技能 {e['ids']}。{extra}")
    L.append("")
    L.append("### 帕累托候选（confirm 块复核，成本 vs Δ）\n")
    L.append("| 成本/加权 | J(screen/confirm/holdout) | Δ中位s(confirm) | 名次中位 | 来源 | 构筑 | 可习得性审计 |")
    L.append("|---:|---|---:|---:|---|---|---|")
    for p in r["pareto_front_confirm"]:
        mark = " ★拐点推荐" if p["ids"] == r["recommended_knee"]["ids"] else ""
        au = p.get("learnability_audit", {})
        L.append(f"| {p['cost']}/{p.get('weighted_cost')} | "
                 f"{p.get('screen_J')}/{p['J']}/{p.get('holdout_J')} | {p['delta_median_s']} | "
                 f"{p['rank_median']} | {p['source']}{mark} | {_fmt_ids(p['names'], p['ids'])} | "
                 f"绿因子{au.get('green_factor_count')} 最少支援卡{au.get('min_support_cards_exact')}"
                 f"(rarity3:{au.get('support_cover_rarity3_count')}) "
                 f"进化卡{au.get('evolved_card_ids')} 联合{'可行' if au.get('joint_feasible') else '不可行'} "
                 f"unknown{au.get('unknown_source_ids')} |")
    L.append("")
    knee, best = r["recommended_knee"], r["confirm_best_J"]
    L.append(f"拐点推荐：成本 {knee['cost']}/{sc['budget']}，confirm J {knee['J']}，"
             f"Δ中位 {knee['delta_median_s']}s（各seed {knee['deltas_s']}）。")
    L.append(f"confirm 最优 J：成本 {best['cost']}，J {best['J']}，来源 {best['source']}，"
             f"构筑 {_fmt_ids(best['names'], best['ids'])}。")
    hb = r["seed_registry"]["holdout"]
    L.append(f"holdout 终审（{hb[0]}-{hb[-1]} 共{len(hb)} seed，只报不选）：")
    for name, h in r["holdout"].items():
        L.append(f"- {name}：成本 {h['cost']}，J {h['J']}，Δ中位 {h['delta_median_s']}s，"
                 f"Δ均值 {h['delta_mean_s']}s，名次中位 {h['rank_median']}，"
                 f"Δ均值95%CI {h.get('delta_mean_ci95_s')}，各seed Δ {h['deltas_s']}")
    L.append("")
    # V3 构筑审计表（拐点；confirm 最优不同时附其风险摘要）
    for label, title in (("knee_recommended", "拐点推荐"), ("confirm_best_J", "confirm 最优")):
        ba = (r.get("build_audit") or {}).get(label)
        if not ba:
            continue
        if ba.get("same_as"):
            L.append(f"### 构筑审计（{title}）：与拐点推荐同一构筑，见上表。\n")
            continue
        jn = ba["joint_learnability"]
        L.append(f"### 构筑审计（{title}：成本 {ba['cost']} / 加权 {ba['weighted_cost']}）\n")
        L.append(f"联合可习得性：{'可行' if jn['joint_feasible'] else '**不可行**'}"
                 f"（{jn['joint_detail']['reason']}）；锁定卡 {jn['forced_card_ids']}；"
                 f"绿因子 {jn['green_factor_count']} 个{jn['green_factor_ids']}"
                 f"（因子组卡 {jn['green_factor_group_card_ids']}）；白因子技 "
                 f"{jn['white_factor_ids']}；最少支援卡 {jn['min_support_cards_exact']} 张"
                 f"{jn['support_cover_card_ids']}（rarity3 {jn['support_cover_rarity3_count']} 张，"
                 f"超6槽={jn['support_cover_over_6_slots']}）；group_lower 技 "
                 f"{jn['group_lower_ids']}；unknown {jn['unknown_source_ids']}；"
                 f"稀缺类构成 {jn['scarcity_class_counts']}。")
        stab = ba["seed_stability"]
        L.append("种子稳定性：" + "；".join(
            f"{blk} J{stab[blk]['J']} Δ中位{stab[blk]['delta_median_s']}s "
            f"正率{stab[blk]['positive_rate']} CI{stab[blk]['delta_mean_ci95_s']} "
            f"半块J{stab[blk]['J_first_half']}/{stab[blk]['J_second_half']} "
            f"名次中位{stab[blk]['rank_median']}"
            for blk in ("screen", "confirm", "holdout"))
            + f"。收缩 screen→confirm {ba['shrinkage_screen_minus_confirm_J']}、"
              f"confirm→holdout {ba['shrinkage_confirm_minus_holdout_J']}。")
        L.append("")
        L.append("| 技能 | id | 成本/加权 | 稀缺类/最易得通道 | 单技判定(发动) | 构筑内发动 confirm/holdout | LOO边际J(inert主/删除对照) confirm/holdout | 风险 |")
        L.append("|---|---:|---:|---|---|---|---|---|")
        for row in ba["per_skill"]:
            fb = row["in_build_fired"]
            L.append(f"| {row['name']} | {row['id']} | {row['cost']}/{row['weighted_cost']} | "
                     f"{row['scarcity_class']}:{row['best_channel']} | "
                     f"{row['single_verdict']}({row['single_fired']},Δ中位{row['single_delta_median_s']}s) | "
                     f"{fb['confirm']['fired_seeds']}/{fb['confirm']['n_seeds']} / "
                     f"{fb['holdout']['fired_seeds']}/{fb['holdout']['n_seeds']} | "
                     f"{row['loo_marginal_J']['confirm']}({(row.get('loo_removal_marginal_J') or {}).get('confirm','-')}) / "
                     f"{row['loo_marginal_J']['holdout']}({(row.get('loo_removal_marginal_J') or {}).get('holdout','-')}) | "
                     f"{'；'.join(row['risk_flags']) or '—'} |")
        L.append("")
    sens = r.get("scarcity_sensitivity") or []
    if sens:
        L.append("稀缺权重敏感性（类权重整体缩放，confirm 前沿上重选拐点，无额外模拟）："
                 + "；".join(f"×{x['class_weight_scale']}→成本{x['knee_cost']}"
                             f" J{x['confirm_J']} {'同拐点' if x['same_as_recommended'] else 'ids'+str(x['knee_ids'])}"
                             for x in sens) + "。\n")
    mc = r.get("matrix_comparison")
    if mc:
        L.append("### 与矩阵推荐对比（同协议复核）\n")
        L.append(f"矩阵格 {mc['cell_key']}。{mc['matrix_protocol']}；{mc['optimizer_protocol']}。")
        for name, c in mc["combos"].items():
            L.append(f"- 矩阵 {name}：成本 {c['cost']}，矩阵原 Δ中位 "
                     f"{c['matrix_paired_delta_median_s']}s（seeds0-4），"
                     f"本原型 confirm J {c.get('confirm_J')}、Δ中位 "
                     f"{c.get('confirm_delta_median_s')}s；"
                     f"与拐点推荐重叠 {len(c['overlap_with_knee'])} 技 {c['overlap_with_knee']}，"
                     f"矩阵独有 {c['only_in_matrix']}，拐点独有 {c['only_in_knee']}。")
        L.append(f"- 拐点推荐 confirm J {mc['knee_confirm_J']}（成本 {mc['knee_cost']}）；"
                 f"holdout J 拐点 {mc.get('holdout_knee_J')} vs 矩阵 beam "
                 f"{mc.get('holdout_matrix_beam_J')}。")
        ag = mc["single_verdict_agreement"]
        L.append(f"- 单技有效/非有效判定一致性：重叠 {ag['overlap']} 技中一致 "
                 f"{ag['agree_effective_or_not']}（{ag['note']}）。\n")
    # 跨块稳定性：screen 选择偏差与 holdout 反转必须明示，不许只报 confirm 前沿
    L.append("### 跨块稳定性（选择偏差检查）\n")
    cp = {tuple(p["ids"]): p for p in r["confirm_points"]}
    for name, s in r["searches"].items():
        p = cp.get(tuple(s["ids"]))
        if p:
            L.append(f"- {name}：screen J {s['eval']['J']} → confirm J {p['J']}"
                     f"（收缩 {round(s['eval']['J'] - p['J'], 4)}，成本 {s['eval']['cost']}）")
    bias = r.get("selection_bias", {})
    d = bias.get("confirm_points_J_diff", {})
    for k, lab in (("screen_minus_confirm", "screen-confirm"),
                   ("screen_minus_holdout", "screen-holdout"),
                   ("confirm_minus_holdout", "confirm-holdout")):
        v = d.get(k)
        if v:
            L.append(f"- 选择偏差 {lab}：n={v['n']} 构筑，J 差均值 {v['mean']}、中位 {v['median']}"
                     f"（范围 {v['min']}..{v['max']}；正值=前块高估）。")
    for k, lab in (("five_seed_curse_singles", "单技"), ("five_seed_curse_builds", "构筑")):
        v = bias.get(k)
        if v:
            L.append(f"- 5-seed 赢家诅咒复演（{lab}，screen 前5排名 Top10 vs 其余15）："
                     f"平均收缩 {v['mean_shrinkage']}、中位 {v['median_shrinkage']}。"
                     "正值=V1 式 5-seed 排名高估头部；负值=该场景前5恰为难块，不作系统性断言。")
    L.append("- 对外推荐只看 confirm 前沿、screen J 不作结论；holdout 只报不选，"
             "不因 holdout 结果改选拐点（改选即把 holdout 变成新的选择块）。")
    if mc and mc.get("holdout_matrix_beam_J") is not None:
        if mc["holdout_matrix_beam_J"] > mc["holdout_knee_J"]:
            L.append(f"- **holdout 反转**：拐点推荐 holdout J {mc['holdout_knee_J']} < "
                     f"矩阵 beam {mc['holdout_matrix_beam_J']}。confirm 前沿上的成本效率优势"
                     "未在独立种子块复现为绝对 Δ 优势；拐点只能解读为「低成本候选」，"
                     "不能宣称优于矩阵推荐。正式闭环须加大 confirm/holdout 样本"
                     "（§1.4 功效量级）并对前沿做 LCB 支配（§4.1）后再推荐。")
        else:
            L.append(f"- holdout 未反转：拐点 J {mc['holdout_knee_J']} ≥ 矩阵 beam "
                     f"{mc['holdout_matrix_beam_J']}（50 seed holdout，仍不作显著性声明）。")
    L.append("")
    L.append("### 无效技能清单（能发动但无效 + 不能发动，含原因）\n")
    L.append("| 技能 | id | 层 | 成本 | Δ中位s | 发动 | 判定 | 原因 |")
    L.append("|---|---:|---|---:|---:|---|---|---|")
    for s in r["invalid_skills"]:
        rs = "；".join(f"{k}×{v}" for k, v in
                        sorted(s["reasons"].items(), key=lambda x: -x[1])) or "—"
        L.append(f"| {s['name']} | {s['id']} | {s['pool_layer']} | {s['cost']} | "
                 f"{s['delta_median_s']} | {s['fired_seeds']}/{n_screen} | {s['verdict']} | {rs} |")
    L.append("")
    return L


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="跑一个场景")
    run.add_argument("--ground", help="turf/dirt/草/泥/1/2")
    run.add_argument("--distance-type", help="short/mile/middle/long/短/英/中/长/1-4")
    run.add_argument("--course-id", type=int)
    run.add_argument("--style", required=True, help="nige/senko/sashi/oikomi/逃/先/差/追/1-4")
    run.add_argument("--stats", help="速,耐,力,根,智（默认 2200,1700,1700,1300,1700）")
    run.add_argument("--budget", type=int, default=1500,
                     help="增量购买预算（背景不计、实际价/前置抵扣后）")
    run.add_argument("--background", default="",
                     help="背景技能 id 列表（已学/固有，逗号分隔）：参战不计预算")
    run.add_argument("--actual-prices", default="",
                     help="实际价 id:price,...（从零购入总价含下位前置，界面显示价）")
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--n-specific", type=int, default=72)
    run.add_argument("--n-generic", type=int, default=24)
    run.add_argument("--n-evolved", type=int, default=8)
    run.add_argument("--learnability", choices=("filter", "annotate"),
                     default="filter", help="filter: unknown来源技不进搜索候选（默认）")
    run.add_argument("--scarcity-weight", type=float, default=SCARCITY_WEIGHT)
    run.add_argument("--cache", help="评估缓存 JSONL（断点续跑；默认 results/.eval-cache-<course>-<style>.jsonl）")
    run.add_argument("--no-cache", action="store_true")
    run.add_argument("--out", help="结果 JSON 路径（默认 stdout 摘要）")
    rep = sub.add_parser("report", help="由结果 JSON 生成 OPTIMIZER-REPORT.md")
    rep.add_argument("results", nargs="+")
    rep.add_argument("--out", default=os.path.join(HERE, "OPTIMIZER-V3.md"))
    a = ap.parse_args(argv)
    if a.cmd == "report":
        results = []
        for p in a.results:
            with open(p, encoding="utf-8") as f:
                results.append(json.load(f))
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(build_report(results))
        print(f"wrote {a.out} from {len(results)} scenario(s)")
        return 0
    _, _, _, courses, rcs, _ = mx.load_data()
    ground = parse_alias(a.ground, GROUND_ALIASES, "ground") if a.ground else None
    dt = parse_alias(a.distance_type, DT_ALIASES, "distance-type") if a.distance_type else None
    ground, dt, course_id = resolve_course(courses, rcs, ground, dt, a.course_id)
    style = parse_alias(a.style, STYLE_ALIASES, "style")
    stats = parse_stats(a.stats)
    if a.budget <= 0:
        raise ValueError("--budget 须为正整数")
    cache_path = None if a.no_cache else (a.cache or os.path.join(
        HERE, "results", f".eval-cache-{course_id}-s{style}.jsonl"))
    result = run_scenario(ground, dt, style, course_id, stats, a.budget,
                          workers=a.workers, n_specific=a.n_specific,
                          n_generic=a.n_generic, n_evolved=a.n_evolved,
                          learnability=a.learnability,
                          scarcity_weight=a.scarcity_weight,
                          cache_path=cache_path, verbose=True,
                          background_ids=ex.parse_id_list(a.background),
                          actual_prices=ex.parse_actual_prices(a.actual_prices))
    knee = result["recommended_knee"]
    print(f"{result['scenario']['course']['title']} {STYLE_NAME[style]}马 "
          f"池{result['pool_audit']['pool_size']} 判定{result['verdict_counts']} "
          f"拐点推荐成本{knee['cost']} confirmJ{knee['J']} ids{knee['ids']} "
          f"holdoutJ{result['holdout']['knee_recommended']['J']} "
          f"sims{result['n_sims']} {result['elapsed_s']}s")
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
