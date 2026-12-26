"""积蓄脚力 / ReleaseConservePower（事件 type6），实验实现。

台账结构来自 GlobalSim 的 observation-backed ConservePowerState；参数全部
从日服 paramdefine ConservePower 组读取。日服 1000 包中 8637 次释放均能
配到同匹马的 LastSpurt，释放时刻差中位为 0 秒。领头竞争尚未接入 jp-sim，
因此本模块只处理位置保持与焦躁，不伪造 CompeteTop 状态。
"""
import math

from .constants import (
    CONSERVE_CUTOFF_SECTION as CUTOFF_SECTION_LENGTH,
    CONSERVE_GAIN_INTERVAL_S as GAIN_INTERVAL_S,
    CONSERVE_MODE_NORMAL, CONSERVE_MODE_PACE_DOWN, CONSERVE_MODE_RUSHING,
    CONSERVE_POWER_THRESHOLD as POWER_THRESHOLD,
    CONSERVE_SECTION_COUNT as SECTION_COUNT)


def _row_coef(params, group, key, value):
    rows = params.get(f"ConservePower.{group}.Array")
    return float(next(row["Coef"] for row in rows if row[key] == value))


def _release_style_coef(params, style, distance_type):
    rows = params.get(
        "ConservePower.ReleaseConservePowerAccelRunningStyleAndDistanceTypeCoefArray.Array")
    return float(next(row["Coef"] for row in rows
                      if row["RunningStyle"] == style
                      and row["DistanceType"] == distance_type))


def update(params, horse, distance_m, dt):
    """按已完成区间记账；当前状态只影响下一区间与冷却转换。"""
    if horse.conserve_released or horse.conserve_unsupported:
        return
    if horse.spurt_planned and horse.pos_m >= horse.spurt_start_m:
        return
    if horse.conserve_gain_threshold is not None:
        horse.conserve_gain_elapsed += dt

    # GlobalSim 观测口径：第 10/24 赛段终点停止积累。
    accumulating = horse.pos_m < math.floor(
        distance_m / SECTION_COUNT) * CUTOFF_SECTION_LENGTH
    if accumulating:
        power = horse.mech_stat("power")
        if power <= POWER_THRESHOLD or (
                horse.conserve_initial_power is not None
                and horse.conserve_initial_power != power):
            horse.conserve_unsupported = True
            return
        if horse.conserve_initial_power is None:
            horse.conserve_initial_power = power
            horse.conserve_gain_elapsed = 0.0
            horse.conserve_gain_threshold = GAIN_INTERVAL_S

    if not horse.conserve_cutoff_observed:
        while (horse.conserve_gain_threshold is not None
               and horse.conserve_gain_elapsed >= horse.conserve_gain_threshold):
            horse.conserve_gauge += horse.conserve_previous_rate
            horse.conserve_gain_threshold += GAIN_INTERVAL_S

    if horse.temptation and not horse.conserve_was_rushing:
        horse.conserve_gauge *= _row_coef(
            params, "ConservePowerDecreaseCoefArray", "Mode", CONSERVE_MODE_RUSHING)
        horse.conserve_rushing_seen = True
    horse.conserve_was_rushing = horse.temptation

    if not accumulating:
        horse.conserve_cutoff_observed = True
        horse.conserve_gain_threshold = None
        return

    pace_down = horse.pk_mode == "pace_down"
    mode = CONSERVE_MODE_PACE_DOWN if pace_down else CONSERVE_MODE_NORMAL
    style_coef = _row_coef(params, "ConservePowerRunningStyleCoefArray",
                           "RunningStyle", horse.spec.style)
    horse.conserve_previous_rate = _row_coef(
        params, "ConservePowerIncreaseCoefArray", "Mode", mode) * style_coef

    # 与 GlobalSim clean ledger 一致：非通常/放缓的位置保持与焦躁暂停增长。
    blocked = horse.pk_mode not in ("none", "pace_down") or horse.temptation
    if blocked:
        horse.conserve_gain_threshold = None
        horse.conserve_was_blocked = True
    elif horse.conserve_was_blocked:
        horse.conserve_gain_elapsed = 0.0
        horse.conserve_gain_threshold = params.num(
            "ConservePower.ConservePowerDefaultCoolDownTime") + GAIN_INTERVAL_S
        horse.conserve_was_blocked = False


def release(params, horse, distance_m, distance_type, time_s, events):
    """最终冲刺开始当 tick 释放；每匹最多一次，低于时长门不发动。"""
    if horse.conserve_released:
        return
    horse.conserve_released = True
    power = horse.mech_stat("power")
    if horse.conserve_initial_power is None or horse.conserve_unsupported \
            or power <= POWER_THRESHOLD:
        return
    duration = horse.conserve_gauge * math.sqrt(distance_m) * _row_coef(
        params, "ReleaseConservePowerActivityTimeDistanceTypeCoefArray",
        "DistanceType", distance_type) / params.num(
            "ConservePower.ReleaseConservePowerActivityTimeCoef")
    if duration < params.num(
            "ConservePower.ConservePowerReleasableActivityTimeThreshold"):
        return
    activity = 1.0
    if horse.conserve_rushing_seen:
        activity *= _row_coef(
            params, "ConservePowerDecreaseAccelCoefArray", "Mode", CONSERVE_MODE_RUSHING)
    accel = params.num("ConservePower.ReleaseConservePowerAccelCoef") \
        * math.sqrt(max(0.0, power - POWER_THRESHOLD) * params.num(
            "ConservePower.ReleaseConservePowerDeclCoef")) \
        * _release_style_coef(params, horse.spec.style, distance_type) \
        * activity
    horse.conserve_release_count = 1
    horse.conserve_duration_s = duration
    horse.conserve_release_until_s = time_s + duration
    horse.conserve_accel = accel
    events.append({"type": "release_conserve_power", "horse": horse.index,
                   "time_s": time_s, "pos_m": horse.pos_m,
                   "duration_s": duration, "gauge": horse.conserve_gauge,
                   "accel": accel})


def accel_bonus(horse, time_s):
    return horse.conserve_accel \
        if time_s < horse.conserve_release_until_s else 0.0
