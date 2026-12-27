"""取位 / CompeteBeforeSpurt（事件 type8），独立候选实验。

证据分层（候选不写成定版）：
- [实物] paramdefine CompeteBeforeSpurt 组：赛段 11–15、检查间隔 2s、
  冷却 1s、持续 2s、各跑法系数表、力量/根性增幅项、体力消耗表。
- [验证] 日服 1000 场 31,924 条 type8：start_ratio 全落 0.4167–0.625
  （第 11–15 赛段）；持续距离中位 42.93m，按中盘约 21 m/s 折约 2.0s，
  与 ActiveSec 2s 一致；每匹中位 3 次、最多 10 次。
- [候选] 触发概率形式、体力门形式、体力消耗口径：服务端公式未读到，
  本模块按常数名字面含义搭最小形式，只用于消融对照，不作定版。

- [1000 场校验 2026-12-27] 以下旧候选均被真实数据否定，仅保留作消融对照：
  真实 StaminaKeep active 硬抑制 type8（904 行首次触发 0）；无 SK 的 far 组
  首次 84.65%（不是 0.15）；旧 hp_gate 9000/9000 全过；near-only 首次 18.0%。
  不要把本模块参数当定版。详见 docs/COMPETE-LEAD-1000-20261227.md。

未接入（语义未证实，不猜）：DistanceFromTopPerCoef /
DistanceFromTopPerExponent / NearDistancePerExponent /
MinorBonusNearDistance / MinorBonusPerThreshold /
MinorBonusRunningStyleCoefArray / ConsumeStaminaValueRateAddend。
开关默认关闭，只在实验求解器接入。
2026-12-27 移植入 main 实验求解器（默认关）作 StaminaKeep 交互
消融对照组；公式仍为已被证伪的旧候选，不作定版。新增 suppressed
入参：StaminaKeep active 时不启动（观测互斥，见 stamina_keep.py）。
"""
from .constants import EPS, PERCENT, PER_MILLE, STAT_MIN, STYLE_NIGE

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


def condition_met(params, horse, horses):
    """距领头马超跑法阈值，或前后近马数 > 0 [候选口径]。"""
    near, same = near_counts(params, horse, horses)
    gap = gap_to_top(horse, horses)
    return (gap > far_from_top_threshold(params, horse) or near > 0), \
        near, same, gap


def stamina_keep_ok(params, horse, rng, tick):
    """保体力门：剩余体力百分比低于 30% × (智力/1000)^0.03 × 随机(1.035–1.04) 就不发动。"""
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
    threshold = notice * scale * roll
    if horse.hp_max <= 0:
        return True
    return horse.hp / horse.hp_max * PERCENT >= threshold


def activation_probability(params, near, same):
    """[候选] 每次检查的发动概率 = CoefOfNearCharaNumCoef / 1000 = 0.15。

    近马数（near / same）只随事件记录、不参与概率：按字面把 150 当
    「每多一匹近马加 15%」时，9 匹密集模拟里每匹发动 6 次，远高于
    真实 4.03 次/匹（1000 场 31,924 条 / 7,919 匹），故本版不用近马加权。
    """
    return min(1.0, params.num(
        f"{GROUP}.CompeteBeforeSpurtCoefOfNearCharaNumCoef") / PER_MILLE)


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


def update(params, horse, horses, distance_m, section, time_s, tick, rng,
           events, suppressed=False):
    """每 tick 更新一匹：到点检查 → 条件 → 保体力门 → 概率 → 发动。
    suppressed=True（StaminaKeep active）时到点检查照常推进网格，
    但不启动。"""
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
    met, near, same, gap = condition_met(params, horse, horses)
    if not met:
        return
    if not stamina_keep_ok(params, horse, rng, tick):
        return
    probability = activation_probability(params, near, same)
    if rng.random(horse.index, "compete_bs_roll", tick) >= probability:
        return
    active_sec = params.num(f"{GROUP}.CompeteBeforeSpurtActiveSec")
    bonus = speed_bonus(params, horse)
    cost = params.num(f"{GROUP}.CompeteBeforeSpurtConsumeStaminaValue") \
        * distance_coef(params, distance_m) \
        * style_coef(params, "CompeteBeforeSpurtConsumeStaminaRunningStyleCoefArray",
                     horse) * active_sec
    horse.compete_bs_active = True
    horse.compete_bs_until_s = time_s + active_sec
    horse.compete_bs_next_check_s = time_s + active_sec + params.num(
        f"{GROUP}.CompeteBeforeSpurtCoolDownSec")
    horse.compete_bs_count += 1
    horse.compete_bs_bonus = bonus
    horse.hp = max(0.0, horse.hp - cost)
    events.append({
        "type": "compete_before_spurt", "horse": horse.index,
        "time_s": time_s, "pos_m": horse.pos_m, "section": section,
        "bonus": bonus, "hp_cost": cost, "probability": probability,
        "near_count": near, "same_style_near_count": same,
        "gap_to_top_m": gap, "formula_status": "candidate_unverified_server_formula",
    })


def target_speed_bonus(horse):
    return horse.compete_bs_bonus if horse.compete_bs_active else 0.0
