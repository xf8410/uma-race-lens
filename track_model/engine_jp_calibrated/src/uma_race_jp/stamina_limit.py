"""耐力胜负 / StaminaLimitBreakBuff（事件 type7），独立候选实验。

客户端实物只提供参数表；真实比赛计算器本体不在客户端。本模块采用
候选公式 sqrt(折半后耐力 + 绿技能 - 1200)，并使用静态随机表概率。
TargetSpeedRandomTableChangeProbabilityByPower 的力量修正语义尚未证实，
不得把本模块输出当作官方公式定版。开关默认关闭，只在实验求解器接入。
"""
import math

from .constants import EPS
from .constants import STAMINA_LIMIT_PROBABILITY_SCALE as RANDOM_PROBABILITY_SCALE
from .constants import STAMINA_LIMIT_THRESHOLD as STAMINA_THRESHOLD
from .constants import STAMINA_LIMIT_VALUE_SCALE as RANDOM_VALUE_SCALE


def distance_coef(params, distance_m):
    """首个 distance_m < DistanceThreshold 的档位；2100m 及以下为零。"""
    rows = params.get("StaminaLimitBreakBuff.TargetSpeedDistanceCoefArray.Array")
    for row in rows:
        if distance_m < float(row["DistanceThreshold"]):
            return float(row["Multiply"])
    return 0.0


def _random_interval(params, rng, horse):
    """候选：按 TableType 0/1/2 的静态概率抽表，再均匀抽区间值。"""
    rows = params.get("StaminaLimitBreakBuff.TargetSpeedRandomTableArray.Array")
    unit = rng.random(horse.index, "stamina_limit_table", 0)
    cumulative = 0.0
    selected = rows[-1]
    for row in rows:
        cumulative += float(row["Probability"]) / RANDOM_PROBABILITY_SCALE
        if unit < cumulative:
            selected = row
            break
    lo = float(selected["LowerLimit"]) / RANDOM_VALUE_SCALE
    hi = float(selected["UpperLimit"]) / RANDOM_VALUE_SCALE
    coef = rng.uniform(horse.index, "stamina_limit_coef", 0, lo, hi)
    return int(selected["TableType"]), coef


def update(params, horse, distance_m, rng, time_s, events,
           trigger="max_spurt_speed"):
    """按指定候选条件发动一次，增加后续目标速度。

    max_spurt_speed：旧候选，达到规划最高冲刺速度才发动。
    spurt_start：新候选，进入规划的实际冲刺起点即发动。
    真实 type7 时速度仍明显低于后续最高速，因此后者用于对照实验；
    两者都不是已读取到的服务端公式。
    """
    if trigger not in ("max_spurt_speed", "spurt_start"):
        raise ValueError(f"unknown stamina-limit trigger: {trigger}")
    if horse.stamina_limit_active or not horse.spurt_planned \
            or horse.pos_m < horse.spurt_start_m:
        return
    if trigger == "max_spurt_speed" \
            and horse.velocity < horse.spurt_speed_ms - EPS:
        return
    stamina_input = horse.stat("stamina")
    dcoef = distance_coef(params, distance_m)
    if stamina_input <= STAMINA_THRESHOLD or dcoef <= 0.0:
        return
    table_type, random_coef = _random_interval(params, rng, horse)
    target_add = math.sqrt(stamina_input - STAMINA_THRESHOLD) \
        * params.num("StaminaLimitBreakBuff.TargetSpeedForStaminaCoef") \
        * params.num("StaminaLimitBreakBuff.TargetSpeedForWholeCoef") \
        * dcoef * random_coef
    horse.stamina_limit_active = True
    horse.stamina_limit_count = 1
    horse.stamina_limit_add = target_add
    horse.stamina_limit_input = stamina_input
    horse.stamina_limit_random_coef = random_coef
    events.append({
        "type": "stamina_limit_break", "horse": horse.index,
        "time_s": time_s, "pos_m": horse.pos_m,
        "target_speed_add": target_add, "stamina_input": stamina_input,
        "distance_coef": dcoef, "random_coef": random_coef,
        "table_type": table_type, "trigger": trigger,
        "formula_status": "candidate_unverified_server_formula",
        "power_table_rule": "unmodelled_static_probabilities",
    })


def target_speed_bonus(horse):
    return horse.stamina_limit_add if horse.stamina_limit_active else 0.0
