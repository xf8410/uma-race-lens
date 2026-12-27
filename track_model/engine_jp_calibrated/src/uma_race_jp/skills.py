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
                        SKILL_VALUE_DIVISOR, TARGET_SELF, TARGET_STYLE_MASK)

_DATA = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data",
                     "master-cdn", "skill_data.json")  # 复用 lens 已有 master 技能表（blob 与 jp-sim 相同）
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


def settle_passive(horse, row, static_ctx, unknown_keys):
    """绿技能开赛结算：首个静态条件成立的分支生效。返回是否结算。"""
    for branch in SKILL_BRANCHES:
        if not any(True for _ in _branch_effects(row, branch)):
            continue
        if not condition_ok(row.get(f"condition_{branch}", ""),
                            static_ctx, unknown_keys):
            continue
        for _, kind, value in _branch_effects(row, branch):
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
        return True
    return False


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
    return None


def prepare_horse(params, horse, course, skills, static_ctx, rng,
                  unknown_keys):
    """开赛准备：绿结算、智力检定预抽、随机区预抽。"""
    horse.skill_prepared = True
    for skill_id in horse.spec.skill_ids:
        row = skills.get(skill_id)
        if row is None:
            continue
        if is_passive(row):
            if settle_passive(horse, row, static_ctx, unknown_keys):
                horse.passive_skill_ids.add(skill_id)
            horse.lot_ok[skill_id] = False  # 被动不进发动判定
            continue
        if row.get("activate_lot"):
            horse.lot_ok[skill_id] = rng.random(
                horse.index, f"skill_lot_{skill_id}", 0) * PERCENT \
                < activation_per(params, horse)
        else:
            horse.lot_ok[skill_id] = True
        for branch in SKILL_BRANCHES:
            for expr in (row.get(f"precondition_{branch}", ""),
                         row.get(f"condition_{branch}", "")):
                for terms in parse_condition(expr):
                    for _, key, op, value in terms:
                        if key in SLOPE_RANDOM_VARS:
                            unknown_keys.add(key)
                        elif key in RANDOM_VARS \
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
                zone_hi if zone_required else None))
        if branches:
            horse.skill_plan.append((skill_id, row, branches))


def _targets(row, branch, slot, horse, horses):
    target_type = row[f"target_type_{branch}_{slot}"]
    if target_type == TARGET_SELF:
        return [horse]
    if target_type == TARGET_STYLE_MASK:  # [验证] 特定跑法全部对手
        mask = row[f"target_value_{branch}_{slot}"]
        return [h for h in horses if h is not horse and not h.finished
                and mask >> (h.spec.style - 1) & 1]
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
                False, False, None, None))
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
                zone_lo, zone_hi in branches:
            if time_s < horse.branch_cooldown_until.get(
                    (skill_id, branch), 0.0):
                continue
            if zone_lo is not None and not zone_lo <= horse.pos_m <= zone_hi:
                continue
            if zones or full_speed or same_skill or _uses_detail(
                    pre_terms, cond_terms):
                local = dict(ctx)
                local["is_activate_other_skill_detail"] = frozenset(
                    horse.fired_branches.get(skill_id, ()))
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
                    _apply(target, kind, applied, duration_s, time_s)
            horse.fired_skill_ids.add(skill_id)
            horse.fired_branches.setdefault(skill_id, set()).add(branch)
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
