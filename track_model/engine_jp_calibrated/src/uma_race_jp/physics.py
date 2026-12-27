"""物理层：基准速度/目标速度/加减速/体力。对照 GlobalSim retail_physics。
公式来源：paramdefine 参数 + 社区公式（候选），数值全部经 Params 注入。"""
import math

from .constants import (APTITUDE_ACCEL, APTITUDE_DIST_ACCEL,
                        APTITUDE_SPEED, PERCENT, PHASE_KEYS,
                        PHASE_END, PHASE_END_END, PHASE_MIDDLE,
                        PHASE_MIDDLE_END, PHASE_START_END, STAT_MIN, STYLE_NIGE,
                        STYLE_OIKOMI, STYLE_SASHI, STYLE_SENKO)


def phase_of(frac):
    if frac < PHASE_START_END:
        return 0
    if frac < PHASE_MIDDLE_END:
        return 1
    if frac < PHASE_END_END:
        return PHASE_END
    return PHASE_END + 1


def base_speed(params, distance_m):
    return (params.num("raceBaseSpeedBaseSpeed")
            - (distance_m - params.num("raceBaseSpeedBaseDistance"))
            / params.num("raceBaseSpeedDistanceRate"))


def _style_row(params, group, horse):
    if group == "BasetTargetSpeed":
        key = "PhaseBaseTargetSpeedPerExArray" if horse.spec.oonige \
            else "PhaseBaseTargetSpeedPerArray"
    else:
        key = "PhaseAccelCoefExArray" if horse.spec.oonige \
            else "PhaseAccelCoefArray"
    index = 0 if horse.spec.oonige else horse.spec.style - 1
    return params.get(f"{group}.{key}.Array.{index}")


def style_speed_coef(params, horse, phase):
    row = _style_row(params, "BasetTargetSpeed", horse)
    return row[PHASE_KEYS[phase]] / PERCENT


def style_accel_coef(params, horse, phase):
    row = _style_row(params, "Speed", horse)
    return row[PHASE_KEYS[phase]]


def speed_stat_bonus(params, horse):
    """速度属性对终盘目标速度的加成。"""
    return (math.sqrt(params.num("AccelPowCoefSqrt") * horse.stat("speed"))
            * APTITUDE_SPEED[horse.spec.distance_aptitude]
            * params.num("addSpeedParamCoef"))


def end_base_target(params, horse, base_ms):
    return base_ms * style_speed_coef(params, horse, PHASE_END) \
        + speed_stat_bonus(params, horse)


def initial_hp(params, horse, distance_m):
    coef_key = {STYLE_NIGE: "HpMaxCoefNige", STYLE_SENKO: "HpMaxCoefSenko",
                STYLE_SASHI: "HpMaxCoefSashi",
                STYLE_OIKOMI: "HpMaxCoefOikomi"}[horse.spec.style]
    if horse.spec.oonige:
        coef_key = "HpMaxCoefOoNige"
    return (params.num("Hp.HpInitialVal1") * horse.stat("stamina")
            * params.num(f"Hp.{coef_key}") + distance_m)


def hp_per_sec(params, horse, velocity_ms, base_ms, phase, *,
               include_transient=True):
    """体力消耗/秒。include_transient=False 用于冲刺规划：
    规划时不带入下坡/焦躁/放缓等临时状态（PR#1 修复口径）。"""
    d = getattr(horse, "_derived", None)
    if d is not None and include_transient:
        gap = velocity_ms - base_ms + d["hp_gap1"]
        rate = d["hp_dec_base"] * gap * gap / d["hp_gap_pow"]
        if horse.temptation:
            rate *= d["hp_tempt"]
        if horse.pk_mode == "pace_down":
            rate *= d["hp_pace_down"]
        if horse.down_slope_mode:
            rate *= d["hp_down_slope"]
        if phase >= PHASE_END:
            rate *= d["hp_guts_factor"]
        return rate * horse.hp_sub_mult
    gap = velocity_ms - base_ms + params.num("Hp.SpeedGapParam1")
    rate = params.num("Hp.HpDecBase") * gap * gap \
        / params.num("Hp.SpeedGapParam1Pow")
    if include_transient:
        if horse.temptation:
            rate *= params.num("Hp.HpDecRateBaseTemptation")
        if horse.pk_mode == "pace_down":
            rate *= params.num("Hp.HpDecRateBasePositionKeepPaseDown")
        if getattr(horse, "down_slope_mode", False):
            rate *= params.num("Hp.HpDecRateMultiplyDownSlopeAccelMode")
    if phase >= PHASE_END:
        rate *= 1.0 + params.num("Hp.HpGutsCoef") / math.sqrt(
            params.num("Hp.HpGutsCoefSqrt") * max(STAT_MIN, horse.stat("guts")))
    return rate * horse.hp_sub_mult


def acceleration(params, horse, phase, upslope=False):
    coef_key = "accelPowCoefUpSlope" if upslope else "accelPowCoef"
    return (params.num(coef_key)
            * math.sqrt(params.num("AccelPowCoefSqrt") * horse.stat("power"))
            * style_accel_coef(params, horse, phase)
            * APTITUDE_DIST_ACCEL[horse.spec.distance_aptitude]
            * APTITUDE_ACCEL[horse.spec.surface_aptitude])


def deceleration(params, horse, phase):
    # 优先级（RaceUtil.CalcDeclPerSec 实读）：阶段基础率，放缓覆盖，
    # 体力耗尽地板最后取 max（放缓中耗尽取 1.2 而非 0.5）
    rate = params.num({0: "declRateStart", 1: "declRateMiddle",
                       PHASE_END: "declRateEnd",
                       PHASE_END + 1: "declRateEnd"}[phase])
    if horse.pk_mode == "pace_down":
        rate = params.num("DeclRatePositionKeepPaseDown")
    if horse.hp <= 0:
        rate = max(rate, params.num("declRateHpZero"))
    return params.num("declBase") * rate


def min_speed(params, horse, base_ms):
    return base_ms * params.num("Speed.MinSpeedRate") + math.sqrt(
        params.num("Speed.MinSpeedGutsCoefSqrt") * horse.stat("guts")) \
        * params.num("Speed.MinSpeedGutsCoef")
