"""位置保持（PM）。对照 GlobalSim retail_position_keep。
结构 [验证]：太近放缓、太远加速方向在日服1000包成立；
倍率取 paramdefine 实物，退出细节标候选。

2026-12-28 纵向间距修正实验副本（longitudinal-fix-20261228）：
候选开关经 update(flags=...) 传入，默认全关时与旧默认逐位一致。
2026-12-28 全量1000场消融：SpeedUp+Overtake+pace_down锁存
(continue读法)组合配对-0.0251/命中432、40场间距门全过，升候选
默认开（实验求解器开关默认开，未定版；见 LONGITUDINAL-FIX 报告）。
- speedup: 标杆逃被追近（最近后方马间距<结束距）检定20后×1.04；
  结束距普通4.5/单逃12.5/大逃17.5（paramdefine 实物，触发距=结束距
  为候选读法，未定版）。
- overtake: 非标杆逃与标杆间距<结束距（10/大逃27.5）检定20后×1.05。
- latch_down/latch_up: pace_down/pace_up 锁存分臂。latch_mode="exit"
  为 MaxCoef=0.5 退出读法（pace_down 保持至 gap>lo+0.5带宽，
  pace_up 保持至 gap<hi-0.5带宽，锁存期免检定）；
  latch_mode="continue" 为 ContinueSection=1 读法（触发后锁存至
  section+1，锁存期免检定不看间距）。CoolDownSec=1 小于重判间隔
  2s，在现重判结构下无独立作用，不单独设臂。
"""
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

# 候选开关默认值（全关=旧默认）。求解器逐场传 flags 覆盖；
# FLAGS 仅供消融脚本逐臂设置时作回退。
FLAGS = dict(speedup=False, overtake=False,
             latch_down=False, latch_up=False, latch_mode="exit")
_OFF = dict(FLAGS)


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


def _latched(params, horse, section, flags):
    """continue 读法：当前模式在锁存期内（pk_until_s 存到期 section）。"""
    if flags["latch_mode"] != "continue":
        return False
    if horse.pk_mode == "pace_down" and flags["latch_down"]:
        return section < horse.pk_until_s
    if horse.pk_mode == "pace_up" and flags["latch_up"]:
        return section < horse.pk_until_s
    return False


def _arm_latch(params, horse, mode, section, flags):
    if flags["latch_mode"] != "continue":
        return
    if (mode == "pace_down" and flags["latch_down"]) or \
            (mode == "pace_up" and flags["latch_up"]):
        horse.pk_until_s = section + params.num(
            "PositionKeep.PositionKeepContinueSection")


def update(params, horse, horses, section, distance_m, time_s, rng, tick,
           flags=None):
    if flags is None:
        flags = FLAGS
    # 无逃子集单点盲测：不启用位置保持，非逃最前方马不再充当标杆。
    if not any(h.spec.style == STYLE_NIGE for h in horses):
        horse.pk_mode = "none"
        return
    pk = "PositionKeep."
    if not (params.num(pk + "PositionKeepStartSection") <= section
            <= params.num(pk + "PositionKeepEndSection")):
        horse.pk_mode = "none"
        return
    if time_s < horse.pk_next_check_s:
        return
    horse.pk_next_check_s = time_s + params.num(pk + "PositionKeepCheckIntervalSec")
    if _latched(params, horse, section, flags):
        return
    marker = pacemaker(horses)
    if marker is None:
        horse.pk_mode = "none"
        return
    if marker is horse:
        # 标杆逃 SpeedUp（候选）：被最近后方马追近至结束距内
        if flags["speedup"] and horse.spec.style == STYLE_NIGE:
            behind = [h.pos_m for h in horses
                      if h is not horse and not h.finished]
            if behind:
                gap_behind = horse.pos_m - max(behind)
                n_nige = sum(1 for h in horses
                             if h.spec.style == STYLE_NIGE)
                if horse.spec.oonige:
                    end = params.num(pk + "PositionKeepSpeedUpEndDistanceDiffOonige")
                elif n_nige == 1:
                    end = params.num(pk + "PositionKeepSpeedUpEndDistanceDiffOne")
                else:
                    end = params.num(pk + "PositionKeepSpeedUpEndDistanceDiff")
                if gap_behind < end and wisdom_lot_ok(
                        params, horse, "speed_up", rng, tick):
                    horse.pk_mode = "speed_up"
                    return
        horse.pk_mode = "none"
        return
    gap_m = marker.pos_m - horse.pos_m
    style = horse.temptation_style if horse.temptation else horse.spec.style
    if style == STYLE_NIGE:
        # 非标杆逃 Overtake（候选）：与标杆间距在结束距内
        if flags["overtake"] and horse.spec.style == STYLE_NIGE \
                and not horse.temptation:
            end = params.num(pk + (
                "PositionKeepOvertakeEndDistanceDiffOonige"
                if horse.spec.oonige
                else "PositionKeepOvertakeEndDistanceDiff"))
            if gap_m < end and wisdom_lot_ok(
                    params, horse, "overtake", rng, tick):
                horse.pk_mode = "overtake"
                return
        horse.pk_mode = "none"
        return
    dist_coef = 1.0 + (distance_m - params.num(pk + "PositionKeepPaseBaseDistance")) \
        * params.num(pk + "PositionKeepPaseBaseDistanceCoef")
    lo_key, hi_key = _PACE_RANGE_KEYS[style]
    lo = params.num(pk + lo_key) * dist_coef
    hi = params.num(pk + hi_key) * dist_coef
    # exit 读法锁存：已在模式内且未越退出界，免检定保持
    if flags["latch_mode"] == "exit":
        coef = params.num(pk + "PositionKeepPaseUpDownDistanceDiffMaxCoef")
        if flags["latch_down"] and horse.pk_mode == "pace_down" \
                and gap_m <= lo + coef * (hi - lo):
            return
        if flags["latch_up"] and horse.pk_mode == "pace_up" \
                and gap_m >= hi - coef * (hi - lo):
            return
    if gap_m < lo:
        mode = "pace_down"
    elif gap_m > hi:
        mode = "pace_up"
    else:
        mode = "none"
    if mode != "none" and not wisdom_lot_ok(params, horse, "pace", rng, tick):
        mode = "none"
    horse.pk_mode = mode
    _arm_latch(params, horse, mode, section, flags)


def target_speed_multiplier(params, horse, phase):
    pk = "PositionKeep."
    if horse.pk_mode == "pace_down":
        key = ("PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle"
               if phase == 1 else "PositionKeepPaseDownBaseTargetSpeedMultiply")
        return params.num(pk + key)
    if horse.pk_mode == "pace_up":
        return params.num(pk + "PositionKeepPaseUpBaseTargetSpeedMultiply")
    if horse.pk_mode == "speed_up":
        key = ("PositionKeepSpeedUpBaseTargetSpeedMultiplyOonige"
               if horse.spec.oonige
               else "PositionKeepSpeedUpBaseTargetSpeedMultiply")
        return params.num(pk + key)
    if horse.pk_mode == "overtake":
        key = ("PositionKeepOvertakeBaseTargetSpeedMultiplyOonige"
               if horse.spec.oonige
               else "PositionKeepOvertakeBaseTargetSpeedMultiply")
        return params.num(pk + key)
    return 1.0
