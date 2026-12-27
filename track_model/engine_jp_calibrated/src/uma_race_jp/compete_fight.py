"""追比（追い比べ / CompeteFight，事件 type5）。

参数全部来自 paramdefine CompeteFight 组 [实物]，触发口径经日服
1000 包全量验证（2026-12-26，2380 条事件 / 722 场）：
- 至少一匹进入最终直道（新潟 1000m 全程直道，33 场在起步
  2.1978s 全员触发，证实直道条件而非距离率条件）；
- 配对纵向差 < DistanceGap(3m)：配对 95 分位 2.72m；
- 横向差 < LaneGap(0.25 归一化道宽)：配对 95 分位 0.243；
- 速度差 < SpeedGap(0.6)：配对中位 0.395；
- 双方 HP >= HpPer2(15%)：实测最小 15.06%；
- 至少一匹名次在前 TargetOrderPer(50%)：组内含前 5 名占 97%；
- 候选持续 TargetContinueTime(2s) 后触发，每匹至多一次
  （2104 匹次主簇触发次数恒为 1）；
- 退出：HP < HpPer(5%) 或与组内成员纵向差全超
  TargetContinueDistance(5m) [社区口径，参数实物]；
- 效果 [社区公式结构 + paramdefine 常数]：目标速度
  += AddParam1Coef3 * (AddParam1Coef1 * 根性) ** AddParam1Coef2，
  加速度同理用 AddParam2 组。根性 1500 时约 +0.75 m/s / +0.15 m/s^2。
"""
from .constants import EPS, PERCENT, STAT_MIN, TICK_SECONDS


def _hp_per(horse):
    return horse.hp / horse.hp_max * PERCENT if horse.hp_max else 0.0


def _candidate_partners(params, horse, horses, course, field):
    """当前与 horse 构成追比候选的对手列表（空 = 无候选）。"""
    if horse.compete_fight_count > 0 and not horse.compete_active:
        return []  # 已追比过且已退出，不能再触发/吸引新人
    hp_min = params.num("CompeteFight.HpPer2")
    if _hp_per(horse) < hp_min:
        return []
    dist_gap = params.num("CompeteFight.DistanceGap")
    lane_gap = params.num("CompeteFight.LaneGap")
    speed_gap = params.num("CompeteFight.SpeedGap")
    order_per = params.num("CompeteFight.TargetOrderPer")
    straight_start = course.final_straight_start_m()
    self_straight = horse.pos_m >= straight_start
    self_top = horse.order / field * PERCENT <= order_per
    partners = []
    for other in horses:
        if other is horse or other.finished:
            continue
        if other.compete_fight_count > 0 and not other.compete_active:
            continue
        if _hp_per(other) < hp_min:
            continue
        if abs(other.pos_m - horse.pos_m) >= dist_gap:
            continue
        if abs(other.lane - horse.lane) >= lane_gap:
            continue
        if abs(other.velocity - horse.velocity) >= speed_gap:
            continue
        if not self_straight and other.pos_m < straight_start:
            continue
        if not self_top and other.order / field * PERCENT > order_per:
            continue
        partners.append(other)
    return partners


def update(params, horse, horses, course, time_s, events, leader_pos=None):
    """每 tick 更新一匹的追比状态（候选计时 / 触发 / 退出）。"""
    field = len(horses)
    if horse.compete_active:
        keep_dist = params.num("CompeteFight.TargetContinueDistance")
        near_active = any(
            other is not horse and other.compete_active
            and abs(other.pos_m - horse.pos_m) <= keep_dist
            for other in horses)
        if near_active:
            horse.compete_group_seen = True
        if _hp_per(horse) < params.num("CompeteFight.HpPer") \
                or (horse.compete_group_seen and not near_active):
            horse.compete_active = False
            horse.compete_timer_s = 0.0
        return
    if horse.compete_fight_count > 0:
        return
    if leader_pos is not None and leader_pos < course.final_straight_start_m():
        horse.compete_timer_s = 0.0
        return
    if _candidate_partners(params, horse, horses, course, field):
        horse.compete_timer_s += TICK_SECONDS
        if horse.compete_timer_s >= params.num(
                "CompeteFight.TargetContinueTime") - EPS:
            horse.compete_active = True
            horse.compete_fight_count += 1
            horse.compete_timer_s = 0.0
            events.append({"type": "compete_fight", "horse": horse.index,
                           "time_s": time_s, "pos_m": horse.pos_m})
    else:
        horse.compete_timer_s = 0.0


def target_speed_bonus(params, horse):
    if not horse.compete_active:
        return 0.0
    return params.num("CompeteFight.AddParam1Coef3") * (
        params.num("CompeteFight.AddParam1Coef1")
        * max(STAT_MIN, horse.stat("guts"))) ** params.num(
            "CompeteFight.AddParam1Coef2")


def accel_bonus(params, horse):
    if not horse.compete_active:
        return 0.0
    return params.num("CompeteFight.AddParam2Coef3") * (
        params.num("CompeteFight.AddParam2Coef1")
        * max(STAT_MIN, horse.stat("guts"))) ** params.num(
            "CompeteFight.AddParam2Coef2")
