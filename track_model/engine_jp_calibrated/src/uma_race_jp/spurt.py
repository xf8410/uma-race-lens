"""终盘冲刺规划。对照 GlobalSim retail_spurt。
候选速度逐档下探，按估计用时排序，智力决定选中概率；
规划体力不带入临时状态（PR#1 修复口径）。"""
import math

from . import physics
from .constants import EPS, PERCENT, PHASE_END


def max_spurt_speed(params, horse, base_ms):
    end_base = physics.end_base_target(params, horse, base_ms)
    guts_term = (params.num("LastSpurtTargetSpeedGutsCoef1")
                 * horse.stat("guts")) ** params.num("LastSpurtTargetSpeedGutsPow") \
        * params.num("LastSpurtTargetSpeedGutsCoef2")
    speed = (end_base + params.num("lastSpurtBaseTargetSpeedAddCoef") * base_ms) \
        * params.num("baseTargetSpeedCoef") \
        + physics.speed_stat_bonus(params, horse) + guts_term
    return max(speed, end_base)


def plan(params, horse, distance_m, base_ms, rng, counter):
    remain = distance_m - horse.pos_m
    end_base = physics.end_base_target(params, horse, base_ms)
    buffer_m = params.num("LastSpurtDistanceGoalBuffer")
    budget_m = max(0.0, remain - buffer_m)
    cost_pre = physics.hp_per_sec(params, horse, end_base, base_ms, PHASE_END,
                                  include_transient=False) / end_base
    step = params.num("lastSpurtSpeedDelta")
    candidates = []
    speed = max_spurt_speed(params, horse, base_ms)
    while speed >= end_base - EPS:
        cost_spurt = physics.hp_per_sec(params, horse, speed, base_ms, PHASE_END,
                                        include_transient=False) / speed
        if cost_spurt > cost_pre:
            spurt_m = (horse.hp - cost_pre * budget_m) / (cost_spurt - cost_pre)
        else:
            spurt_m = budget_m
        spurt_m = min(max(spurt_m, 0.0), budget_m)
        length_m = spurt_m + buffer_m if spurt_m > 0 else 0.0
        est_s = (budget_m - spurt_m) / end_base + length_m / speed
        candidates.append((est_s, speed, spurt_m))
        speed -= step
    candidates.sort()
    pick_per = (params.num("lastSpurtStep2PerVal1")
                + params.num("lastSpurtStep2PerVal2") * horse.stat("wisdom")) / PERCENT
    if pick_per >= 1.0:
        pick = 0
    elif pick_per <= 0.0:
        pick = len(candidates) - 1
    else:
        unit = rng.random(horse.index, "spurt_pick", counter)
        pick = min(len(candidates) - 1,
                   int(math.log1p(-unit) / math.log1p(-pick_per)))
    _, speed, spurt_m = candidates[pick]
    horse.spurt_speed_ms = speed
    horse.spurt_start_m = horse.pos_m + (budget_m - spurt_m) \
        if spurt_m > 0 else distance_m
    horse.spurt_planned = True
