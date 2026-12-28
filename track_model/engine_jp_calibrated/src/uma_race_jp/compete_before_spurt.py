"""取位 / CompeteBeforeSpurt（事件 type8），新方向候选实验。

证据分层（候选不写成定版，只在实验求解器接入；
compete_before_spurt_formula 开关切换，现默认 old）：
- [实物] paramdefine CompeteBeforeSpurt 组：赛段 11–15、检查间隔 2s、
  冷却 1s、持续 2s、far 距离阈值表（逃 0 / 先 2.5 / 差 5 / 追 10）、
  力量/根性增幅项、体力消耗表。
- [验证] 日服 1000 场 31,924 条 type8：持续 31 tick（中位 2.065s）；
  同马间隔中位 63 tick，即 31-tick 检查网格上发动后跳过一格
  （持续 31 + 冷却 15 tick 覆盖下一格）；首次检查（进入 11 段）
  StaminaKeep 已启动 904 行触发率 0.0%，无 SK 且 far 成立 7080 行
  84.65%，near-only 1016 行 18.01% 且 near=0 时严格 0。
- [候选] 新公式（formula="new"）：31-tick 网格检查；
  horse.stamina_keep_active 为真时硬抑制（SK 状态由 SK 机制模块或
  消融 oracle 区间写入，本模块不判定 SK 触发）；far 分支每次检查
  概率取首次检查率 0.8465（经验外推，非官方常数、非每 tick 概率）；
  near-only 分支按近马数经验分档。速度增量与体力消耗沿用旧候选
  结构（GlobalSim + paramdefine 常数），未被 1000 场证伪也未定版。
- [已证伪] formula="old" 保留旧候选（固定 0.15 + 30% 百分比体力门 +
  2s/3s 非网格时序）仅供同口径消融对照，禁止升默认。
  详见 docs/COMPETE-LEAD-1000-20261227.md。

未接入（语义未证实，不猜）：DistanceFromTopPerCoef /
DistanceFromTopPerExponent / NearDistancePerExponent /
SameRunnnigStyleCoefOfNearCharaNumCoef / MinorBonus* /
ConsumeStaminaValueRateAddend；hp/remaining 阈值带与 SK 共线，
只在事件里记录 hp_ratio，不单独入式。
"""
from .constants import (COMPETE_BS_FAR_PROBABILITY,
                        COMPETE_BS_NEAR_PROBABILITY,
                        COMPETE_LEAD_ACTIVE_TICKS,
                        COMPETE_LEAD_CHECK_TICKS,
                        COMPETE_LEAD_COOLDOWN_TICKS, EPS, PERCENT,
                        PER_MILLE, STAT_MIN, STYLE_NIGE, TICK_SECONDS)

GROUP = "CompeteBeforeSpurt"


def _style_ex(style, oonige):
    """RunningStyleEx：1 = 大逃（仅逃跑法的 Ex 变体）。"""
    return 1 if (oonige and style == STYLE_NIGE) else 0


def _style_row(params, array_key, style, oonige):
    rows = params.get(f"{GROUP}.{array_key}.Array")
    want = _style_ex(style, oonige)
    for row in rows:
        if int(row["RunningStyle"]) == style \
                and int(row["RunningStyleEx"]) == want:
            return row
    raise KeyError(
        f"paramdefine 缺行: {array_key} style={style} ex={want}")


def far_from_top_threshold(params, horse):
    """距领头马多远才算「远离领头」（跑法分档，逃 0 / 先 2.5 / 差 5 / 追 10）。"""
    return float(_style_row(
        params, "CompeteBeforeSpurtDistanceFarFromTopThresholdArray",
        horse.spec.style, horse.spec.oonige)["Threshold"])


def style_coef(params, array_key, horse):
    return float(_style_row(params, array_key, horse.spec.style,
                            horse.spec.oonige)["Coef"])


def distance_coef(params, distance_m):
    """首个 distance_m < Threshold 的距离档位系数。"""
    rows = params.get(
        f"{GROUP}.CompeteBeforeSpurtConsumeStaminaCourseDistanceCoefArray.Array")
    for row in rows:
        if distance_m < float(row["Threshold"]):
            return float(row["Coef"])
    return 0.0


def near_counts(params, horse, horses):
    """前 NearDistanceForward / 后 NearDistanceBackward 米内的马数（纵向口径）。"""
    fwd = params.num(f"{GROUP}.CompeteBeforeSpurtNearDistanceForward")
    bwd = params.num(f"{GROUP}.CompeteBeforeSpurtNearDistanceBackward")
    near = 0
    same = 0
    for other in horses:
        if other is horse or other.finished:
            continue
        delta = other.pos_m - horse.pos_m
        if -bwd <= delta <= fwd:
            near += 1
            if other.spec.style == horse.spec.style:
                same += 1
    return near, same


def gap_to_top(horse, horses):
    top = max(h.pos_m for h in horses)
    return top - horse.pos_m


def condition_met(params, horse, horses, distance_m=None):
    """far/near判定；长距离far=0仅为单点实验候选，非官方公式。"""
    near, same = near_counts(params, horse, horses)
    gap = gap_to_top(horse, horses)
    threshold = far_from_top_threshold(params, horse)
    if distance_m is not None and distance_m > 2400.0:
        threshold = 0.0
    return gap > threshold, near, same, gap


def activation_probability(far, near):
    """[候选经验式] far 分支 0.8465；near-only 按近马数分档，near=0 为 0。"""
    if far:
        return COMPETE_BS_FAR_PROBABILITY
    index = min(near, len(COMPETE_BS_NEAR_PROBABILITY) - 1)
    return COMPETE_BS_NEAR_PROBABILITY[index]


def speed_bonus(params, horse):
    """[候选结构 = GlobalSim + paramdefine 常数] 目标速度增量。"""
    power = max(STAT_MIN, horse.stat("power"))
    guts = max(STAT_MIN, horse.stat("guts"))
    pow_term = (power / params.num(
        f"{GROUP}.CompeteBeforeSpurtSpeedUpPowDivisor")) ** params.num(
        f"{GROUP}.CompeteBeforeSpurtSpeedUpPowExponent") * params.num(
        f"{GROUP}.CompeteBeforeSpurtSpeedUpPowCoef")
    guts_term = (guts / params.num(
        f"{GROUP}.CompeteBeforeSpurtSpeedUpGutsDivisor")) ** params.num(
        f"{GROUP}.CompeteBeforeSpurtSpeedUpGutsExponent")
    return params.num(f"{GROUP}.CompeteBeforeSpurtSpeedUpCoef") \
        * (pow_term + guts_term) \
        * style_coef(params, "CompeteBeforeSpurtSpeedUpRunningStyleCoefArray",
                     horse)


def _fire(params, horse, distance_m, section, time_s, events, probability,
          near, same, gap, branch, formula):
    active_sec = params.num(f"{GROUP}.CompeteBeforeSpurtActiveSec")
    bonus = speed_bonus(params, horse)
    cost = params.num(f"{GROUP}.CompeteBeforeSpurtConsumeStaminaValue") \
        * distance_coef(params, distance_m) \
        * style_coef(params,
                     "CompeteBeforeSpurtConsumeStaminaRunningStyleCoefArray",
                     horse) * active_sec
    horse.compete_bs_active = True
    horse.compete_bs_count += 1
    horse.compete_bs_bonus = bonus
    horse.hp = max(0.0, horse.hp - cost)
    remaining_m = max(EPS, distance_m - horse.pos_m)
    events.append({
        "type": "compete_before_spurt", "horse": horse.index,
        "time_s": time_s, "pos_m": horse.pos_m, "section": section,
        "bonus": bonus, "hp_cost": cost, "probability": probability,
        "branch": branch, "near_count": near,
        "same_style_near_count": same, "gap_to_top_m": gap,
        "hp_ratio": horse.hp / remaining_m,
        "stamina_keep_active": horse.stamina_keep_active,
        "formula": formula,
        "formula_status": "candidate_empirical_20261227"
        if formula == "new" else "falsified_old_candidate_ablation_only",
    })


def _update_new(params, horse, horses, distance_m, section, time_s, tick,
                rng, events, suppressed=False):
    if horse.compete_bs_active \
            and tick >= horse.compete_bs_active_until_tick:
        horse.compete_bs_active = False
    if not (params.num(f"{GROUP}.CompeteBeforeSpurtStartSection") <= section
            <= params.num(f"{GROUP}.CompeteBeforeSpurtEndSection")):
        return
    if horse.compete_bs_next_check_tick < 0:
        # 首次检查锚定进入 11 段的 tick，与 SK 31-tick 网格同锚。
        horse.compete_bs_next_check_tick = tick
    if tick < horse.compete_bs_next_check_tick:
        return
    while horse.compete_bs_next_check_tick <= tick:
        horse.compete_bs_next_check_tick += COMPETE_LEAD_CHECK_TICKS
    if tick < horse.compete_bs_cooldown_until_tick:
        return  # 网格点落在持续+冷却内，跳过（真实间隔中位 63 tick）
    if suppressed or horse.stamina_keep_active:
        horse.compete_bs_sk_suppressed_checks += 1
        return  # [验证] SK active 硬抑制，首次触发 0/904
    far, near, same, gap = condition_met(params, horse, horses, distance_m)
    probability = activation_probability(far, near)
    if probability <= 0:
        return
    if rng.random(horse.index, "compete_bs_roll", tick) >= probability:
        return
    horse.compete_bs_active_until_tick = tick + COMPETE_LEAD_ACTIVE_TICKS
    horse.compete_bs_cooldown_until_tick = \
        tick + COMPETE_LEAD_ACTIVE_TICKS + COMPETE_LEAD_COOLDOWN_TICKS
    _fire(params, horse, distance_m, section, time_s, events, probability,
          near, same, gap, "far" if far else "near", "new")


def _stamina_keep_ok_old(params, horse, rng, tick):
    """[已证伪] 旧 30% 百分比门：1000 场 9000/9000 全过，仅消融对照。"""
    notice = params.num(
        f"{GROUP}.CompeteBeforeSpurtStaminaKeepCheckNoticePerCoef")
    wisdom = max(STAT_MIN, horse.stat("wisdom"))
    scale = (wisdom / params.num(
        f"{GROUP}.CompeteBeforeSpurtStaminaKeepWizDivisor")) ** params.num(
        f"{GROUP}.CompeteBeforeSpurtStaminaKeepWizExponent")
    roll = rng.uniform(
        horse.index, "compete_bs_stamina_keep", tick,
        params.num(f"{GROUP}.CompeteBeforeSpurtStaminaKeepRandomRangeMin"),
        params.num(f"{GROUP}.CompeteBeforeSpurtStaminaKeepRandomRangeMax"))
    if horse.hp_max <= 0:
        return True
    return horse.hp / horse.hp_max * PERCENT >= notice * scale * roll


def _update_old(params, horse, horses, distance_m, section, time_s, tick,
                rng, events, suppressed=False):
    """[已证伪] 旧候选原样：固定概率 + 百分比门 + 非网格时序。
    suppressed=True（StaminaKeep active）时到点检查照常推进，
    但不启动（与现默认 main 行为逐字一致）。"""
    if horse.compete_bs_active and time_s >= horse.compete_bs_until_s - EPS:
        horse.compete_bs_active = False
    if not (params.num(f"{GROUP}.CompeteBeforeSpurtStartSection") <= section
            <= params.num(f"{GROUP}.CompeteBeforeSpurtEndSection")):
        return
    if time_s < horse.compete_bs_next_check_s - EPS:
        return
    horse.compete_bs_next_check_s = time_s + params.num(
        f"{GROUP}.CompeteBeforeSpurtCheckIntervalSec")
    if suppressed:
        return
    far, near, same, gap = condition_met(params, horse, horses)
    if not far and near <= 0:
        return
    if not _stamina_keep_ok_old(params, horse, rng, tick):
        return
    probability = min(1.0, params.num(
        f"{GROUP}.CompeteBeforeSpurtCoefOfNearCharaNumCoef") / PER_MILLE)
    if rng.random(horse.index, "compete_bs_roll", tick) >= probability:
        return
    active_sec = params.num(f"{GROUP}.CompeteBeforeSpurtActiveSec")
    horse.compete_bs_until_s = time_s + active_sec
    horse.compete_bs_next_check_s = time_s + active_sec + params.num(
        f"{GROUP}.CompeteBeforeSpurtCoolDownSec")
    _fire(params, horse, distance_m, section, time_s, events, probability,
          near, same, gap, "old", "old")


def update(params, horse, horses, distance_m, section, time_s, tick, rng,
           events, formula="new", suppressed=False):
    """每 tick 更新一匹。formula=new 为新方向候选（读
    horse.stamina_keep_active 硬抑制，suppressed 入参同义或入）；
    old 为现默认已证伪对照，suppressed 语义与 main 一致。"""
    if formula == "old":
        _update_old(params, horse, horses, distance_m, section, time_s,
                    tick, rng, events, suppressed=suppressed)
    else:
        _update_new(params, horse, horses, distance_m, section, time_s,
                    tick, rng, events, suppressed=suppressed)


def target_speed_bonus(horse):
    return horse.compete_bs_bonus if horse.compete_bs_active else 0.0


# 持续秒数（tick 口径）供测试与报告引用
ACTIVE_SECONDS = COMPETE_LEAD_ACTIVE_TICKS * TICK_SECONDS
