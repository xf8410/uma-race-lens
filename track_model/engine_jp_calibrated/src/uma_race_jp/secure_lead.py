"""领先确保 / SecureLead（事件 type10），新方向候选实验。

证据分层（候选不写成定版，开关默认关，只在实验求解器接入；
secure_lead_formula 开关切换新旧公式）：
- [实物] paramdefine SecureLead 组：赛段 11–15、检查间隔 2s、冷却 1s、
  持续 2s、PerCoef 20、跑法×对手跑法安全领先距离表（追行全 0）、
  根性增幅项、体力消耗表。
- [验证] 日服 1000 场 19,713 条 type10：持续 31 tick（中位 2.065s）、
  同马间隔中位 63 tick（31-tick 网格 + 发动后跳一格）；追跑法 0 条；
  StaminaKeep 不抑制 type10（SK 行与非 SK 行首次率几乎相同）；
  旧条件（仅后方、base + 0.0003×(D+1000)）只命中 46.1% 真实事件；
  「前后都算 + 阈值 ×1.5」首次检查分类 acc 0.8031（PPV 0.6274）；
  干净子集 gap<1.5×base 首次约 0.62–0.70、1.6–2.1×base 平滑衰减，
  不是硬阈值阶跃，也不是固定 0.20。
- [候选] 新公式（formula="new"）：31-tick 网格检查；距离量
  r = min_opponent |纵向间距| / base（前后都算、base 为安全领先
  距离表原值，不加 SafetyLeadCoef 项）；发动概率为 r 的分段线性
  连续门（constants.SECURE_LEAD_GATE_POINTS，经验拟合）。
  速度增量沿用旧候选结构；体力消耗2026-12-28全量消融证实为单次
  定额（不乘持续2s，现结构长距离退化+0.204、定额全距离-0.035），
  候选默认开、未定版，事件过发+16%未修。
- [已证伪] formula="old" 保留旧候选（仅后方 base+add、固定 0.20、
  非网格时序）仅供同口径消融对照，禁止升默认。
  详见 docs/COMPETE-LEAD-1000-20261227.md。

未接入（语义未证实，不猜）：PerCoef=20 的确切语义、MinorBonus*、
SafetyLeadCoef/Addend 在新式中的位置（旧式已证伪，新式不用）。
"""
from math import exp

from .constants import (
    COMPETE_LEAD_ACTIVE_TICKS, COMPETE_LEAD_CHECK_TICKS,
    COMPETE_LEAD_COOLDOWN_TICKS, EPS, PERCENT, STAT_MIN,
    STYLE_NIGE, SECURE_LEAD_GATE_POINTS,
    SECURE_LEAD_TRIGGER_P0, SECURE_LEAD_BEHIND_BASE_MULT,
    SECURE_LEAD_BEHIND_COEF_MULT, SECURE_LEAD_BEHIND_OFFSET_M,
    SECURE_LEAD_BEHIND_SIGMOID_WIDTH_M)

GROUP = "SecureLead"


def _style_ex(style, oonige):
    return 1 if (oonige and style == STYLE_NIGE) else 0


def safety_lead_base(params, own_style, own_oonige, opp_style, opp_oonige):
    """本跑法对某对手跑法的安全领先距离表原值（米）；无行或 0 返回 None。"""
    rows = params.get(
        f"{GROUP}.SecureLeadSafetyLeadRunningStyleDistanceArray.Array")
    own_ex = _style_ex(own_style, own_oonige)
    opp_ex = _style_ex(opp_style, opp_oonige)
    for row in rows:
        if int(row["RunningStyle"]) != own_style \
                or int(row["RunningStyleEx"]) != own_ex:
            continue
        for opp in row["OpponentRunningStyleDistanceThresholdArray"]["Array"]:
            if int(opp["RunningStyle"]) == opp_style \
                    and int(opp["RunningStyleEx"]) == opp_ex:
                base = float(opp["Threshold"])
                return base if base > 0 else None
    return None


def safety_lead_threshold_old(params, own_style, own_oonige, opp_style,
                              opp_oonige, distance_m):
    """[已证伪] 旧阈值 base + SafetyLeadCoef × (距离 + SafetyLeadAddend)。"""
    base = safety_lead_base(params, own_style, own_oonige, opp_style,
                            opp_oonige)
    if base is None:
        return None
    return base + params.num(f"{GROUP}.SecureLeadSafetyLeadCoef") * (
        distance_m + params.num(f"{GROUP}.SecureLeadSafetyLeadAddend"))


def min_distance_ratio(params, horse, horses):
    """[候选] min_opponent |间距|/base（前后都算）；无适用对手返回 None。

    返回 (ratio, abs_gap_m, opp_style)。"""
    best = None
    for other in horses:
        if other is horse or other.finished:
            continue
        base = safety_lead_base(params, horse.spec.style, horse.spec.oonige,
                                other.spec.style, other.spec.oonige)
        if base is None:
            continue
        gap = abs(horse.pos_m - other.pos_m)
        ratio = gap / base
        if best is None or ratio < best[0]:
            best = (ratio, gap, other.spec.style)
    return best


def gate_probability(ratio):
    """[候选经验式] r 的分段线性连续概率门。"""
    points = SECURE_LEAD_GATE_POINTS
    if ratio <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if ratio <= x1:
            return y0 + (y1 - y0) * (ratio - x0) / (x1 - x0)
    return points[-1][1]


def trigger_probability_new(params, horse, horses, distance_m):
    """[2026-12-28 新结构候选] 方向非对称的触发概率。

    返回 (probability, abs_gap_m, ratio, opponent_ahead, base_m,
    opp_style)；无任何适用对手返回 None。前方适用对手无论距离均
    取平台概率 p0；仅后方对手时取 sigmoid 衰减的最大者。
    """
    p0 = SECURE_LEAD_TRIGGER_P0
    coef = params.num(f"{GROUP}.SecureLeadSafetyLeadCoef") * (
        distance_m + params.num(f"{GROUP}.SecureLeadSafetyLeadAddend"))
    best_ahead = None
    best_behind = None
    for other in horses:
        if other is horse or other.finished:
            continue
        base = safety_lead_base(params, horse.spec.style, horse.spec.oonige,
                                other.spec.style, other.spec.oonige)
        if base is None:
            continue
        signed_gap = horse.pos_m - other.pos_m  # <0 表示对手在前方
        if signed_gap < 0:
            cand = (abs(signed_gap), abs(signed_gap) / base, base,
                    other.spec.style)
            if best_ahead is None or cand[0] < best_ahead[0]:
                best_ahead = cand
        else:
            threshold = SECURE_LEAD_BEHIND_BASE_MULT * base \
                + SECURE_LEAD_BEHIND_COEF_MULT * coef \
                + SECURE_LEAD_BEHIND_OFFSET_M
            z = (threshold - signed_gap) / SECURE_LEAD_BEHIND_SIGMOID_WIDTH_M
            z = max(-30.0, min(30.0, z))
            probability = p0 / (1.0 + exp(-z))
            cand = (probability, signed_gap, signed_gap / base, base,
                    other.spec.style)
            if best_behind is None or cand[0] > best_behind[0]:
                best_behind = cand
    if best_ahead is not None:
        gap, ratio, base, style = best_ahead
        return p0, gap, ratio, True, base, style
    if best_behind is not None:
        probability, gap, ratio, base, style = best_behind
        return probability, gap, ratio, False, base, style
    return None


def condition_met_old(params, horse, horses, distance_m):
    """[已证伪] 后方对手间距小于旧安全领先距离；返回最小间距或 None。"""
    best = None
    for other in horses:
        if other is horse or other.finished:
            continue
        gap = horse.pos_m - other.pos_m
        if gap <= 0:
            continue
        threshold = safety_lead_threshold_old(
            params, horse.spec.style, horse.spec.oonige,
            other.spec.style, other.spec.oonige, distance_m)
        if threshold is not None and gap < threshold:
            if best is None or gap < best:
                best = gap
    return best


def style_coef(params, array_key, horse):
    rows = params.get(f"{GROUP}.{array_key}.Array")
    want = _style_ex(horse.spec.style, horse.spec.oonige)
    for row in rows:
        if int(row["RunningStyle"]) == horse.spec.style \
                and int(row["RunningStyleEx"]) == want:
            return float(row["Coef"])
    raise KeyError(
        f"paramdefine 缺行: {array_key} style={horse.spec.style} ex={want}")


def distance_coef(params, distance_m):
    rows = params.get(
        f"{GROUP}.SecureLeadConsumeStaminaCourseDistanceCoefArray.Array")
    for row in rows:
        if distance_m < float(row["Threshold"]):
            return float(row["Coef"])
    return 0.0


def speed_bonus(params, horse):
    """[候选结构 = GlobalSim + paramdefine 常数] 目标速度增量。"""
    guts = max(STAT_MIN, horse.stat("guts"))
    return params.num(f"{GROUP}.SecureLeadSpeedUpCoef") * (
        guts / params.num(f"{GROUP}.SecureLeadSpeedUpGutsDivisor")) ** params.num(
            f"{GROUP}.SecureLeadSpeedUpGutsExponent") * style_coef(
                params, "SecureLeadSpeedUpRunningStyleCoefArray", horse)


def _fire(params, horse, horses, distance_m, section, time_s, events,
          probability, trigger_gap, ratio, formula, opponent_ahead=None,
          trigger_base=None):
    bonus = speed_bonus(params, horse)
    # 单次定额：不乘 ActiveSec=2 乘数（2026-12-28 全量1000场消融判定，HP减半）
    cost = params.num(f"{GROUP}.SecureLeadConsumeStaminaValue") \
        * distance_coef(params, distance_m) \
        * style_coef(params, "SecureLeadConsumeStaminaRunningStyleCoefArray",
                     horse)
    horse.secure_lead_active = True
    horse.secure_lead_count += 1
    horse.secure_lead_bonus = bonus
    horse.hp = max(0.0, horse.hp - cost)
    events.append({
        "type": "secure_lead", "horse": horse.index, "time_s": time_s,
        "pos_m": horse.pos_m, "section": section, "bonus": bonus,
        "hp_cost": cost, "probability": probability,
        "gap_to_top_m": max(h.pos_m for h in horses) - horse.pos_m,
        "trigger_gap_m": trigger_gap, "distance_ratio": ratio,
        "opponent_ahead": opponent_ahead,
        "trigger_base_m": trigger_base,
        "stamina_keep_active": horse.stamina_keep_active,
        "formula": formula,
        "formula_status": "candidate_empirical_20261228"
        if formula == "new" else "falsified_old_candidate_ablation_only",
    })


def _update_new(params, horse, horses, distance_m, section, time_s, tick,
                rng, events):
    if horse.secure_lead_active \
            and tick >= horse.secure_lead_active_until_tick:
        horse.secure_lead_active = False
    if not (params.num(f"{GROUP}.SecureLeadStartSection") <= section
            <= params.num(f"{GROUP}.SecureLeadEndSection")):
        return
    if horse.secure_lead_next_check_tick < 0:
        horse.secure_lead_next_check_tick = tick
    if tick < horse.secure_lead_next_check_tick:
        return
    while horse.secure_lead_next_check_tick <= tick:
        horse.secure_lead_next_check_tick += COMPETE_LEAD_CHECK_TICKS
    if tick < horse.secure_lead_cooldown_until_tick:
        return
    # StaminaKeep 不抑制 type10 [验证]，此处不读 stamina_keep_active。
    found = trigger_probability_new(params, horse, horses, distance_m)
    if found is None:
        return
    probability, gap, ratio, ahead, base, _opp_style = found
    if probability <= 0:
        return
    if rng.random(horse.index, "secure_lead_roll", tick) >= probability:
        return
    horse.secure_lead_active_until_tick = tick + COMPETE_LEAD_ACTIVE_TICKS
    horse.secure_lead_cooldown_until_tick = \
        tick + COMPETE_LEAD_ACTIVE_TICKS + COMPETE_LEAD_COOLDOWN_TICKS
    _fire(params, horse, horses, distance_m, section, time_s, events,
          probability, gap, ratio, "new", opponent_ahead=ahead,
          trigger_base=base)


def _update_old(params, horse, horses, distance_m, section, time_s, tick,
                rng, events):
    """[已证伪] 旧候选原样：仅后方、base+add、固定 0.20、非网格时序。"""
    if horse.secure_lead_active and time_s >= horse.secure_lead_until_s - EPS:
        horse.secure_lead_active = False
    if not (params.num(f"{GROUP}.SecureLeadStartSection") <= section
            <= params.num(f"{GROUP}.SecureLeadEndSection")):
        return
    if time_s < horse.secure_lead_next_check_s - EPS:
        return
    horse.secure_lead_next_check_s = time_s + params.num(
        f"{GROUP}.SecureLeadCheckIntervalSec")
    trigger_gap = condition_met_old(params, horse, horses, distance_m)
    if trigger_gap is None:
        return
    probability = min(1.0, params.num(f"{GROUP}.SecureLeadPerCoef") / PERCENT)
    if rng.random(horse.index, "secure_lead_roll", tick) >= probability:
        return
    active_sec = params.num(f"{GROUP}.SecureLeadActiveSec")
    horse.secure_lead_until_s = time_s + active_sec
    horse.secure_lead_next_check_s = time_s + active_sec + params.num(
        f"{GROUP}.SecureLeadCoolDownSec")
    _fire(params, horse, horses, distance_m, section, time_s, events,
          probability, trigger_gap, None, "old")


def update(params, horse, horses, distance_m, section, time_s, tick, rng,
           events, formula="new"):
    """每 tick 更新一匹。formula=new 为新方向候选，old 为已证伪对照。"""
    if formula == "old":
        _update_old(params, horse, horses, distance_m, section, time_s,
                    tick, rng, events)
    else:
        _update_new(params, horse, horses, distance_m, section, time_s,
                    tick, rng, events)


def target_speed_bonus(horse):
    return horse.secure_lead_bonus if horse.secure_lead_active else 0.0
