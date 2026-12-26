"""坡度机制 [候选]：722 HorseSlopeCalculator 结构实读 + paramdefine 数值。

公式（反编译 return 0 为伪影，中间量结构可读）：
- 上坡目标速度修正 = -|slopePer| * UpSlopeAddSpeedVal1 / power
- 下坡加速模式目标速度修正 = DownSlopeAddSpeedVal1 + |slopePer| /
  DownSlopeAddSpeedVal2（仅下坡加速模式激活时，HorseRaceAIBase
  _UpdateDownSlopeAccel：下坡中每 1 秒以 min(0.04*wiz,100)% 概率
  进入、仍在下坡时每 1 秒以 DownSlopeAddSpeedEndPer% 概率退出、
  离开下坡立即退出）
- 上坡加速度系数 accelPowCoefUpSlope（physics.acceleration upslope）
- 下坡加速模式体力消耗倍率 HpDecRateMultiplyDownSlopeAccelMode

slopePer 单位为百分比 [推断]：官方 slope-table slope_raw/10000
（±1.0/1.5/2.0），中心线高度差分量级互证（中位比 0.70，
演出曲线较机制平缓），未定版，消融决定启用。
"""
import json
import os

from .constants import PERCENT

_HERE = os.path.dirname(__file__)
_CANDIDATES = [os.path.join(_HERE, "..", "..", "data", "slopes.json"),
               os.path.join(_HERE, "..", "data", "slopes.json"),
               os.path.join(_HERE, "..", "..", "..", "data",
                            "slopes.json"),
               os.path.join(_HERE, "slopes.json")]
_DATA = next((c for c in _CANDIDATES if os.path.exists(c)),
             _CANDIDATES[0])
_cache = None


def load_slopes(path=None):
    global _cache
    if _cache is None or path:
        with open(path or _DATA, encoding="utf-8") as fh:
            doc = json.load(fh)
        table = {int(cid): [tuple(seg) for seg in segs]
                 for cid, segs in doc["courses"].items()}
        if path:
            return table
        _cache = table
    return _cache


def slope_per_at(course_id, pos_m, table=None):
    """位置处坡度百分比：正上坡、负下坡、无坡段 0。"""
    for start, end, per in (table or load_slopes()).get(course_id, ()):
        if start <= pos_m < end:
            return float(per)
    return 0.0


def up_slope_add_speed(params, power, slope_per):
    if slope_per <= 0:
        return 0.0
    return -abs(slope_per) * params.num("Slope.UpSlopeAddSpeedVal1") \
        / max(1.0, power)


def down_slope_add_speed(params, slope_per):
    if slope_per >= 0:
        return 0.0
    return params.num("Slope.DownSlopeAddSpeedVal1") \
        + abs(slope_per) / params.num("Slope.DownSlopeAddSpeedVal2")


def update_down_slope_mode(params, horse, slope_per, time_s, rng):
    """下坡加速模式状态机，1 秒检查间隔（DOWN_SLOPE_CHECK_SEC=1）。"""
    if slope_per >= 0:
        horse.down_slope_mode = False
        horse.down_slope_next_check_s = time_s
        return
    if time_s < horse.down_slope_next_check_s:
        return
    horse.down_slope_next_check_s = time_s + 1.0
    horse.down_slope_check_count += 1
    roll = rng.uniform(horse.index, "down_slope_mode",
                       horse.down_slope_check_count, 0.0, PERCENT)
    if horse.down_slope_mode:
        if roll < params.num("Slope.DownSlopeAddSpeedEndPer"):
            horse.down_slope_mode = False
    else:
        start_per = min(PERCENT, params.num(
            "Slope.DownSlopeAddSpeedStartWizRate")
            * horse.stat("wisdom"))
        if roll < start_per:
            horse.down_slope_mode = True
            horse.down_slope_count += 1


def target_speed_add(params, horse, slope_per):
    add = up_slope_add_speed(params, horse.stat("power"), slope_per)
    if horse.down_slope_mode:
        add += down_slope_add_speed(params, slope_per)
    return add
