"""变道（实验开关 enable_lane_move，默认关）。

证据分层：
- 变道速度公式 [实物结构] 722 HorseRaceInfo._CalcLaneMoveSpeed：
  speed = laneMoveSpeedBase * (laneMoveSpeedAdd + Pow*laneMoveSpeedPowCoef)，
  终盘（phase>=End）再乘 (1 + 名次*0.01)；当前变道速度以
  laneMoveSpeedBase*laneMoveAccelMoveSpeedBaseCoef 的加速度趋近目标
  速度，上限 0.6。数值全在 paramdefine 注入。
  日服1000场验证：向外变道速度中位 0.0225、95 分位 0.0401，
  与力量约 1700 时公式值 0.04 相容。
- 目标车道 [候选] 目标判定本体在服务端（客户端 GetTargetLane
  为空壳），此处用 1000 场真实轨迹中位拟合：序盘向内收至约 0，
  中盘小偏移，终盘按跑法向外（逃 0.08/先 0.27/差 0.28/追 0.36）。
- 被封堵避让 [候选] 真实轨迹中被封堵马 lane 速度均值 +0.0068
  （向外偏），故被封堵时目标外移一闸位。
- 静态 lane 对照 [验证] 闸位间距 1/18 > 封堵包络上限 0.0417，
  不变道时封堵永不触发；真实 lane 包络精确率 81.8%/召回 82.4%。
"""
from . import block
from .constants import (LANE_MOVE_SPEED_MAX, LANE_SLOT_STEP,
                        LANE_ORDER_COEF, LANE_TARGET_FINAL,
                        LANE_TARGET_MIDDLE, PHASE_END, PHASE_MIDDLE_END,
                        PHASE_START_END)


def target_lane(horse, horses, params, distance_m):
    frac = horse.pos_m / distance_m if distance_m else 0
    style = horse.spec.style
    if frac < PHASE_START_END:
        target = 0
    elif frac < PHASE_MIDDLE_END:
        target = LANE_TARGET_MIDDLE.get(style, 0)
    else:
        target = LANE_TARGET_FINAL.get(style, 0)
    target += (horse.gate - 1) * LANE_SLOT_STEP
    blocker, _ = block.front_blocker(params, horse, horses)
    if blocker is not None and horse.velocity > blocker.velocity:
        # 避让到封堵马外侧 forceInMoveLaneThreshold [paramdefine 实物]
        target = max(target, blocker.lane
                     + params.num("forceInMoveLaneThreshold"))
    return target


def _move_speed(params, horse, phase):
    speed = params.num("laneMoveSpeedBase") * (
        params.num("laneMoveSpeedAdd")
        + horse.stat("power") * params.num("laneMoveSpeedPowCoef"))
    if phase >= PHASE_END:
        speed *= 1 + horse.order * LANE_ORDER_COEF
    return min(speed, LANE_MOVE_SPEED_MAX)


def update(params, horse, horses, phase, distance_m, move_dt):
    """按目标车道推进一 tick 的 lane（move_dt 为本 tick 可动时长）。"""
    target = target_lane(horse, horses, params, distance_m)
    diff = target - horse.lane
    if diff == 0:
        horse.lane_move_speed = 0
        return
    direction = 1 if diff > 0 else -1
    desired = direction * _move_speed(params, horse, phase)
    accel = params.num("laneMoveSpeedBase") * params.num(
        "laneMoveAccelMoveSpeedBaseCoef")
    step = accel * move_dt
    current = horse.lane_move_speed
    if current < desired:
        current = min(desired, current + step)
    elif current > desired:
        current = max(desired, current - step)
    horse.lane_move_speed = current
    move = current * move_dt
    if abs(move) >= abs(diff):
        horse.lane = target
        horse.lane_move_speed = 0
    else:
        horse.lane = max(0, horse.lane + move)
