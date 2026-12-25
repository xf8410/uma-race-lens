#!/usr/bin/env python3
"""合法技能池穷举与有效性判定（Python 零依赖；引擎可选接入）。

证据纪律（用户 2026-12-22 强调）：以游戏代码/资源实物为准。
  - 技能条件/效果/持续/冷却：data/master-cdn/skill_data.json（2255 行，CDN master 导出）
  - 技能点成本：data/master-cdn/single_mode_skill_need_point.json
  - 赛道几何：data/courses.json course_id=10602 东京芝1600；race_course_set 同 id 对账
  - 智力增幅 PhaseCoef / TargetAbilityTypeArray：data/race-paramdefine.json
    WizLimitBreakBuff 实物（TargetAbilityTypeArray=[27,22]，与"3大类"说法不一致，
    以实物为准并标注）；智力系数档位用用户提供表（与图 1001114526_44_kk2y.jpg 复核一致，
    与 paramdefine WizCoefArray 在 1900/2000 档有出入，标注为版本缺口，不 silently 混用）。
  - 技能名：data/ura/skill_data.json（旧表，仅作名称；无名者标注，不编造）。
  - 社区理论（发动率公式等）只作参考并标注 STUB。
有效性三层：能发动(triggered) / 效果生效(effective) / 产生收益(benefit)。
能发动但速度效果不生效/无收益 = 无效技能，标注原因。
"""
import argparse, collections, datetime, hashlib, json, math, os, re, statistics, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # uma-track-model/
DATA = os.path.join(ROOT, "data")
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------- 目标场景（默认） ----------
COURSE_ID = 10602            # 东京レース場 1600m（芝），courses.json + race_course_set 对账
GROUND_TYPE = 1              # 1=芝 2=ダート（race_course_set.ground / condition ground_type）
RUNNING_STYLE = 3            # 1逃 2先 3差 4追
DISTANCE_TYPE = 2            # 1短距離 2マイル(英里) 3中距離 4長距離；1600m 属英里类
TRACK_ID = 10006             # race_course_set.race_track_id（东京）
ROTATION = 2                 # 1右 2左（左回り◎ condition rotation==2；东京1600左回り）
WIZ = 1700
BUDGET = 1500
SEEDS = list(range(9))  # 固定种子登记：单技能/组合配对 CRN 子流，seed 0..8（重录口径不变）
CALIBER_VERSION = "batch5-patches01-06+gallop-2026-12-22"
CALIBER_NOTE = ("口径 batch5-patches01-06+gallop-2026-12-22：patches01-06 全合并+Gallop实物修正（效果映射21当前/22当前自然减速/31加速、封堵上限随gap线性、减速度hp地板最后、初始跑道1/18道宽/闸；见 il2cpp/gallop-slice/）"
                "（含随机10m发动区/领头豁免/冲刺起点修正/S-24子集4键清零；"
                "S-13反事实与积蓄/全开为opt-in默认关）+ paramdefine白名单119/119放开、"
                "CRN子流配对。本文件（results.json/EXHAUSTIVE.md）为第五批统一重录；"
                "第四批基线（有效28/无效61/不能11）仅对照、不得混比。"
                "矩阵/优化器第五批重录状态见 DELIVERY.md 第五批章节。")
DISTANCE_TYPES = {1: ("短距離", 1200), 2: ("マイル/英里", 1600),
                  3: ("中距離", 2000), 4: ("長距離", 3200)}
STYLE_NAME = {1: "逃", 2: "先", 3: "差", 4: "追"}

# 智力系数表（用户提供 + 图片复核）；档位间线性插值（STUB：插值方式未经代码证实）
WIZ_COEF_TABLE = [(1300, 0.1), (1400, 0.2), (1500, 0.5), (1600, 0.8),
                  (1700, 0.85), (1800, 0.9), (1900, 1.0), (2000, 1.01)]
# PhaseCoef[phase][style]：paramdefine WizLimitBreakBuff.PhaseParamArray 实物
PHASE_COEF = {0: {1: 0.26, 2: 0.21, 3: 0.19, 4: 0.15},
              1: {1: 0.23, 2: 0.21, 3: 0.18, 4: 0.17},
              2: {1: 0.19, 2: 0.21, 3: 0.23, 4: 0.25},
              3: {1: 0.16, 2: 0.21, 3: 0.24, 4: 0.27}}
# 增幅对象：paramdefine TargetAbilityTypeArray=[27,22]（目标速度+加速度）。
# 用户称"3大类、图标未知、默认目标速度类"——与实物两类不一致，报告中标注；
# 主口径以实物 [27,22]，另给仅[27]敏感性说明。
WIZ_BUFF_TYPES = [27, 22]

EFFECT_NAME = {1: "速度属性", 2: "耐力属性", 3: "力量属性", 4: "根性属性", 5: "智力属性",
               8: "视野?", 9: "体力回复", 21: "目标速度(负)", 22: "加速度",
               27: "目标速度", 28: "变道速度", 31: "即时速度"}
POSITIVE_SELF_TYPES = {1, 2, 3, 4, 5, 9, 22, 27, 28, 31}

def wiz_coef(wiz):
    t = WIZ_COEF_TABLE
    if wiz <= t[0][0]:
        return t[0][1] * max(0.0, (wiz - 1200) / 100.0)  # STUB 表外
    for (x0, y0), (x1, y1) in zip(t, t[1:]):
        if wiz <= x1:
            return y0 + (y1 - y0) * (wiz - x0) / (x1 - x0)
    return t[-1][1]

def wiz_boost_pct(wiz, style, phase):
    """增幅% = PhaseCoef × 智力系数 ×100。1700差: 16.15/15.3/19.55/20.4（图:16.2/15.3/19.6/20.4）。"""
    return PHASE_COEF[phase][style] * wiz_coef(wiz) * 100.0

def lot_probability(wiz):
    """发动率（社区理论参考，STUB）：100-9000/智力，保底20%。1700→94.71%。"""
    return max(20.0, 100.0 - 9000.0 / max(1.0, wiz)) / 100.0

# ---------- 数据装载 ----------
def _load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def load_all():
    skills = _load(os.path.join(DATA, "master-cdn", "skill_data.json"))
    need = {r["id"]: r["need_skill_point"]
            for r in _load(os.path.join(DATA, "master-cdn", "single_mode_skill_need_point.json"))}
    ura = {r["Id"]: r["Name"] for r in _load(os.path.join(DATA, "ura", "skill_data.json"))}
    courses = _load(os.path.join(DATA, "courses.json"))["courses"]
    course = next(c for c in courses if c["course_id"] == COURSE_ID)
    rcs = next(r for r in _load(os.path.join(DATA, "master-cdn", "race_course_set.json"))
               if r["id"] == COURSE_ID)
    param = _load(os.path.join(DATA, "race-paramdefine.json"))["data"]
    return skills, need, ura, course, rcs, param

# ---------- 条件表达式：静态求值 ----------
_TERM = re.compile(r"^(!?)([a-z_][a-z0-9_]*)(>=|<=|==|!=|>|<)(-?\d+(?:\.\d+)?)$")
_CMP = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}

def static_eval(expr, ctx):
    """对 ctx 中已知变量真实求值（@=OR, &=AND, !=NOT）；未知变量视为未知(不否决)。
    返回 True/False：是否存在一条 OR 分支与已知静态量相容。"""
    if not expr:
        return True
    for branch in str(expr).split("@"):
        ok = True
        for term in branch.split("&"):
            term = term.strip()
            if not term:
                continue
            m = _TERM.match(term)
            if not m or m.group(2) not in ctx:
                continue
            r = _CMP[m.group(3)](float(ctx[m.group(2)]), float(m.group(4)))
            if m.group(1):
                r = not r
            if not r:
                ok = False
                break
        if ok:
            return True
    return False

def branches_of(row, distance):
    out = []
    for a in (1, 2, 3):
        eff = [{"type": int(row[f"ability_type_{a}_{b}"]),
                "value": float(row[f"float_ability_value_{a}_{b}"]) / 10000.0,
                "raw_value": float(row[f"float_ability_value_{a}_{b}"]),
                "target_type": int(row[f"target_type_{a}_{b}"])}
               for b in (1, 2, 3) if row[f"ability_type_{a}_{b}"]]
        cond, pre = row[f"condition_{a}"] or "", row[f"precondition_{a}"] or ""
        if eff or cond:
            t = row[f"float_ability_time_{a}"]
            out.append({"index": a, "precondition": pre, "condition": cond, "effects": eff,
                        # 持续 = 基础值 × 距离/1000（引擎口径，社区理论参考 STUB）；-1=常驻(绿技)
                        "duration_s": (t / 10000.0 * distance / 1000.0) if t and t > 0 else 0.0,
                        "duration_raw": t,
                        "cooldown_s": (row[f"float_cooldown_time_{a}"] or 5000000) / 10000.0 * distance / 1000.0})
    return out

def static_ctx(distance_type):
    return {"ground_type": GROUND_TYPE, "running_style": RUNNING_STYLE,
            "distance_type": distance_type, "track_id": TRACK_ID,
            "course_distance": DISTANCE_TYPES[distance_type][1], "rotation": ROTATION}

def filter_pipeline(skills, need, distance_type):
    """顺序过滤 + 统计。返回 (compatible_rows, stats_counter, excluded_examples)。
    每行带 _branches/_compat（与静态量相容的分支）。"""
    ctx = static_ctx(distance_type)
    dist = DISTANCE_TYPES[distance_type][1]
    stats, kept, examples = collections.Counter(), [], collections.defaultdict(list)
    def drop(reason, row):
        stats[reason] += 1
        if len(examples[reason]) < 3:
            examples[reason].append(row["id"])
    for row in skills:
        if row["rarity"] not in (1, 2):
            drop("稀有度非白/金(固有/继承/进化等,不可普通习得)", row); continue
        if not row["is_general_skill"]:
            drop("非通用技能(is_general_skill=0)", row); continue
        if row["id"] not in need:
            drop("无技能点成本记录(need_point缺失)", row); continue
        brs = branches_of(row, dist)
        eff = [e for b in brs for e in b["effects"]]
        if row["icon_id"] % 10 == 4 or any(e["value"] < 0 and e["target_type"] == 1 for e in eff):
            drop("紫技/负面(自身负效果)", row); continue
        if any(e["target_type"] != 1 for e in eff):
            drop("妨害类(目标为他人,本池排除)", row); continue
        if not any(e["type"] in POSITIVE_SELF_TYPES and e["value"] > 0 for e in eff):
            drop("无正向自身效果", row); continue
        compat = [b for b in brs if static_eval(b["precondition"], ctx)
                  and static_eval(b["condition"], ctx)]
        if not compat:
            killers = [v for v in ("ground_type", "running_style", "distance_type", "track_id")
                       if not any(static_eval(b["precondition"], {v: ctx[v]})
                                  and static_eval(b["condition"], {v: ctx[v]}) for b in brs)]
            drop("静态条件不满足:" + ("+".join(killers) if killers else "组合"), row); continue
        r = dict(row); r["_branches"] = brs; r["_compat"] = compat; r["_cost"] = need[row["id"]]
        kept.append(r)
    stats["静态相容(合法候选)"] = len(kept)
    return kept, stats, examples

SPECIFIC_TOKENS = ("running_style==3", "distance_type==2", "ground_type==1", "track_id==10006")

def select_pool(kept):
    """专项池：同 group 只保留最高稀有度（金覆盖白，不可叠加习得的口径），
    且相容分支中含跑法/距离/地面/赛场专项条件之一。通用技（弯道/直线等）不在本池，
    数量在报告中明示，不冒充全集。"""
    best = {}
    for r in kept:
        g = r["group_id"]
        if g not in best or r["rarity"] > best[g]["rarity"]:
            best[g] = r
    pool, generic = [], 0
    for r in best.values():
        text = " ".join(b["precondition"] + " " + b["condition"] for b in r["_compat"])
        if any(tok in text for tok in SPECIFIC_TOKENS):
            pool.append(r)
        else:
            generic += 1
    pool.sort(key=lambda r: r["id"])
    return pool, {"dedup_groups": len(best), "generic_excluded_by_scope": generic}

def inherited_original(row_id, by_id):
    """继承固有 9xxxxx -> 原固有 1xxxxx（实物配对：300/302 对存在，同条件249/300，
    持续比中位0.6、效果值比中位0.43；成本统一200）。非继承返回 None。"""
    if 900000 <= row_id < 1000000:
        orig = by_id.get(int("1" + str(row_id)[1:]))
        return orig
    return None

def evolved_candidates(skills, need, ura, pool_ids, cap=10):
    """进化固有/进化金技 rarity=6：静态相容+专项者144个，抽样纳入 cap 个：
    优先原技在池内(talent映射)、有名、效果量大。成本无 need_point 记录：
    有原技映射用原技成本，否则200（推断标注）。进化条件以 skill_upgrade_* 表为准，
    条件语义(upgrade_type/timing_type)无代码证据，标注推断。"""
    ctx = static_ctx(DISTANCE_TYPE)
    talent = _load(os.path.join(DATA, "ura", "talent_skill_sets.json"))
    base_of = {}
    for card, rows in talent.items():
        for row in rows:
            for k in row.get("UpgradeSkills", {}):
                base_of[int(k)] = (int(card), row["SkillId"])
    cands = []
    for r in skills:
        if r["rarity"] != 6:
            continue
        brs = branches_of(r, 1600)
        eff = [e for b in brs for e in b["effects"]]
        if any(e["target_type"] != 1 or e["value"] < 0 for e in eff):
            continue
        if not any(e["type"] in POSITIVE_SELF_TYPES and e["value"] > 0 for e in eff):
            continue
        compat = [b for b in brs if static_eval(b["precondition"], ctx)
                  and static_eval(b["condition"], ctx)]
        if not compat:
            continue
        text = " ".join(b["precondition"] + " " + b["condition"] for b in compat)
        if not any(t in text for t in SPECIFIC_TOKENS):
            continue
        rr = dict(r); rr["_branches"] = brs; rr["_compat"] = compat
        base = base_of.get(r["id"], (None, None))[1]
        rr["_base_skill_id"] = base
        rr["_cost"] = need.get(base, 200) if base else 200
        rr["_cost_source"] = "原技need_point" if base in need else "推断200(无need_point记录)"
        mag = sum(abs(e["value"]) for e in eff if e["type"] in (22, 27, 31))
        rr["_sort"] = (base in pool_ids, r["id"] in ura, mag)
        cands.append(rr)
    cands.sort(key=lambda r: r["_sort"], reverse=True)
    return cands[:cap], len(cands)

def choose_branch(row):
    """报告与分类用的代表分支：取正向效果量级最大者。注入引擎的是全部相容
    分支（inline_branches），否则依赖前一分支已发动的分支永不触发。"""
    def score(b):
        return sum(abs(e["value"]) for e in b["effects"] if e["value"] > 0)
    return max(row["_compat"], key=score)


# ---------- 购买层约束 + 消融依赖标注（借 mioX 思想，GPL 不搬代码） ----------
# 思想来源：uma-team-repos/MIOX-DEEPDIVE.md §3.1/§2.2（实际价、背景技能、
# 金/白与○/◎替换不叠加、前置抵扣、进化方向二选一；消融只去效果保留发动
# + dependentIds）。本实现为我方独立设计，数值口径以 master-cdn 实物为准：
# need_point 中金技价与同 group 最高白技价 312/349 组相等（2026-12-22 直读），
# 故「列表价抵扣」只是模型估计、非游戏事实；零/负增量估计必须以用户实际价
# 复核（price_uncertain 标注）。实际价语义（本层定义）：actual_prices[id] =
# 该技从零购入的总价（购买界面显示价，含下位前置），增量价 = 总价 - 背景中
# 被替换前置的总价（实际价优先、否则列表价），下限 0，不重复计费。
HISTORY_KEYS = frozenset({
    "activate_count_all", "activate_count_all_team", "activate_count_start",
    "activate_count_middle", "activate_count_end_after",
    "activate_count_later_half", "activate_count_heal",
    "activate_count_param_skill", "is_activate_any_skill",
    "is_activate_heal_skill", "is_activate_other_skill_detail",
    "is_used_skill_id", "is_used_skill_id_with_detail_one",
    "is_other_character_activate_advantage_skill",
    "is_popularity_top_character_activate_advantage_skill",
    "succession_skill_count", "is_exist_skill_id"})

def dependency_info(*exprs):
    """条件串的发动史依赖标注：history_keys（依赖已发动计数/指定技已发动等）、
    used_skill_ids（is_used_skill_id==<id> 明确依赖的技能）、history_dependent。
    单技配对评估中此类技能可能因前提缺失被判不能发动，须与真不能发动区分；
    消融时整技删除会连带杀死依赖者（重复归因），故消融须 inert 口径。"""
    keys, used = set(), set()
    for expr in exprs:
        for term in re.split(r"[@&]", str(expr or "")):
            m = _TERM.match(term.strip())
            if not m:
                continue
            if m.group(2) in HISTORY_KEYS:
                keys.add(m.group(2))
            if m.group(2) in ("is_used_skill_id",
                              "is_used_skill_id_with_detail_one",
                              "is_exist_skill_id") and m.group(3) == "==":
                used.add(int(float(m.group(4))))
    return {"history_keys": sorted(keys), "used_skill_ids": sorted(used),
            "history_dependent": bool(keys)}

def dependent_ids_of(skill_id, cond_by_id):
    """构筑内依赖 skill_id 发动史的其他技能（dependentIds 标注）：
    条件含 is_used_skill_id==skill_id，或含计数型历史键（activate_count_* /
    is_activate_*，其发动可能依赖本技计数贡献）。cond_by_id: id->条件串 iterable。"""
    out = []
    for oid, exprs in cond_by_id.items():
        if oid == skill_id:
            continue
        info = dependency_info(*exprs)
        if skill_id in info["used_skill_ids"] or (
                info["history_keys"] and set(info["history_keys"]) - {
                    "is_activate_other_skill_detail", "is_exist_skill_id"}):
            out.append(oid)
    return sorted(out)

def purchase_meta_of(row, list_price=None):
    """池行/结果行 -> 购买层元数据。list_price 缺省取 _cost/cost（need_point
    或进化原技代理价，来源见各行 cost_source）。"""
    return {"group_id": row.get("group_id"), "rarity": row.get("rarity"),
            "base_skill_id": row.get("_base_skill_id", row.get("base_skill_id")),
            "evolution_key": row.get("_evolution_key", row.get("evolution_key")),
            "list_price": (list_price if list_price is not None
                           else row.get("_list_cost", row.get("_cost",
                                                           row.get("cost"))))}

def _tier(m):
    """同 group 档位序：稀有度优先、列表价次之（○90<◎110<金130 类实物分布；
    金白同价时稀有度分档）。仅作替换方向判定，非游戏事实声明。"""
    return (m.get("rarity") or 0, m.get("list_price") or 0)

def _replaces(new_id, old_id, meta):
    """new 是否向上替换 old（同 group 高档替换低档：○->◎/白->金，或进化技
    替换原技）。同档/降档不算替换（购买合法性另判降级）。"""
    if new_id == old_id:
        return False
    nm, om = meta.get(new_id, {}), meta.get(old_id, {})
    if nm.get("base_skill_id") is not None and nm.get("base_skill_id") == old_id:
        return True
    return (nm.get("group_id") is not None
            and nm.get("group_id") == om.get("group_id")
            and _tier(nm) > _tier(om))

def _conflicts(a, b, meta):
    """两技不可共存：同 group、进化/原技、同原技多进化方向、同进化槽
    （evolution_key 相同，如同卡同 rank 两方向）。"""
    if a == b:
        return True
    am, bm = meta.get(a, {}), meta.get(b, {})
    if am.get("group_id") is not None and am.get("group_id") == bm.get("group_id"):
        return True
    if am.get("base_skill_id") is not None and am.get("base_skill_id") in (b, bm.get("base_skill_id")):
        return True
    if bm.get("base_skill_id") is not None and bm.get("base_skill_id") == a:
        return True
    return (am.get("evolution_key") is not None
            and am.get("evolution_key") == bm.get("evolution_key"))

def effective_ids(background_ids, selected_ids, meta):
    """背景 + 购买选择 -> 实际参战技能集：选择替换背景同 group/原技
    （替换不叠加），背景其余技能保留参战、不计预算。假设选择合法
    （purchase_legal 先行检查）；非法时后入者覆盖先入冲突者。"""
    eff = list(background_ids)
    for sid in selected_ids:
        eff = [x for x in eff if not _conflicts(sid, x, meta)]
        eff.append(sid)
    return eff

def purchase_legal(selected_ids, background_ids, meta, budget=None,
                   actual_prices=None):
    """购买合法性：选择内部无替换冲突（金白/○◎/进化方向不叠加）、不重复
    购买背景已有技、不降级购买（背景已有同 group 更高稀有度或其进化技）、
    增量总价不超预算。返回 (ok, reason)。"""
    sel, bg = list(selected_ids), list(background_ids)
    if len(sel) != len(set(sel)):
        return False, "选择含重复技能"
    for i, a in enumerate(sel):
        for b in sel[i + 1:]:
            if _conflicts(a, b, meta):
                return False, f"替换冲突不可叠加:{a}/{b}（同group/进化方向）"
    for sid in sel:
        if sid in bg:
            return False, f"背景已有技能不可重复购买:{sid}"
        for old in bg:
            if _conflicts(sid, old, meta) and not _replaces(sid, old, meta):
                return False, f"降级/同档购买:{sid} 已被背景 {old} 覆盖（替换不叠加）"
    if budget is not None:
        cost = purchase_cost(sel, bg, meta, actual_prices)["incremental_cost"]
        if cost > budget:
            return False, f"增量价 {cost} 超预算 {budget}"
    return True, "合法"

def purchase_cost(selected_ids, background_ids, meta, actual_prices=None):
    """增量购买价（前置抵扣）：每技总价（实际价优先、否则列表价）减去背景中
    被其替换前置的总价（实际价优先、否则列表价，无价记 0），下限 0。
    返回明细：逐技 total/credit/incremental/price_source/price_uncertain。
    price_uncertain=True 表示列表价抵扣估计增量<=0 或进化代理价，须实际价复核，
    不得当作免费技能结论。背景技能本身不计预算（已学/固有，沉没成本）。"""
    actual = {int(k): v for k, v in (actual_prices or {}).items()}
    def total(sid):
        if sid in actual:
            return actual[sid], "实际价(用户输入,总价口径)"
        lp = meta.get(sid, {}).get("list_price")
        return (lp if lp is not None else 0), "列表价need_point/代理价(估计)"
    rows, inc_total = [], 0
    for sid in selected_ids:
        tot, src = total(sid)
        credit, credit_from = 0, None
        for old in background_ids:
            if _replaces(sid, old, meta):
                c, _ = total(old)
                if c > credit:
                    credit, credit_from = c, old
        inc = max(0, tot - credit)
        inc_total += inc
        rows.append({"id": sid, "total_price": tot, "credit": credit,
                     "credit_from_background_id": credit_from,
                     "incremental_price": inc, "price_source": src,
                     "price_uncertain": bool(
                         sid not in actual and (inc <= 0 and credit > 0))})
    return {"incremental_cost": inc_total, "per_skill": rows,
            "background_ids": list(background_ids),
            "note": "实际价=从零购入总价(含下位前置);增量=总价-背景被替换前置总价,"
                    "下限0;列表价抵扣为模型估计(金价≈白价实物),零增量估计须实际价复核"}

def incremental_prices(candidate_ids, background_ids, meta, actual_prices=None):
    """候选逐技增量价 dict（供搜索成本），与 purchase_cost 单技口径一致。"""
    return {r["id"]: r["incremental_price"] for r in
            purchase_cost(list(candidate_ids), background_ids, meta,
                          actual_prices)["per_skill"]}

def parse_id_list(text):
    """'id,id' -> [int]；空/None -> []。"""
    if not text:
        return []
    return [int(x) for x in str(text).replace("，", ",").split(",") if x.strip()]

def parse_actual_prices(text):
    """'id:price,id:price' -> {int:int}；空/None -> {}。价格须非负整数。"""
    out = {}
    if not text:
        return out
    for part in str(text).replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        sid, sep, price = part.partition(":")
        if not sep or int(price) < 0:
            raise ValueError(f"实际价格式须 id:price 且非负，得到 {part!r}")
        out[int(sid)] = int(price)
    return out

def inert_spec(spec):
    """技能规格的消融副本：只去效果、保留发动（引擎 inert 标记）。"""
    out = dict(spec)
    out["inert"] = True
    return out

# ---------- 引擎接入（配对模拟） ----------
def engine_condition(cond):
    """master 条件原样透传引擎（condkeys-v2）：track_id/slope 游戏编码、rotation
    （race_course_set.turn）、up_slope_random(_later_half) 随机区均已由引擎原生
    支持（engine/CONDITION-KEYS-UPDATE.md §2.4/§2.5），旧翻译（rotation→always、
    up_slope_random→slope==1 窗口近似）已删除，不得恢复。"""
    return cond or ""

def inline_branches(row):
    """全部静态相容分支 -> 引擎内联分支。detail 保留主数据分支号，供
    is_activate_other_skill_detail（前一分支已发动）求值。"""
    return [{"detail": b["index"],
             "precondition": engine_condition(b["precondition"]),
             "condition": engine_condition(b["condition"]),
             "duration": b["duration_s"], "cooldown": b["cooldown_s"],
             "effects": [{"type": e["type"], "value": e["raw_value"],
                          "target_type": e["target_type"]} for e in b["effects"]]}
            for b in row["_compat"]]

def inline_skill(row, ura):
    return {"id": row["id"],  # 发动史 is_used_skill_id/CRN 键控须带 id（与 matrix 一致）
            "name": ura.get(row["id"]) or f"skill{row['id']}",
            "force": True,  # 关发动率抽签，期望值另乘 lot_probability
            "branches": inline_branches(row)}

def background_spec(row, ura, distance=1600):
    """背景技能（已学/固有）规格：不经三限制过滤（已在身上），全部
    分支注入；参战但不计预算。row 为 skill_data 原行。"""
    r = dict(row)
    r["_branches"] = branches_of(row, distance)
    r["_compat"] = r["_branches"]
    spec = inline_skill(r, ura)
    if 900000 <= row["id"] < 1000000:
        spec["succession"] = True  # 继承固有计数 succession_skill_count
    return spec

def field(skills_for_focal):
    """9 人场：逃1 先3 差3(含焦点) 追2。焦点 差/智力1700。"""
    base = [("逃", 1, 1700), ("先1", 2, 1700), ("先2", 2, 1690), ("焦点差", 3, 1700),
            ("差2", 3, 1690), ("差3", 3, 1680), ("追1", 4, 1710), ("追2", 4, 1700),
            ("先3", 2, 1680)]
    return [{"name": n, "style": s,
             "stats": {"speed": sp, "stamina": 1100, "power": 1200, "guts": 800, "wiz": WIZ},
             "skills": skills_for_focal if n == "焦点差" else []} for n, s, sp in base]

def paired_eval(simulate, skill_specs, baselines):
    """同 seed 配对：delta = baseline_time - skill_time（正=变快）。"""
    cfg = {"course_id": COURSE_ID, "temptation": False, "start_delay": False,
           "sample_every_ticks": 99999, "wiz_buff_types": WIZ_BUFF_TYPES}
    deltas, events, stub = [], [], set()
    for seed in SEEDS:
        r = simulate(cfg, field(skill_specs), seed=seed)
        focal = next(x for x in r["rankings"] if x["name"] == "焦点差")
        deltas.append(baselines[seed] - focal["time"])
        events += [dict(e, seed=seed) for e in r["skill_events"]
                   if e.get("horse") == "焦点差"]
        stub |= set(r["meta"].get("stub_hits", []))
    return deltas, events, stub

REASON_TAXONOMY = [
    ("目标速度已达上限", "目标速度已达上限"),
    ("放缓PaseDown稀释", "位置意识稀释"), ("放缓PaseDown稀释", "解除放缓"),
    ("持续期与冲刺错位", "持续期错位"), ("持续期与冲刺错位", "匀速段"),
    ("持续期与冲刺错位", "冲线截断"),
    ("封堵稀释", "封堵"), ("加速未完成打折", "加速未完成"),
    ("回复溢出", "回复"), ("效果类型未映射(STUB)", "未映射"),
]

def classify(row, deltas, events, is_passive):
    fired_seeds = len(set())  # 由调用方按 seed 事件数修正，见 evaluate
    med = statistics.median(deltas) if deltas else 0.0
    reasons = collections.Counter()
    for e in events:
        for r in e.get("ineffective_reasons", []):
            mapped = next((k for k, pat in REASON_TAXONOMY if pat in r), r)
            reasons[mapped] += 1
        if e.get("mode") == "pasedown":
            reasons["放缓PaseDown中发动"] += 1
    return med, reasons

def evaluate_pool(pool, ura, simulate, by_id=None, background=None,
                  meta=None, actual_prices=None):
    """单技配对评估。background={id:spec} 背景技能（已学/固有）：基线=仅背景，
    单技 Δ=背景基础上新增/替换该技的增量收益，cost=增量价（前置抵扣）；
    无背景时与旧口径一致（基线空技能、cost=列表价）。"""
    background = background or {}
    bg_ids = list(background)
    if meta is None:
        meta = {r["id"]: purchase_meta_of(r) for r in pool}
    cfg = {"course_id": COURSE_ID, "temptation": False, "start_delay": False,
           "sample_every_ticks": 99999, "wiz_buff_types": WIZ_BUFF_TYPES}
    baselines, base_info = {}, {}
    for seed in SEEDS:
        r = simulate(cfg, field([background[i] for i in bg_ids]), seed=seed)
        f = next(x for x in r["rankings"] if x["name"] == "焦点差")
        baselines[seed] = f["time"]; base_info[seed] = f
    lot = lot_probability(WIZ)
    results = []
    for row in pool:
        spec = inline_skill(row, ura)
        branch = choose_branch(row)
        is_passive = bool(branch["effects"]) and all(
            e["type"] in (1, 2, 3, 4, 5) for e in branch["effects"])
        eff = effective_ids(bg_ids, [row["id"]], meta)
        specs = [spec if i == row["id"] else background[i] for i in eff]
        deltas, all_events, stub = paired_eval(simulate, specs, baselines)
        events = [e for e in all_events if e.get("skill_id") == row["id"]]
        # 发动场次按 seed 去重：多分支技能一场可有多次事件（常驻绿技事件数=0但被动生效）
        fired = len({e["seed"] for e in events})
        med, reasons = classify(row, deltas, events, is_passive)
        eff_events = sum(1 for e in events if e.get("effective"))
        benefit_m = [e["benefit_m"] for e in events if e.get("benefit_m")]
        trig_pos = [e["pos"] for e in events]
        # 保守期望：未发动归零（Δ为RNG噪声）；发动率不足按比例折；含发动率期望
        if is_passive:
            expected_delta = med
        elif fired == 0:
            expected_delta = 0.0
        else:
            expected_delta = med * lot * min(1.0, fired / (len(SEEDS) * 2 / 3))
        if is_passive:
            verdict = "有效(常驻)" if med > 0.01 else "能发动但无效(常驻无收益)"
            if med <= 0.01:
                reasons["常驻属性未转化为用时收益(体力/属性非瓶颈)"] += 1
        elif fired == 0:
            verdict = "不能发动(条件窗口不存在/未满足)"
            reasons["条件窗口不存在或本场进程未满足"] += 1
        elif med > 0.01 and fired >= 5:
            verdict = "有效"
        elif med > 0.01 and fired >= 3:
            verdict = "有效但发动不稳定"
        else:
            verdict = "能发动但无效"
            if not reasons:
                reasons["发动后用时无改善(位置/封堵/进程稀释)"] += 1
        _price = purchase_cost([row["id"]], bg_ids, meta, actual_prices)["per_skill"][0]
        _legal = purchase_legal([row["id"]], bg_ids, meta)
        if fired == 0 and not is_passive and dependency_info(
                branch["precondition"], branch["condition"])["history_dependent"]:
            reasons["前提依赖发动史(单技/背景下前提未满足,不等于真不能发动)"] += 1
        results.append({
            "id": row["id"], "name": ura.get(row["id"]) or f"(ura无名 id={row['id']})",
            "kind": ("进化固有/进化技" if row["rarity"] == 6 else
                     "继承固有" if 900000 <= row["id"] < 1000000 else "普通白/金"),
            "base_skill_id": row.get("_base_skill_id"),
            "cost_source": row.get("_cost_source", "need_point实物"),
            "rarity": row["rarity"], "group_id": row["group_id"],
            "cost": _price["incremental_price"], "list_cost": row["_cost"],
            "credit": _price["credit"], "price_source": _price["price_source"],
            "price_uncertain": _price["price_uncertain"],
            "purchasable": _legal[0], "purchase_illegal_reason": None if _legal[0] else _legal[1],
            "evolution_key": row.get("_evolution_key"),
            "dependency": dependency_info(branch["precondition"], branch["condition"]),
            "icon_id": row["icon_id"], "category": row["skill_category"],
            "branch_index": branch["index"], "n_compat_branches": len(row["_compat"]),
            "precondition": branch["precondition"], "condition": branch["condition"],
            "duration_s": round(branch["duration_s"], 3),
            "effects": [{"type": e["type"], "kind": EFFECT_NAME.get(e["type"], f"type{e['type']}"),
                         "value": e["value"],
                         "wiz_boost_eligible": e["type"] in WIZ_BUFF_TYPES}
                        for e in branch["effects"]],
            "passive": is_passive, "fired_seeds": fired, "effective_events": eff_events,
            "trigger_pos_median": round(statistics.median(trig_pos), 1) if trig_pos else None,
            "delta_time_median_s": round(med, 4),
            "delta_time_mean_s": round(statistics.mean(deltas), 4),
            "expected_delta_s": round(expected_delta, 4),
            "benefit_m_median": round(statistics.median(benefit_m), 3) if benefit_m else None,
            "verdict": verdict, "reasons": dict(reasons),
            "stub_hits": sorted(stub),
            "efficiency_per_100pt": round(expected_delta / _price["incremental_price"] * 100, 5)
            if _price["incremental_price"] else None,
        })
    results.sort(key=lambda x: -x["expected_delta_s"])
    return results, baselines, base_info

# ---------- 组合搜索（代理目标 + 引擎复核） ----------
def surrogate(subset):
    """单技能期望收益叠加 + 窗口重叠折扣（STUB 代理，非真实叠加公式）。"""
    items = sorted(subset, key=lambda x: -x["expected_delta_s"])
    total, taken = 0.0, []
    for it in items:
        if it["expected_delta_s"] <= 0:
            continue
        factor = 1.0
        if it["trigger_pos_median"] is not None:
            for t in taken:
                if t["trigger_pos_median"] is not None and \
                        abs(t["trigger_pos_median"] - it["trigger_pos_median"]) < max(60.0, it["duration_s"] * 20):
                    factor *= 0.7
        total += it["expected_delta_s"] * factor
        taken.append(it)
    return total

def _search_meta(results, meta):
    if meta is not None:
        return meta
    return {r["id"]: {"group_id": r.get("group_id"), "rarity": r.get("rarity"),
                      "base_skill_id": r.get("base_skill_id"),
                      "evolution_key": r.get("evolution_key"),
                      "list_price": r.get("list_cost", r.get("cost"))}
            for r in results}

def beam_search(results, budget=BUDGET, width=8, cand_n=32,
                background_ids=(), meta=None):
    """代理束搜索。购买合法性：同 group/进化方向不叠加、不降级购背景技
    （此前只查预算+重复，进化技可与原技同选虚报叠加收益）。
    前提依赖技单技期望可为 0（前提缺失），额外纳入候选不永久剔除。"""
    meta = _search_meta(results, meta)
    purchasable = [r for r in results if r.get("purchasable", True)]
    cands = [r for r in purchasable if r["expected_delta_s"] > 0.005][:cand_n]
    extra = [r for r in purchasable if r not in cands
             and r.get("dependency", {}).get("history_dependent")][:8]
    cands = cands + extra
    beam = [(0.0, (), 0)]
    best = beam[0]
    for _depth in range(12):
        nxt = {}
        for score, ids, cost in beam:
            for c in cands:
                if c["id"] in ids or cost + c["cost"] > budget:
                    continue
                if not purchase_legal(ids + (c["id"],), background_ids, meta)[0]:
                    continue
                nids = tuple(sorted(ids + (c["id"],)))
                if nids in nxt:
                    continue
                subset = [r for r in cands if r["id"] in nids]
                nxt[nids] = (surrogate(subset), nids, cost + c["cost"])
        if not nxt:
            break
        beam = sorted(nxt.values(), key=lambda x: -x[0])[:width]
        if beam[0][0] > best[0]:
            best = beam[0]
    return best, cands

def greedy(results, budget=BUDGET, background_ids=(), meta=None):
    meta = _search_meta(results, meta)
    ids, cost = [], 0
    for r in sorted([x for x in results if x["expected_delta_s"] > 0.005
                     and x.get("purchasable", True)
                     and x["efficiency_per_100pt"] is not None],
                    key=lambda x: -x["efficiency_per_100pt"]):
        if cost + r["cost"] <= budget and purchase_legal(
                ids + [r["id"]], background_ids, meta)[0]:
            ids.append(r["id"]); cost += r["cost"]
    subset = [r for r in results if r["id"] in ids]
    return (surrogate(subset), tuple(sorted(ids)), cost)


# ---------- 分析框架：四问（触发位置/为何可触发/代码判定/同类通用） ----------
CLASS_RULES = [
    ("常驻绿技型", lambda c, e: all(x["type"] in (1,2,3,4,5,8) for x in e)),
    ("随机相位型", lambda c, e: "phase_random" in c or "phase_firsthalf_random" in c or "phase_laterhalf_random" in c),
    ("弯道随机型", lambda c, e: "corner_random" in c or "all_corner_random" in c or "is_finalcorner" in c),
    ("坡道型", lambda c, e: "slope" in c),
    ("直线/终直型", lambda c, e: "straight" in c or "is_last_straight" in c),
    ("冲刺型", lambda c, e: "lastspurt" in c),
    ("顺序/位置型", lambda c, e: "order" in c),
    ("距离率型", lambda c, e: "distance_rate" in c or "remain_distance" in c),
    ("回复型", lambda c, e: any(x["type"] == 9 for x in e)),
    ("加速度型", lambda c, e: any(x["type"] == 22 for x in e)),
    ("目标速度型", lambda c, e: any(x["type"] == 27 for x in e)),
    ("其他", lambda c, e: True),
]
def skill_class(cond, effects):
    for name, f in CLASS_RULES:
        if f(cond or "", effects):
            return name
    return "其他"

def why_chain(row_result):
    """条件求值链：静态项真实求值结果 + 动态项清单（进程中判定）。"""
    ctx = static_ctx(DISTANCE_TYPE)
    chain = []
    for expr_name in ("precondition", "condition"):
        expr = row_result[expr_name]
        if not expr:
            continue
        for branch in expr.split("@"):
            terms = []
            for term in branch.split("&"):
                m = _TERM.match(term.strip())
                if not m:
                    terms.append(f"{term}=?(无法解析)")
                elif m.group(2) in ctx:
                    r = _CMP[m.group(3)](float(ctx[m.group(2)]), float(m.group(4)))
                    if m.group(1): r = not r
                    terms.append(f"{term}→{'真' if r else '假'}(静态={ctx[m.group(2)]})")
                else:
                    terms.append(f"{term}→动态判定")
            chain.append({"expr": expr_name, "branch": branch, "terms": terms,
                          "static_compatible": static_eval(branch, ctx)})
    return chain

def annotate_framework(results, pool_by_id, by_id, ura):
    """给每技能补四问字段；返回按类归纳。"""
    classes = collections.Counter()
    for r in results:
        cond = (r["precondition"] + " " + r["condition"]).strip()
        r["class"] = skill_class(cond, r["effects"])
        classes[r["class"]] += 1
        phase = None
        if r["trigger_pos_median"] is not None:
            frac = r["trigger_pos_median"] / 1600
            phase = 0 if frac < 1/6 else 1 if frac < 2/3 else 2 if frac < 5/6 else 3
        r["analysis"] = {
            "where_trigger": (f"中位触发位置 {r['trigger_pos_median']}m（phase={phase}，"
                              f"发动{r['fired_seeds']}/{len(SEEDS)}场）" if r["trigger_pos_median"] is not None
                              else "本场进程未触发（窗口不存在或动态条件未满足）"),
            "why_chain": why_chain(r),
            "code_logic": ("master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + "
                           "engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→"
                           "condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→"
                           "冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。"),
            "generalization": f"属「{r['class']}」类，同类规则见 class_summary",
        }
        # 继承固有折扣实物核对
        if r["kind"] == "继承固有":
            orig = inherited_original(r["id"], by_id)
            if orig:
                ob = branches_of(orig, 1600)[0]; ib = branches_of(pool_by_id[r["id"]], 1600)[0]
                r["inherited_from"] = {
                    "original_id": orig["id"], "original_name": ura.get(orig["id"]),
                    "same_condition": orig["condition_1"] == pool_by_id[r["id"]]["condition_1"],
                    "duration_ratio": round(ib["duration_s"] / ob["duration_s"], 3) if ob["duration_s"] else None,
                    "effect_values_original": [e["value"] for e in ob["effects"]],
                    "effect_values_inherited": [e["value"] for e in ib["effects"]],
                }
    summary = {}
    for cls, n in classes.most_common():
        members = [r for r in results if r["class"] == cls]
        summary[cls] = {"count": n,
                        "verdicts": dict(collections.Counter(r["verdict"] for r in members)),
                        "rule": CLASS_RULES[[c for c, _ in CLASS_RULES].index(cls)][0] + "：同类条件/效果判定规则一致，差异在阈值与窗口位置（见各技能 why_chain）"}
    return summary

def deep_dive(results):
    """抽样深析：有效Top1、能发动但无效1、不能发动1、继承固有1、进化1、常驻1。"""
    picks, seen = [], set()
    def pick(pred, label):
        for r in results:
            if r["id"] not in seen and pred(r):
                picks.append({"sample_role": label, "id": r["id"], "name": r["name"],
                              "kind": r["kind"], "class": r["class"], "cost": r["cost"],
                              "condition": r["condition"], "precondition": r["precondition"],
                              "effects": r["effects"], "verdict": r["verdict"],
                              "where": r["analysis"]["where_trigger"],
                              "why_chain": r["analysis"]["why_chain"],
                              "code_logic": r["analysis"]["code_logic"],
                              "generalization": r["analysis"]["generalization"],
                              "inherited_from": r.get("inherited_from")})
                seen.add(r["id"]); return
    pick(lambda r: r["verdict"] == "有效", "有效代表")
    pick(lambda r: "能发动但无效" in r["verdict"], "能发动但无效代表")
    pick(lambda r: "不能发动" in r["verdict"], "不能发动代表")
    pick(lambda r: r["kind"] == "继承固有", "继承固有代表")
    pick(lambda r: r["kind"].startswith("进化"), "进化代表")
    pick(lambda r: r["passive"], "常驻绿技代表")
    return picks

# ---------- 主流程 ----------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-suffix", default="",
                    help="输出文件后缀，如 -rerecord-2026-12-22（默认覆盖 results.json/EXHAUSTIVE.md）")
    ap.add_argument("--background", default="",
                    help="背景技能 id 列表（已学/固有，逗号分隔）：参战不计预算，"
                         "基线=仅背景，购买价按前置抵扣增量计")
    ap.add_argument("--actual-prices", default="",
                    help="实际价 id:price,...（从零购入总价含下位前置，用户界面显示价）")
    ap.add_argument("--budget", type=int, default=BUDGET, help="增量购买预算")
    args = ap.parse_args(argv)
    skills, need, ura, course, rcs, param = load_all()
    assert course["distance_m"] == rcs["distance"] == 1600 and rcs["ground"] == GROUND_TYPE
    assert rcs["race_track_id"] == TRACK_ID
    wiz_buff = param["WizLimitBreakBuff"]
    param_target_types = wiz_buff["TargetAbilityTypeArray"]["Array"]

    per_distance, kept_by_dt = {}, {}
    for dt in (1, 2, 3, 4):
        kept, stats, examples = filter_pipeline(skills, need, dt)
        kept_by_dt[dt] = kept
        per_distance[dt] = {"label": DISTANCE_TYPES[dt][0],
                            "representative_distance_m": DISTANCE_TYPES[dt][1],
                            "stats": dict(stats), "excluded_examples": dict(examples),
                            "compatible": len(kept)}
    pool, pool_meta = select_pool(kept_by_dt[DISTANCE_TYPE])
    evolved, evolved_total = evolved_candidates(skills, need, ura, {r["id"] for r in pool})
    pool = pool + evolved
    pool_meta["evolved_specific_compatible_total"] = evolved_total
    pool_meta["evolved_sampled"] = len(evolved)
    pool_meta["inherited_in_pool"] = sum(1 for r in pool if 900000 <= r["id"] < 1000000)

    sys.path.insert(0, ROOT)
    engine_note, simulate = None, None
    try:
        from engine import simulate as _sim
        simulate = _sim
        engine_note = "engine.simulate 配对模拟（内联注入 master-cdn 条件/效果，绕开引擎旧技能库路径）"
    except Exception as e:  # 引擎不可用 → 简化逐帧估算标注
        engine_note = f"引擎不可用({e})，STUB 简化估算"
    if simulate is None:
        raise SystemExit(engine_note)  # 本次引擎可用；不可用时宁可明示不产假结果

    by_id_all = {r["id"]: r for r in skills}
    # 购买层：背景技能 + 实际价 + 进化方向键（同原技多方向互斥）
    bg_ids = list(dict.fromkeys(parse_id_list(args.background)))
    actual_prices = parse_actual_prices(args.actual_prices)
    for r in pool:
        if r.get("_base_skill_id"):
            r["_evolution_key"] = f"base:{r['_base_skill_id']}"
    background, meta = {}, {}
    for bid in bg_ids:
        if bid not in by_id_all:
            raise SystemExit(f"背景技能 id={bid} 不在 skill_data 实物中")
        background[bid] = background_spec(by_id_all[bid], ura)
        brow = by_id_all[bid]
        meta[bid] = {"group_id": brow["group_id"], "rarity": brow["rarity"],
                     "base_skill_id": None, "evolution_key": None,
                     "list_price": need.get(bid)}
    for r in pool:
        meta[r["id"]] = purchase_meta_of(r)
    results, baselines, base_info = evaluate_pool(
        pool, ura, simulate, by_id_all, background=background, meta=meta,
        actual_prices=actual_prices)
    class_summary = annotate_framework(results, {r["id"]: r for r in pool}, by_id_all, ura)
    samples = deep_dive(results)
    beam_best, cands = beam_search(results, budget=args.budget,
                                   background_ids=bg_ids, meta=meta)
    greedy_best = greedy(results, budget=args.budget,
                         background_ids=bg_ids, meta=meta)
    by_id = {r["id"]: r for r in results}
    pool_by_id = {r["id"]: r for r in pool}

    cond_by_id = {r["id"]: [r["precondition"], r["condition"]] for r in results}
    def verify(ids):
        eff = effective_ids(bg_ids, list(ids), meta)
        spec_of = {i: (background[i] if i in background
                       else inline_skill(pool_by_id[i], ura)) for i in eff}
        specs = [spec_of[i] for i in eff]
        deltas, events, stub = paired_eval(simulate, specs, baselines)
        # 消融双口径（借 mioX 思想）：inert 只去效果保留发动（主口径）vs
        # 整技删除（对照）；差值=发动史/前提耦合，整技删除会重复归因。
        ablation = []
        for drop in ids:
            inert_specs = [inert_spec(spec_of[i]) if i == drop else spec_of[i]
                           for i in eff]
            d_inert, _, _ = paired_eval(simulate, inert_specs, baselines)
            removed_specs = [spec_of[i] for i in eff if i != drop]
            d_removed, _, _ = paired_eval(simulate, removed_specs, baselines)
            ablation.append({
                "id": drop, "name": by_id[drop]["name"],
                "inert_marginal_median_s": round(statistics.median(
                    [a - b for a, b in zip(deltas, d_inert)]), 4),
                "removal_marginal_median_s": round(statistics.median(
                    [a - b for a, b in zip(deltas, d_removed)]), 4),
                "dependent_ids": dependent_ids_of(drop, cond_by_id)})
        return {"ids": list(ids), "effective_ids": eff,
                "cost": purchase_cost(list(ids), bg_ids, meta,
                                      actual_prices)["incremental_cost"],
                "ablation": ablation,
                "names": [by_id[i]["name"] for i in ids],
                "surrogate_delta_s": round(surrogate([by_id[i] for i in ids]), 4),
                "paired_delta_median_s": round(statistics.median(deltas), 4),
                "paired_delta_mean_s": round(statistics.mean(deltas), 4),
                "paired_deltas_s": [round(d, 4) for d in deltas],
                "events_fired": len(events), "stub_hits": sorted(stub)}
    combos = {"beam": verify(beam_best[1]), "greedy": verify(greedy_best[1])}

    verdict_counts = collections.Counter(r["verdict"] for r in results)
    reason_counts = collections.Counter()
    for r in results:
        if "无效" in r["verdict"] or "不能发动" in r["verdict"]:
            for k, v in r["reasons"].items():
                reason_counts[k] += 1  # 按技能数计，不按事件数
    out = {
        "meta": {
            "course": {"course_id": COURSE_ID, "title": course["title"],
                       "distance_m": course["distance_m"], "surface": course["surface"],
                       "distance_class": course["distance_class"],
                       "distance_type": DISTANCE_TYPE,
                       "distance_type_label": DISTANCE_TYPES[DISTANCE_TYPE][0],
                       "ground_type": GROUND_TYPE, "track_id": TRACK_ID,
                       "rotation": ROTATION, "segments": course["segments"],
                       "phases": course["phases"]},
            "style": RUNNING_STYLE, "style_label": STYLE_NAME[RUNNING_STYLE],
            "wiz": WIZ, "wiz_coef": wiz_coef(WIZ), "lot_probability": round(lot_probability(WIZ), 4),
            "wiz_boost_pct_sashi_by_phase": [round(wiz_boost_pct(WIZ, 3, p), 2) for p in range(4)],
            "wiz_boost_pct_all_styles_1700": {
                STYLE_NAME[s]: [round(wiz_boost_pct(1700, s, p), 2) for p in range(4)]
                for s in (1, 2, 3, 4)},
            "wiz_buff_types_used": WIZ_BUFF_TYPES,
            "paramdefine_target_ability_types": param_target_types,
            "budget": args.budget, "seeds": SEEDS, "engine": engine_note,
            "purchase": {"background_ids": bg_ids,
                         "actual_prices": {str(k): v for k, v in actual_prices.items()},
                         "note": "背景参战不计预算;cost=增量价(实际价优先,前置抵扣);"
                                 "金白/○◎/进化方向替换不叠加;消融主口径inert只去效果保留发动,"
                                 "整技删除作对照;列表价抵扣为估计,零增量须实际价复核"},
            "caliber_version": CALIBER_VERSION,
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "order_rate_mode": "rank_round",
            "seed_registry": {"paired_crn_seeds": SEEDS, "rng": "CRN子流(engine/rng.py)"},
            "engine_sha256": {"engine/sim.py": _sha(os.path.join(ROOT, "engine", "sim.py")),
                              "engine/skills.py": _sha(os.path.join(ROOT, "engine", "skills.py"))},
            "rerun_note": CALIBER_NOTE,
            "sources": {
                "skill_data": "data/master-cdn/skill_data.json (2255行)",
                "skill_data_sha256": _sha(os.path.join(DATA, "master-cdn", "skill_data.json")),
                "need_point": "data/master-cdn/single_mode_skill_need_point.json",
                "courses": "data/courses.json (140赛道)",
                "paramdefine": "data/race-paramdefine.json WizLimitBreakBuff",
                "names": "data/ura/skill_data.json (仅名称,旧表)",
                "wiz_image": "workspace/user/files/1001114526_44_kk2y.jpg (系数表复核)",
            },
        },
        "filter_by_distance_type": {str(k): v for k, v in per_distance.items()},
        "pool": {"size": len(pool), **pool_meta,
                 "rarity_counts": dict(collections.Counter(r["rarity"] for r in pool)),
                 "scope": "同group去重保留最高稀有度 + 相容分支含 running_style==3/distance_type==2/"
                          "ground_type==1/track_id==10006 专项条件；通用技不在本池"},
        "baseline_times_s": {str(k): v for k, v in baselines.items()},
        "verdict_counts": dict(verdict_counts),
        "invalid_reason_counts_by_skill": dict(reason_counts),
        "skills": results,
        "combos": combos, "class_summary": class_summary, "deep_dive_samples": samples,
    }
    out["meta"]["results_file"] = f"results{args.out_suffix}.json"
    with open(os.path.join(OUT_DIR, f"results{args.out_suffix}.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    write_md(out, suffix=args.out_suffix)
    print(f"pool={len(pool)} verdicts={dict(verdict_counts)}")
    print("beam", combos["beam"]["cost"], combos["beam"]["paired_delta_median_s"], combos["beam"]["names"])
    print("greedy", combos["greedy"]["cost"], combos["greedy"]["paired_delta_median_s"], combos["greedy"]["names"])
    return out

def write_md(out, suffix=""):
    m, pool = out["meta"], out["pool"]
    L = []
    L.append("# 合法技能池穷举与有效性判定（EXHAUSTIVE）\n")
    L.append(f"目标：{m['course']['title']}（course_id={m['course']['course_id']}，"
             f"距离类={m['course']['distance_type_label']} distance_type={m['course']['distance_type']}，"
             f"地面 ground_type={m['course']['ground_type']} 芝），跑法={m['style_label']}，"
             f"智力={m['wiz']}（系数 {m['wiz_coef']}，差马各阶段增幅% {m['wiz_boost_pct_sashi_by_phase']}，"
             f"发动率期望 {m['lot_probability']}），技能点预算 {m['budget']}。\n")
    L.append(f"> **口径标注**：{m['rerun_note']}\n")
    L.append("## 证据口径\n")
    L.append("- 技能条件/效果/持续/冷却以 `data/master-cdn/skill_data.json` 实物为准；"
             "成本以 `single_mode_skill_need_point.json` 为准；赛道以 `courses.json` 10602 与 "
             "`race_course_set` 对账；增幅 PhaseCoef 与对象类型以 `race-paramdefine.json` "
             f"`WizLimitBreakBuff` 为准（TargetAbilityTypeArray={m['paramdefine_target_ability_types']}，"
             "即目标速度27+加速度22两类，与用户转述“3大类”不一致，以实物为准标注；"
             "若按“默认仅目标速度类”口径，加速度技收益应再除以约1.15~1.20）。")
    L.append("- 智力系数档位用用户表并与图片复核一致；paramdefine `WizCoefArray` 在1900/2000档"
             "与用户表有出入（版本缺口），未混用。技能名取 ura 旧表，无名者标注 id，不编造。")
    L.append("- 社区理论仅作参考并标注 STUB：发动率公式、持续=基础×距离/1000、组合代理叠加。\n")
    L.append("## 四类距离过滤统计（地面=芝、跑法=差、赛场=东京，仅变 distance_type/代表距离）\n")
    L.append("| distance_type | 类别 | 代表距离 | 静态相容 | 主要排除 |")
    L.append("|---|---|---:|---:|---|")
    for dt, v in out["filter_by_distance_type"].items():
        top = sorted(((k, n) for k, n in v["stats"].items() if "相容" not in k),
                     key=lambda x: -x[1])[:4]
        L.append(f"| {dt} | {v['label']} | {v['representative_distance_m']}m | {v['compatible']} | "
                 + "；".join(f"{k} {n}" for k, n in top) + " |")
    L.append(f"\n默认目标为英里类（distance_type=2，东京芝1600）。静态相容候选经同 group 去重"
             f"（{pool['dedup_groups']} 组）后，取含跑法/距离/地面/赛场专项条件者为专项池 "
             f"**{pool['size']} 个**（稀有度分布 {pool['rarity_counts']}）；"
             f"通用技 {pool['generic_excluded_by_scope']} 组不在本池范围，明示不冒充全集。\n")
    L.append("## 有效性判定分布\n")
    for k, v in sorted(out["verdict_counts"].items(), key=lambda x: -x[1]):
        L.append(f"- {k}：{v}")
    L.append("\n无效/不能发动原因分布（按技能数）：")
    for k, v in sorted(out["invalid_reason_counts_by_skill"].items(), key=lambda x: -x[1]):
        L.append(f"- {k}：{v}")
    L.append("\n## 有效技能 Top15（单技能配对模拟，9 seed 中位，期望值含发动率）\n")
    L.append("| id | 技能 | 成本 | 发动场次/9 | 触发位置m | Δ用时中位s | 期望Δs | 判定 |")
    L.append("|---|---|---:|---:|---:|---:|---:|---|")
    for r in out["skills"][:15]:
        L.append(f"| {r['id']} | {r['name']} | {r['cost']} | {r['fired_seeds']} | "
                 f"{r['trigger_pos_median']} | {r['delta_time_median_s']} | "
                 f"{r['expected_delta_s']} | {r['verdict']} |")
    L.append("\n## 无效/不能发动示例（能发动≠有效）\n")
    shown = 0
    for r in out["skills"]:
        if ("无效" in r["verdict"] or "不能发动" in r["verdict"]) and shown < 15:
            L.append(f"- {r['id']} {r['name']}（成本{r['cost']}，发动{r['fired_seeds']}/9，"
                     f"Δ={r['delta_time_median_s']}s）：{r['verdict']}；"
                     f"原因 {list(r['reasons'])}；条件 `{r['condition']}`")
            shown += 1
    L.append("\n## 组合搜索（预算1500，代理目标束搜索/贪心 + 引擎配对复核）\n")
    for name, c in out["combos"].items():
        L.append(f"- **{name}**：成本 {c['cost']}，代理Δ {c['surrogate_delta_s']}s，"
                 f"引擎配对Δ中位 {c['paired_delta_median_s']}s（各seed {c['paired_deltas_s']}）；"
                 f"技能：{'、'.join(c['names'])}")
    L.append("\n## 继承固有与进化固有\n")
    L.append(f"- 池内继承固有 {pool.get('inherited_in_pool')} 个（9xxxxx，成本统一200，"
             f"原固有配对/持续与效果折扣见 results{suffix}.json 各技能 inherited_from；"
             "全表核对：300/302 原固有有继承版，同条件249/300，持续比中位0.6、效果值比中位0.43）。")
    L.append(f"- 进化技（rarity=6）专项相容共 {pool.get('evolved_specific_compatible_total')} 个，"
             f"抽样纳入 {pool.get('evolved_sampled')} 个（优先原技在池/有名/效果量大）；"
             "进化条件表 skill_upgrade_condition/description 实物存在（647个进化技能登记），"
             "但 upgrade_type/timing_type 语义无代码证据，标注推断；成本无 need_point 记录，"
             "用原技成本或推断200并逐项标注 cost_source。")
    L.append("\n## 按类归纳（同类条件/效果通用规则）\n")
    for cls, v in out.get("class_summary", {}).items():
        L.append(f"- **{cls}** ×{v['count']}：判定分布 {v['verdicts']}")
    L.append("\n## 抽样深度解析（四问：哪里触发/为何可触发/代码判定/同类通用）\n")
    for d in out.get("deep_dive_samples", []):
        L.append(f"### [{d['sample_role']}] {d['id']} {d['name']}（{d['kind']}，{d['class']}，成本{d['cost']}）")
        L.append(f"- 条件：precondition=`{d['precondition']}` condition=`{d['condition']}`；效果 {d['effects']}；判定 {d['verdict']}")
        L.append(f"- 哪里触发：{d['where']}")
        for ch in d["why_chain"]:
            L.append(f"- 为何可触发（{ch['expr']}分支 `{ch['branch']}`）：{'；'.join(ch['terms'])}")
        L.append(f"- 代码判定：{d['code_logic']}")
        L.append(f"- 同类通用：{d['generalization']}")
        if d.get("inherited_from"):
            L.append(f"- 继承折扣实物：{d['inherited_from']}")
    L.append("\n## 方法与 STUB\n")
    L.append("- 单技能评估：9人场（逃1先3差3追2）同 seed 配对，焦点差马智力1700，"
             "技能以 master-cdn 条件/效果内联注入引擎（绕开引擎旧技能库路径），force 关抽签、"
             "期望值乘发动率；判定分能发动/效果生效/产生收益三层。")
    L.append("- STUB：track_id/slope/rotation/up_slope_random(_later_half) 均引擎原生求值"
             "（condkeys-v2，exhaustive 不再翻译）；多分支只注入一支；"
             "封堵/位置意识/冲刺规划为引擎简化模型，Δ用时为模型内相对量，非真实胜率；"
             "组合代理叠加含窗口重叠0.7折扣，终局以引擎配对复核为准；"
             "妨害类与通用技不在本池；名称缺失者仅标 id。")
    L.append("- 复现：`python3 exhaustive/exhaustive.py --out-suffix " + (suffix or "") + "`；"
             "自测 `python3 exhaustive/test_exhaustive.py`。明细见 results" + suffix + ".json。")
    with open(os.path.join(OUT_DIR, f"EXHAUSTIVE{suffix}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

if __name__ == "__main__":
    main()
