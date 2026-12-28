"""技能层：master skill_data 条件 DSL + 效果结算。
对照 GlobalSim activation_conditions / condition_parser。

口径（旧引擎实读 + 日服1000包对账）：
- 智力检定开赛每技能预抽一次（activate_lot=0 免检），不逐帧重抽；
  逐帧重抽会让发动率趋近 100%（基线 699/场 vs 真实唯一 400/场）。
- 随机发动类条件（phase_random 等）在要求范围内预抽 10m 发动区，
  区内暴露条件值、区外哨兵 -1；坡道随机无坡度数据，登记未知不猜。
- 绿技能（属性类）开赛按静态条件结算首个成立分支，不记发动事件。
- 未知条件键一律判不能发动并登记，绝不猜（证据纪律）。
"""
import json
import os
import re

from .constants import (ABILITY_ACCEL, ABILITY_CURRENT_SPEED,
                        ABILITY_CURRENT_SPEED_NATURAL, ABILITY_EXTRA_ACCEL,
                        ABILITY_HP, ABILITY_LANE_SPEED, ABILITY_OONIGE,
                        ABILITY_START_DELAY, ABILITY_STAT, ABILITY_STAT_ALL,
                        ABILITY_TARGET_SPEED, ABILITY_TEMPTATION_RATE,
                        ABILITY_TEMPTATION_TIME, ABILITY_VISION, PERCENT,
                        HALF, PHASE_BOUNDS, PHASE_LAST_INDEX,
                        QUARTER, RANDOM_ZONE_M, SKILL_BRANCHES,
                        SKILL_COOLDOWN_DEFAULT_RAW, SKILL_COOLDOWN_DIVISOR,
                        SKILL_EFFECT_SLOTS, SKILL_TIME_DIVISOR,
                        SKILL_VALUE_DIVISOR, TARGET_SELF, TARGET_AHEAD, TARGET_BEHIND, TARGET_STYLE_ID)

_DATA = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data",
                     "master-cdn", "skill_data.json")  # lens 适配：复用 track_model/data/master-cdn/skill_data.json
_TERM = re.compile(r"^(!?)([a-z_0-9]+)(>=|<=|==|!=|>|<)(-?\d+(?:\.\d+)?)$")
_PARSE_CACHE = {}

RANDOM_VARS = {
    "phase_random", "phase_firsthalf_random", "phase_laterhalf_random",
    "phase_firstquarter_random", "straight_random", "corner_random",
    "all_corner_random", "phase_corner_random", "phase_straight_random",
    "is_finalcorner_random", "distance_rate_after_random",
    "last_straight_random", "phase_first_half_straight_random",
    "phase_latter_half_straight_random", "run_at_full_speed_random",
}
# 无坡度数据，随机区抽不了：登记未知
SLOPE_RANDOM_VARS = {"down_slope_random", "up_slope_random",
                     "up_slope_random_later_half"}
PASSIVE_TYPES = set(ABILITY_STAT) | {ABILITY_STAT_ALL, ABILITY_OONIGE,
                                     ABILITY_START_DELAY,
                                     ABILITY_TEMPTATION_RATE}
# 绿修复开关集（实验分支，逐项消融用；空集=旧口径复现基准）
GREEN_FIXES_ALL = frozenset({
    "wiz_aptitude_order",   # 遗漏1 智力绿不乘跑法适性
    "lot_green",            # 遗漏3 6个 activate_lot=1 属性技能过检定
    "mixed_green",          # 遗漏4 20个混合技能属性部分赛前结算
    "random_lot",           # 遗漏5 random_lot(_shared) 开赛预抽
    "ground_separate",      # 遗漏6 地面修正与绿分开、mech 不含地面
    "team_course_bonus",    # 遗漏7/8 队伍加成(Base层)/赛道类型加成
    "extra_power",          # 遗漏9 全开力量解放候选式
})
# 候选默认开子集（2026-12-27 逐项归因+贤さ交互对照后定）：
# 正收益 mixed/ground/extra + 722 实读顺序 wiz_aptitude_order；
# lot_green（微负待检定口径核实）/random_lot（覆盖小语义推断）/
# team_course_bonus（数值未入仓默认 0）保持关，不冒充完成。
GREEN_FIXES_CANDIDATE = frozenset({
    "wiz_aptitude_order", "mixed_green", "ground_separate",
    "extra_power",
})
LOT_VARS = ("random_lot", "random_lot_shared")

# 条件键补全开关组（2026-12-27 审计 50 未实装键 + 2 值域已死键）。
# 每组可独立开关消融；空集=旧口径（键缺失登记未知判假、
# change_order_onetime 旧符号）。语义实证组默认开、推断未核实组
# 候选默认关，判定依据见 docs/CONDITION-KEYS-IMPL-20261227.md。
CONDITION_KEY_GROUPS = {
    # 符号修复 [验证] 1000局全量统计，见 constants 注释
    "change_order_sign": ("change_order_onetime",),
    # is_behind_in [候选] lane 差阈值未核实
    "is_behind_in": ("is_behind_in",),
    # 坡道三键：slope 状态 + 上/下坡随机区（官方坡段表已接入）
    "slope_keys": ("slope", "down_slope_random", "up_slope_random",
                   "up_slope_random_later_half"),
    # lastspurt==2 [候选] 余力充足枚举推断未核实
    "lastspurt_full": ("lastspurt",),
    # 他马优势技能 [候选] 效果类型值域实读、持续窗口未核实
    "other_advantage": (
        "is_other_character_activate_advantage_skill",
        "is_popularity_top_character_activate_advantage_skill"),
    # 出闸判定 [候选] 延迟阈值未核实
    "start_flags": ("is_badstart", "is_goodstart"),
    # 计数类：累计超越/发动计数/已用技能/场内存在（语义实读）
    "counters": ("change_order_up_middle", "change_order_up_end_after",
                 "change_order_up_finalcorner_after",
                 "activate_count_end_after",
                 "activate_count_param_skill",
                 "activate_count_all_team",
                 "is_used_skill_id", "is_used_skill_id_with_detail_one",
                 "is_exist_skill_id"),
    # order_rate_*_continue [候选] 持续口径（自起跑未破）未核实
    "order_rate_continue": (
        "order_rate_in20_continue", "order_rate_in40_continue",
        "order_rate_in50_continue", "order_rate_in80_continue",
        "order_rate_out20_continue", "order_rate_out40_continue",
        "order_rate_out50_continue", "order_rate_out70_continue"),
    # 空间/状态直读：furlong/最终直道进入事件/全速/焦躁计数/
    # 同跑法比例（语义实读）
    "spatial_keys": ("furlong", "is_last_straight_onetime",
                     "is_run_at_full_speed", "is_temptation",
                     "temptation_opponent_count_behind",
                     "temptation_opponent_count_infront",
                     "running_style_temptation_opponent_count_nige",
                     "running_style_temptation_opponent_count_senko",
                     "running_style_temptation_opponent_count_sashi",
                     "running_style_temptation_opponent_count_oikomi",
                     "running_style_count_same_rate"),
    # 车道/视野/直道类型 [候选] 阈值与编号推断未核实
    "lane_vision": ("lane_type", "is_move_lane", "visiblehorse",
                    "straight_front_type"),
    # 追赶未超越计时 [候选] 口径未核实
    "overtake_no_up": ("overtake_target_no_order_up_time",),
    # 比赛/赛道元数据：等级/交流重赏/海外/小回り/粉丝/角色存在
    # （数值由调用方/course 实读，默认未知不猜）
    "course_meta": ("grade", "is_dirtgrade", "is_abroad",
                    "is_tight_track", "fan_count",
                    "is_exist_chara_id", "remain_distance_viewer_id"),
}
CONDITION_KEYS_ALL = frozenset(CONDITION_KEY_GROUPS)
# 默认开：语义实证组 + 2026-12-28 全量1000场逐组消融合法升候选
# 默认开五组（is_behind_in/lastspurt_full/other_advantage/
# start_flags/order_rate_continue，语义未定版、候选口径）。
# 候选默认关：lane_vision（is_move_lane方向符号未定）、
# overtake_no_up（全量零效应）。
CONDITION_KEYS_DEFAULT = frozenset({
    "change_order_sign", "slope_keys", "counters", "spatial_keys",
    "course_meta", "is_behind_in", "lastspurt_full",
    "other_advantage", "start_flags", "order_rate_continue",
})


def load_skills(path=None):
    with open(path or _DATA, encoding="utf-8") as fh:
        return {row["id"]: row for row in json.load(fh)}


def parse_condition(condition):
    """解析为 [[(neg,key,op,value),...],...]（外层或、内层与），带缓存。
    解析失败的项记 (False, 原文, None, None)。"""
    if condition in _PARSE_CACHE:
        return _PARSE_CACHE[condition]
    groups = []
    if condition:
        for or_group in condition.split("@"):
            terms = []
            for term in or_group.split("&"):
                match = _TERM.match(term.strip())
                if match:
                    neg, key, op, raw = match.groups()
                    terms.append((bool(neg), key, op, float(raw)))
                else:
                    terms.append((False, term.strip(), None, None))
            groups.append(terms)
    _PARSE_CACHE[condition] = groups
    return groups


def _compare(actual, op, expected):
    if op == ">=":
        return actual >= expected
    if op == "<=":
        return actual <= expected
    if op == "==":
        return actual == expected
    if op == "!=":
        return actual != expected
    if op == ">":
        return actual > expected
    return actual < expected


def condition_ok(condition, ctx, unknown_keys):
    """& 为与、@ 为或、! 为非（master DSL）。ctx 缺键登记未知并判假。"""
    return condition_ok_terms(parse_condition(condition), ctx, unknown_keys)


def condition_ok_terms(groups, ctx, unknown_keys):
    if not groups:
        return True
    for terms in groups:
        ok = True
        for neg, key, op, value in terms:
            if op is None or key not in ctx:
                unknown_keys.add(key)
                ok = False
                break
            actual = ctx[key]
            if isinstance(actual, (set, frozenset)):
                # is_activate_other_skill_detail：本技能已发动分支号集合
                hit = value in actual if op == "==" else \
                    value not in actual if op == "!=" else False
            else:
                hit = _compare(actual, op, value)
            if neg:
                hit = not hit
            if not hit:
                ok = False
                break
        if ok:
            return True
    return False


def activation_per(params, horse):
    """发动率% [实物公式形式] max(下限, Val1 - Val2/基础智力)。"""
    wiz = max(1.0, horse.base_stat("wisdom"))
    return max(params.num("Skill.ActivatePerMin"),
               params.num("Skill.LotActivatePerVal1")
               - params.num("Skill.LotActivatePerVal2") / wiz)


def _branch_effects(row, branch):
    for slot in SKILL_EFFECT_SLOTS:
        kind = row[f"ability_type_{branch}_{slot}"]
        if kind:
            yield slot, kind, row[f"float_ability_value_{branch}_{slot}"] \
                / SKILL_VALUE_DIVISOR


def is_passive(row):
    return all(kind in PASSIVE_TYPES
               for branch in SKILL_BRANCHES
               for _, kind, _ in _branch_effects(row, branch)) \
        and any(True for branch in SKILL_BRANCHES
                for _ in _branch_effects(row, branch))


def _lot_values(row, branch, rolls):
    """random_lot 语义[推断 S-23，lens 范式移植]：==N 为百分比概率门，
    roll∈[0,100)、roll<N 时该 == 项成立；shared 全分支共享一抽、
    random_lot 每分支独立一抽。以通过阈值集合暴露给条件判定。"""
    out = {}
    for var in LOT_VARS:
        thresholds = set()
        for expr in (row.get(f"condition_{branch}", ""),
                     row.get(f"precondition_{branch}", "")):
            for terms in parse_condition(expr):
                for _, key, op, value in terms:
                    if key == var and op == "==":
                        thresholds.add(value)
        if thresholds:
            roll = rolls[(var, branch if var == "random_lot" else 0)]
            out[var] = frozenset(v for v in thresholds if roll < v)
    return out


def settle_passive(horse, row, static_ctx, unknown_keys,
                   passive_only=False, lot_ctx_by_branch=None):
    """绿技能开赛结算：首个静态条件成立的分支生效。返回结算分支号或 0。
    passive_only（遗漏4 混合技能）：只结算被动类效果，主动效果留给
    发动计划；lot_ctx_by_branch（遗漏5）：random_lot 预抽值注入静态 ctx。"""
    for branch in SKILL_BRANCHES:
        effects = list(_branch_effects(row, branch))
        if passive_only:
            effects = [e for e in effects if e[1] in PASSIVE_TYPES]
        if not effects:
            continue
        ctx = static_ctx
        if lot_ctx_by_branch and branch in lot_ctx_by_branch:
            ctx = {**static_ctx, **lot_ctx_by_branch[branch]}
        if not condition_ok(row.get(f"condition_{branch}", ""),
                            ctx, unknown_keys):
            continue
        for _, kind, value in effects:
            if kind in ABILITY_STAT:
                name = ABILITY_STAT[kind]
                horse.stat_bonus[name] = horse.stat_bonus.get(name, 0.0) \
                    + value
            elif kind == ABILITY_STAT_ALL:
                for name in ABILITY_STAT.values():
                    horse.stat_bonus[name] = \
                        horse.stat_bonus.get(name, 0.0) + value
            elif kind == ABILITY_OONIGE:
                horse.spec.oonige = True
            elif kind == ABILITY_START_DELAY:
                horse.start_delay_s *= value
            elif kind == ABILITY_TEMPTATION_RATE:
                horse.temptation_rate_add += value
        return branch
    return 0


def _segments(course, kind):
    return [(seg["from_m"], seg["to_m"], seg["name"])
            for seg in course.segments if kind in seg["name"]]


def _zone(rng, horse, stream, counter, a, b):
    if b - a <= RANDOM_ZONE_M:
        return (a, b)
    start = a + rng.random(horse.index, stream, counter) \
        * (b - a - RANDOM_ZONE_M)
    return (start, start + RANDOM_ZONE_M)


def _draw_zones(var, value, course, rng, horse, stream):
    """按随机变量与条件值抽发动区；抽不了返回 None（登记未知）。"""
    dist = course.distance_m
    corners = _segments(course, "コーナー")
    straights = _segments(course, "直線")

    def pick(segs, counter=0):
        if not segs:
            return None
        seg = segs[min(len(segs) - 1,
                       int(rng.random(horse.index, stream, counter)
                           * len(segs)))]
        return [_zone(rng, horse, stream, counter + 1, seg[0], seg[1])]

    if var.startswith("phase_") and var not in (
            "phase_first_half_straight_random",
            "phase_latter_half_straight_random"):
        phase = int(value) if 0 <= value <= PHASE_LAST_INDEX else 0
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        if "firsthalf" in var:
            b = (a + b) / HALF
        elif "laterhalf" in var:
            a = (a + b) / HALF
        elif "firstquarter" in var:
            b = a + (b - a) / QUARTER
        if "corner" in var:
            segs = [(max(x, a), min(y, b)) for x, y, _ in corners
                    if y > a and x < b]
            return pick(segs)
        if "straight" in var:
            segs = [(max(x, a), min(y, b)) for x, y, _ in straights
                    if y > a and x < b]
            return pick(segs)
        return [_zone(rng, horse, stream, 1, a, b)]
    if var in ("phase_first_half_straight_random",
               "phase_latter_half_straight_random"):
        phase = int(value) if 0 <= value <= PHASE_LAST_INDEX else 0
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        mid = (a + b) / HALF
        lo, hi = (a, mid) if "first" in var else (mid, b)
        segs = [(max(x, lo), min(y, hi)) for x, y, _ in straights
                if y > lo and x < hi]
        return pick(segs)
    if var == "corner_random":
        segs = [(x, y) for x, y, name in corners
                if name.rstrip("0123456789") != name
                and int(name[len("コーナー"):]) == int(value)]
        return [_zone(rng, horse, stream, 1, *segs[-1])] if segs else None
    if var == "all_corner_random":
        return [_zone(rng, horse, stream, i + 1, x, y)
                for i, (x, y, _) in enumerate(corners)] or None
    if var == "straight_random":
        return pick([(x, y) for x, y, _ in straights])
    if var == "is_finalcorner_random":
        if not corners:
            return None
        x, y, _ = max(corners, key=lambda seg: seg[1])
        return [_zone(rng, horse, stream, 1, x, y)]
    if var == "last_straight_random":
        if not straights:
            return None
        x, y, _ = max(straights, key=lambda seg: seg[1])
        return [_zone(rng, horse, stream, 1, x, y)]
    if var == "distance_rate_after_random":
        return [_zone(rng, horse, stream, 1, value / PERCENT * dist, dist)]
    if var in SLOPE_RANDOM_VARS:
        # 官方坡段表 course._slopes (start,end,per)，per 正=上坡、
        # 负=下坡（slope.py 实读）；later_half 只取后半程坡段。
        # 随机区口径与其它 *_random 一致：选一段内抽 10m 区。
        want_up = var.startswith("up_")
        segs = [(a, b) for a, b, per in course._slopes
                if (per > 0) == want_up and per != 0]
        if var == "up_slope_random_later_half":
            half = dist / HALF
            segs = [(max(a, half), b) for a, b in segs if b > half]
        return pick(segs)
    return None


def prepare_horse(params, horse, course, skills, static_ctx, rng,
                  unknown_keys, green_fixes=frozenset(),
                  condition_keys=frozenset()):
    """开赛准备：绿结算、智力检定预抽、随机区预抽。
    green_fixes 逐项开关（见 GREEN_FIXES_ALL）；空集复现旧口径。
    condition_keys 条件键补全开关组（见 CONDITION_KEY_GROUPS）；
    slope_keys 开时坡道随机区按官方坡段表预抽，关时登记未知。"""
    horse.skill_prepared = True
    horse.green_fixes = frozenset(green_fixes)
    horse.condition_keys = frozenset(condition_keys)
    # activate_count_param_skill [候选口径] 持有属性类技能数
    # （1000局与持有数相容、已发动日志口径基本排除，集合未定版）
    horse.param_skill_count = sum(
        1 for sid in horse.spec.skill_ids
        if sid in skills and is_passive(skills[sid]))
    for skill_id in horse.spec.skill_ids:
        row = skills.get(skill_id)
        if row is None:
            continue
        # 遗漏5：random_lot(_shared) 开赛预抽（shared 一抽、分支独立抽）
        lot_ctx = {}
        if "random_lot" in green_fixes:
            rolls = {}
            for branch in SKILL_BRANCHES:
                for var in LOT_VARS:
                    key = (var, branch if var == "random_lot" else 0)
                    if key not in rolls:
                        rolls[key] = rng.random(
                            horse.index,
                            f"skill_{var}_{skill_id}_{key[1]}", 0) * PERCENT
            for branch in SKILL_BRANCHES:
                values = _lot_values(row, branch, rolls)
                if values:
                    lot_ctx[branch] = values
                    horse.random_lot_values[(skill_id, branch)] = values
        passive = is_passive(row)
        has_passive = any(kind in PASSIVE_TYPES
                          for branch in SKILL_BRANCHES
                          for _, kind, _ in _branch_effects(row, branch))
        mixed = has_passive and not passive
        # 遗漏3：带 activate_lot 的属性/混合技能先过发动率检定再结算，
        # 检定入参 base_stat 不含绿（鸡生蛋排除，顺序无碍）
        lot_gate = None
        if row.get("activate_lot") and (not passive or not mixed) \
                and ("lot_green" in green_fixes or not passive):
            lot_gate = rng.random(
                horse.index, f"skill_lot_{skill_id}", 0) * PERCENT \
                < activation_per(params, horse)
        if passive or (mixed and "mixed_green" in green_fixes):
            if lot_gate is not False:
                settled = settle_passive(
                    horse, row, static_ctx, unknown_keys,
                    passive_only=mixed,
                    lot_ctx_by_branch=lot_ctx or None)
                if settled:
                    horse.passive_skill_ids.add(skill_id)
            if passive:
                horse.lot_ok[skill_id] = False  # 纯被动不进发动判定
                continue
            # 混合技能：属性部分已赛前结算，主动部分继续走发动计划；
            # 检定未过则整技能不发动
            horse.lot_ok[skill_id] = lot_gate is not False
        elif row.get("activate_lot"):
            horse.lot_ok[skill_id] = bool(lot_gate)
        else:
            horse.lot_ok[skill_id] = True
        for branch in SKILL_BRANCHES:
            for expr in (row.get(f"precondition_{branch}", ""),
                         row.get(f"condition_{branch}", "")):
                for terms in parse_condition(expr):
                    for _, key, op, value in terms:
                        if key in SLOPE_RANDOM_VARS \
                                and "slope_keys" not in condition_keys:
                            unknown_keys.add(key)
                        elif (key in RANDOM_VARS
                              or key in SLOPE_RANDOM_VARS) \
                                and key != "run_at_full_speed_random":
                            stream = f"skill_zone_{skill_id}_{branch}_{key}"
                            zones = _draw_zones(key, value, course, rng,
                                                horse, stream)
                            if zones:
                                horse.random_zones.setdefault(
                                    (skill_id, branch), []).append(
                                        (key, value, zones))
                            else:
                                unknown_keys.add(key)
    horse.skill_plan = []
    for skill_id in horse.spec.skill_ids:
        row = skills.get(skill_id)
        if row is None or not horse.lot_ok.get(skill_id, True):
            continue
        branches = []
        for branch in SKILL_BRANCHES:
            effects = list(_branch_effects(row, branch))
            if "mixed_green" in green_fixes \
                    and skill_id in horse.passive_skill_ids:
                # 已赛前结算的分支只留主动效果；其余分支（条件互斥的
                # 备选分支）被动效果一并剔除防双计，动态分支属性
                # 结算形态未知、登记为候选缺口不猜
                effects = [e for e in effects
                           if e[1] not in PASSIVE_TYPES]
            if not effects:
                continue
            cond_groups = parse_condition(
                row.get(f"condition_{branch}", ""))
            zone_list = horse.random_zones.get((skill_id, branch), ())
            zone_required = bool(zone_list) and all(
                any(key in RANDOM_VARS for _, key, _, _ in terms)
                for terms in cond_groups)
            zone_lo = min((a for _, _, zs in zone_list for a, _ in zs),
                          default=None)
            zone_hi = max((b for _, _, zs in zone_list for _, b in zs),
                          default=None)
            branches.append((
                branch,
                parse_condition(row.get(f"precondition_{branch}", "")),
                cond_groups,
                effects,
                horse.random_zones.get((skill_id, branch), ()),
                row[f"float_ability_time_{branch}"] / SKILL_TIME_DIVISOR,
                (row.get(f"float_cooldown_time_{branch}")
                 or SKILL_COOLDOWN_DEFAULT_RAW) / SKILL_COOLDOWN_DIVISOR,
                "run_at_full_speed_random" in (
                    row.get(f"condition_{branch}", "") or ""),
                "same_skill_horse_count" in (
                    row.get(f"condition_{branch}", "") or ""),
                zone_lo if zone_required else None,
                zone_hi if zone_required else None,
                bool(zone_list) or "run_at_full_speed_random" in (
                    row.get(f"condition_{branch}", "") or "")
                or "same_skill_horse_count" in (
                    row.get(f"condition_{branch}", "") or "")
                or (skill_id, branch) in horse.random_lot_values
                or "is_activate_other_skill_detail" in (
                    (row.get(f"condition_{branch}", "") or "")
                    + (row.get(f"precondition_{branch}", "") or ""))
                or "is_used_skill_id" in (
                    (row.get(f"condition_{branch}", "") or "")
                    + (row.get(f"precondition_{branch}", "") or ""))))
        if branches:
            horse.skill_plan.append((skill_id, row, branches))


def _targets(row, branch, slot, horse, horses):
    target_type = row[f"target_type_{branch}_{slot}"]
    if target_type == TARGET_SELF:
        return [horse]
    if target_type == TARGET_STYLE_ID:  # 主表 12 条，跑法值为 1/2/3/4
        style_id = row[f"target_value_{branch}_{slot}"]
        return [h for h in horses if h is not horse and not h.finished
                and h.spec.style == style_id]
    if target_type in (TARGET_AHEAD, TARGET_BEHIND):
        # [实证 2026-12-27 小黑板2266场] 9=前方、10=后方，target_value=
        # 名额上限（18=全部）；候选按纵向距离最近取，队友占名额后免疫
        # （免疫在效果写入处处理），故此处不排除队友。
        limit = row[f"target_value_{branch}_{slot}"]
        if target_type == TARGET_AHEAD:
            cand = [h for h in horses if h is not horse and not h.finished
                    and h.pos_m > horse.pos_m]
            cand.sort(key=lambda h: h.pos_m - horse.pos_m)
        else:
            cand = [h for h in horses if h is not horse and not h.finished
                    and h.pos_m < horse.pos_m]
            cand.sort(key=lambda h: horse.pos_m - h.pos_m)
        return cand[:limit]
    return []  # 其余目标类型未建模，登记缺口不猜


def _apply(horse, kind, value, duration_s, time_s):
    if kind in (ABILITY_TARGET_SPEED, ABILITY_ACCEL, ABILITY_EXTRA_ACCEL,
                ABILITY_VISION, ABILITY_LANE_SPEED):
        horse.active_effects.append(
            {"kind": kind, "value": value, "until_s": time_s + duration_s})
    elif kind in (ABILITY_CURRENT_SPEED, ABILITY_CURRENT_SPEED_NATURAL):
        horse.velocity += value
    elif kind == ABILITY_HP:
        # 符号定方向：正回复、负扣除，比例口径
        horse.hp = max(0.0, horse.hp + value * horse.hp_max)
    elif kind in ABILITY_STAT:
        horse._stats.clear(); horse._mech_stats.clear()
        name = ABILITY_STAT[kind]
        horse.stat_bonus[name] = horse.stat_bonus.get(name, 0.0) + value
    elif kind == ABILITY_STAT_ALL:
        horse._stats.clear(); horse._mech_stats.clear()
        for name in ABILITY_STAT.values():
            horse.stat_bonus[name] = horse.stat_bonus.get(name, 0.0) + value
    elif kind == ABILITY_OONIGE:
        horse.spec.oonige = True
    elif kind == ABILITY_START_DELAY:
        horse.start_delay_s *= value
    elif kind == ABILITY_TEMPTATION_RATE:
        horse.temptation_rate_add += value
    elif kind == ABILITY_TEMPTATION_TIME:
        if horse.temptation:
            horse.temptation_deadline_s += value


def _fallback_plan(horse, skills):
    """未走 prepare_horse 的直调路径（如 tick 回归测试）：
    按同一分支口径建计划，空效果槽分支不进计划、不消费发动。"""
    plan = []
    for skill_id in horse.spec.skill_ids:
        row = skills.get(skill_id)
        if row is None:
            continue
        branches = []
        for branch in SKILL_BRANCHES:
            effects = list(_branch_effects(row, branch))
            if "mixed_green" in horse.green_fixes \
                    and skill_id in horse.passive_skill_ids:
                # 已赛前结算的分支只留主动效果；其余分支（条件互斥的
                # 备选分支）被动效果一并剔除防双计，动态分支属性
                # 结算形态未知、登记为候选缺口不猜
                effects = [e for e in effects
                           if e[1] not in PASSIVE_TYPES]
            if not effects:
                continue
            branches.append((
                branch,
                parse_condition(row.get(f"precondition_{branch}", "")),
                parse_condition(row.get(f"condition_{branch}", "")),
                effects, (),
                row[f"float_ability_time_{branch}"] / SKILL_TIME_DIVISOR,
                (row.get(f"float_cooldown_time_{branch}")
                 or SKILL_COOLDOWN_DEFAULT_RAW) / SKILL_COOLDOWN_DIVISOR,
                False, False, None, None, True))
        if branches:
            plan.append((skill_id, row, branches))
    return plan


def check_and_fire(params, horse, horses, ctx, skills, distance_m, time_s,
                   rng, tick, events, unknown_keys, wiz_limit_break=None):
    """wiz_limit_break=None（默认）完全不走贤さ突破，行为与旧版逐项一致；
    传 dict(mode=raw/base, alignment=floor/ceil) 时按候选口径放大
    固有/进化/金技能的正值 27/22 效果（见 wiz_limit_break 模块）。"""
    plan = horse.skill_plan if horse.skill_prepared \
        else _fallback_plan(horse, skills)
    for skill_id, row, branches in plan:
        for branch, pre_terms, cond_terms, effects, zones, \
                duration_base, cooldown_base, full_speed, same_skill, \
                zone_lo, zone_hi, needs_local in branches:
            if time_s < horse.branch_cooldown_until.get(
                    (skill_id, branch), 0.0):
                continue
            if zone_lo is not None and not zone_lo <= horse.pos_m <= zone_hi:
                continue
            if needs_local:
                local = dict(ctx)
                local.update(
                    horse.random_lot_values.get((skill_id, branch), {}))
                local["is_activate_other_skill_detail"] = frozenset(
                    horse.fired_branches.get(skill_id, ()))
                if "counters" in horse.condition_keys:
                    # is_used_skill_id==N：本马已发动过技能 N（集合
                    # 成员判定）；with_detail_one==N [候选] 已发动
                    # 技能 N 的分支1（detail=分支号推断未核实）
                    local["is_used_skill_id"] = frozenset(
                        horse.fired_skill_ids)
                    local["is_used_skill_id_with_detail_one"] = frozenset(
                        sid for sid, brs in horse.fired_branches.items()
                        if 1 in brs)
            else:
                local = ctx
            if zones or full_speed or same_skill:
                local["same_skill_horse_count"] = sum(
                    1 for h in horses if h is not horse
                    and skill_id in h.spec.skill_ids)
                for var, value, zone_list in zones:
                    local[var] = value if any(
                        a <= horse.pos_m <= b for a, b in zone_list) else -1
                if full_speed:
                    local["run_at_full_speed_random"] = \
                        1 if horse.extra_active else -1
            if pre_terms and (skill_id, branch) not in horse.pre_latched:
                if condition_ok_terms(pre_terms, local, unknown_keys):
                    horse.pre_latched.add((skill_id, branch))
                else:
                    continue
            if not condition_ok_terms(cond_terms, local, unknown_keys):
                continue
            duration_s = duration_base * distance_m \
                / params.num("Skill.AbilityTimeDivideDistance")
            boost = 0.0
            target_types = ()
            if wiz_limit_break is not None:
                from . import wiz_limit_break as _wiz
                tables = _wiz.load_tables(params)
                target_types = tables["target_types"]
                if _wiz.eligible(row, tables):
                    boost = _wiz.boost_pct(
                        params, horse, min(ctx.get("phase", 0),
                                           PHASE_LAST_INDEX), distance_m,
                        mode=wiz_limit_break.get("mode", "raw"),
                        alignment=wiz_limit_break.get("alignment",
                                                      "floor"))
                    if boost > 0 and any(
                            kind in target_types and value > 0
                            for _, kind, value in effects):
                        horse.wiz_limit_break_count += 1
                        horse.wiz_limit_break_boost_total += boost
                        horse.wiz_limit_break_input = _wiz.wiz_input(
                            horse, wiz_limit_break.get("mode", "raw"))
            for slot, kind, value in effects:
                applied = (value * (1.0 + boost)
                           if boost > 0 and value > 0
                           and kind in target_types else value)
                for target in _targets(row, branch, slot, horse, horses):
                    # 队友免疫 [实证 2026-12-27 小黑板38864条红技位图
                    # 同队置位0]：只阻止效果写入，发动/候选/占名额保留。
                    if (row[f"target_type_{branch}_{slot}"] != TARGET_SELF
                            and horse.spec.team_id
                            and target.spec.team_id == horse.spec.team_id):
                        continue
                    _apply(target, kind, applied, duration_s, time_s)
            horse.fired_skill_ids.add(skill_id)
            horse.fired_branches.setdefault(skill_id, set()).add(branch)
            if "other_advantage" in horse.condition_keys:
                # 他马优势技能记录 [候选]：优势效果类型（回复9/
                # 当前速度22/目标速度27/加速31，技能说明实读对应）
                # 发动时记到其余马；持续窗口未核实，现口径为
                # 最近一次类型持续到被下一次覆盖。
                adv = [kind for _, kind, value in effects
                       if kind in (ABILITY_HP, ABILITY_CURRENT_SPEED,
                                   ABILITY_CURRENT_SPEED_NATURAL,
                                   ABILITY_TARGET_SPEED, ABILITY_ACCEL)
                       and value > 0]
                if adv:
                    for other in horses:
                        if other is not horse:
                            other.other_advantage_type = adv[0]
                            other.other_advantage_time_s = time_s
                        # 人气1 含自己 [强候选] 34/35 在 0.1s 内
                        if horse.spec.popularity == 1:
                            other.popularity_top_advantage = True
                            other.popularity_top_time_s = time_s
            horse.branch_cooldown_until[(skill_id, branch)] = time_s \
                + cooldown_base * distance_m \
                / params.num("Skill.CoolDownTimeDivideDistance")
            horse.fired_by_phase[min(ctx.get("phase", 0), PHASE_LAST_INDEX)] += 1
            if any(kind == ABILITY_HP and value > 0
                   for _, kind, value in effects):
                horse.fired_heal_count += 1
            event = {"type": "skill", "horse": horse.spec.name,
                     "skill_id": skill_id, "branch": branch,
                     "time_s": time_s, "pos_m": horse.pos_m}
            if wiz_limit_break is not None:
                event["wiz_boost_pct"] = boost
            events.append(event)
            break


def effect_totals(horse, time_s):
    """返回 (目标速度加成, 加速度加成)，过期效果清除。
    全开专用加速只在全开状态计入（候选口径）。"""
    effects = horse.active_effects
    if not effects:
        return 0.0, 0.0
    effects = [e for e in effects if e["until_s"] > time_s]
    horse.active_effects = effects
    speed = accel = 0.0
    extra = horse.extra_active
    for e in effects:
        kind = e["kind"]
        if kind == ABILITY_TARGET_SPEED:
            speed += e["value"]
        elif kind == ABILITY_ACCEL or (kind == ABILITY_EXTRA_ACCEL and extra):
            accel += e["value"]
    return speed, accel



_DETAIL_CACHE = {}
def _uses_detail(pre_terms, cond_terms):
    key = (id(pre_terms), id(cond_terms))
    hit = _DETAIL_CACHE.get(key)
    if hit is None:
        hit = any(k == "is_activate_other_skill_detail"
                  for groups in (pre_terms, cond_terms)
                  for terms in groups for _, k, _, _ in terms)
        _DETAIL_CACHE[key] = hit
    return hit
