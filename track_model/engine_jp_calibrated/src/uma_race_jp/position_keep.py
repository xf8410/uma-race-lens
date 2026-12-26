"""位置保持（PM）。对照 GlobalSim retail_position_keep。
结构 [验证]：太近放缓、太远加速方向在日服1000包成立；
倍率取 paramdefine 实物，退出细节标候选。"""
import math

from .constants import (PERCENT, STYLE_NIGE, STYLE_OIKOMI,
                        STYLE_SASHI, STYLE_SENKO, WISDOM_LOG_COEF)

_PACE_RANGE_KEYS = {
    STYLE_SENKO: ("PositionKeepPaseUpDownDistanceDiffMinSenko",
        "PositionKeepPaseUpDownDistanceDiffMaxSenko"),
    STYLE_SASHI: ("PositionKeepPaseUpDownDistanceDiffMinSashi",
        "PositionKeepPaseUpDownDistanceDiffMaxSashi"),
    STYLE_OIKOMI: ("PositionKeepPaseUpDownDistanceDiffMinOikomi",
        "PositionKeepPaseUpDownDistanceDiffMaxOikomi"),
}
_LOT_KEYS = {"speed_up": "PositionKeepSpeedUpStartPerVal1",
             "overtake": "PositionKeepOvertakeStartPerVal1",
             "pace": "PositionKeepPaseUpStartPerVal1"}


def wisdom_lot_ok(params, horse, mode, rng, counter):
    """智力检定：成功率 = 基础值 × log10(智力×0.1) %。"""
    base_per = params.num(f"PositionKeep.{_LOT_KEYS[mode]}")
    wiz = horse.stat("wisdom")
    success_per = base_per * math.log10(max(1.0, wiz * WISDOM_LOG_COEF) + 1.0)
    return rng.random(horse.index, f"pk_{mode}", counter) * PERCENT < success_per


def pacemaker(horses):
    """标杆马：最前方逃马；无逃时最前方马（候选口径，待定向验证）。"""
    nige = [h for h in horses if h.spec.style == STYLE_NIGE and not h.finished]
    pool = nige or [h for h in horses if not h.finished]
    return max(pool, key=lambda h: h.pos_m) if pool else None


def update(params, horse, horses, section, distance_m, time_s, rng, tick):
    pk = "PositionKeep."
    if not (params.num(pk + "PositionKeepStartSection") <= section
            <= params.num(pk + "PositionKeepEndSection")):
        horse.pk_mode = "none"
        return
    if time_s < horse.pk_next_check_s:
        return
    horse.pk_next_check_s = time_s + params.num(pk + "PositionKeepCheckIntervalSec")
    marker = pacemaker(horses)
    if marker is None or marker is horse:
        # 逃马自身：被追近时加速拉开（候选）
        horse.pk_mode = "none"
        return
    gap_m = marker.pos_m - horse.pos_m
    dist_coef = 1.0 + (distance_m - params.num(pk + "PositionKeepPaseBaseDistance")) \
        * params.num(pk + "PositionKeepPaseBaseDistanceCoef")
    style = horse.temptation_style if horse.temptation else horse.spec.style
    if style == STYLE_NIGE:
        horse.pk_mode = "none"
        return
    lo_key, hi_key = _PACE_RANGE_KEYS[style]
    lo = params.num(pk + lo_key) * dist_coef
    hi = params.num(pk + hi_key) * dist_coef
    if gap_m < lo:
        mode = "pace_down"
    elif gap_m > hi:
        mode = "pace_up"
    else:
        mode = "none"
    if mode != "none" and not wisdom_lot_ok(params, horse, "pace", rng, tick):
        mode = "none"
    horse.pk_mode = mode


def target_speed_multiplier(params, horse, phase):
    pk = "PositionKeep."
    if horse.pk_mode == "pace_down":
        key = ("PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle"
               if phase == 1 else "PositionKeepPaseDownBaseTargetSpeedMultiply")
        return params.num(pk + key)
    if horse.pk_mode == "pace_up":
        return params.num(pk + "PositionKeepPaseUpBaseTargetSpeedMultiply")
    return 1.0
