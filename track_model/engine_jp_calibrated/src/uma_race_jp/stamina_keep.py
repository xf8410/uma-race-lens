"""持久力温存 / StaminaKeep（事件 type9），两段式 need 候选实验。

证据分层（候选不写成定版，详见 STAMINA-KEEP-TRIGGER-20261227 报告）：
- [验证] 日服 1000 场 2002 条 type9：启动全落第 11-15 赛段
  （paramdefine CompeteBeforeSpurtStartSection/EndSection）；
  首次激活全落「进入第 11 段 tick + k×31 tick」格点；
  SK 启动时刻 type8 active 0/2002（观测互斥+交接）；
  提前退出只观测到正 HP 恢复技能对齐，恢复后可再次激活。
- [候选] need 两段式估算：2/3 前按中盘目标速度、2/3 后按最高
  冲刺速度（含根性终盘倍率）估剩余耗体力，q=hp/need；
  跨检查点 clean 集 F1 0.785 优于中盘单段 0.752；
  有效阈值 coef≈1.09（过渡带 1.04-1.12），paramdefine 的
  1.035-1.04 不能直接当 q 阈值，1.09 也不写成官方常数。
- [候选] 通知概率 p(wiz) 分段经验值：智力<300 约 0.67、
  >=300 约 0.99；30% 字面值已被数据证伪为每次检查概率，
  精确形式未辨识（低智力样本仅 44 匹）。
- [未知] SK 活跃期自身对目标速度/耗体力的直接作用量未量化；
  本模块只建模触发与「SK active 时取位 type8 不启动」的抑制，
  SK 本身不加减速度。type8 已 active 时 SK 检查顺延到下一格点
  （与观测互斥一致的候选选择；取消已 active 的 type8 是另一候选，
  未采用）。开关默认关闭，只在实验求解器接入。
"""
from . import physics, spurt
from .constants import (PHASE_END, PHASE_MIDDLE, PHASE_MIDDLE_END,
                        STAMINA_KEEP_CHECK_TICKS,
                        STAMINA_KEEP_NOTICE_HIGH_WIZ,
                        STAMINA_KEEP_NOTICE_LOW_WIZ,
                        STAMINA_KEEP_WIZ_THRESHOLD)

GROUP = "CompeteBeforeSpurt"


def need_hp(params, horse, distance_m, base_ms):
    """两段式剩余耗体力估算 need（hp 单位）。

    中盘段速度=中盘目标速度（跑法系数×基准速度），终盘段速度=
    最高冲刺规划速度；耗体力/米走 physics.hp_per_sec
    （include_transient=False，终盘段带根性倍率与场况 hp 倍率）。
    属性口径为引擎最终属性（折半+绿+干劲+适性），与反推表的
    面板折半口径略有差，coef 扫参吸收此差。
    """
    pos = horse.pos_m
    remain = max(0.0, distance_m - pos)
    split_m = PHASE_MIDDLE_END * distance_m
    mid_m = max(0.0, min(pos + remain, split_m) - pos)
    end_m = remain - mid_m
    mid_v = base_ms * physics.style_speed_coef(params, horse, PHASE_MIDDLE)
    end_v = spurt.max_spurt_speed(params, horse, base_ms)
    need = 0.0
    if mid_m > 0.0:
        need += mid_m * physics.hp_per_sec(
            params, horse, mid_v, base_ms, PHASE_MIDDLE,
            include_transient=False) / mid_v
    if end_m > 0.0:
        need += end_m * physics.hp_per_sec(
            params, horse, end_v, base_ms, PHASE_END,
            include_transient=False) / end_v
    return need


def need_ratio(params, horse, distance_m, base_ms):
    """q = hp / need；need 为 0（已到终点）时返回无穷大不触发。"""
    need = need_hp(params, horse, distance_m, base_ms)
    if need <= 0.0:
        return float("inf")
    return horse.hp / need


def notice_probability(horse):
    """[候选] 分段经验通知概率，智力取引擎最终属性。"""
    if horse.stat("wisdom") < STAMINA_KEEP_WIZ_THRESHOLD:
        return STAMINA_KEEP_NOTICE_LOW_WIZ
    return STAMINA_KEEP_NOTICE_HIGH_WIZ


def update(params, horse, distance_m, base_ms, section, time_s, tick, rng,
           events, coef):
    """每 tick 更新一匹：入口对齐网格检查 → q 门 → 通知掷骰 → 启动；
    正 HP 恢复技能结束 SK 并同 tick 重检（窗口内）。"""
    start_section = params.num(f"{GROUP}.CompeteBeforeSpurtStartSection")
    end_section = params.num(f"{GROUP}.CompeteBeforeSpurtEndSection")
    # 恢复技能退出：fired_heal_count 在技能层结算后增长
    healed = horse.fired_heal_count > horse.stamina_keep_heal_seen
    horse.stamina_keep_heal_seen = horse.fired_heal_count
    if horse.stamina_keep_active and healed:
        horse.stamina_keep_active = False
        events.append({
            "type": "stamina_keep_end", "horse": horse.index,
            "time_s": time_s, "pos_m": horse.pos_m, "reason": "heal",
            "formula_status": "candidate_unverified_server_formula",
        })
        # 恢复后重检：同帧重掷候选（重置计时器是另一候选，未采用）
        if start_section <= section <= end_section:
            horse.stamina_keep_next_check_tick = tick
    if horse.stamina_keep_active:
        return
    if section < start_section:
        return
    if horse.stamina_keep_next_check_tick is None:
        # 进入第 11 段的 tick 即首次检查点，之后每 31 tick 一格
        horse.stamina_keep_next_check_tick = tick
    if section > end_section:
        return
    if tick < horse.stamina_keep_next_check_tick:
        return
    horse.stamina_keep_next_check_tick = tick + STAMINA_KEEP_CHECK_TICKS
    horse.stamina_keep_check_count += 1
    if horse.compete_bs_active:
        # 观测互斥：type8 active 时不启动 SK，顺延下一格点
        return
    q = need_ratio(params, horse, distance_m, base_ms)
    if q >= coef:
        return
    probability = notice_probability(horse)
    if rng.random(horse.index, "stamina_keep_notice", tick) >= probability:
        return
    horse.stamina_keep_active = True
    horse.stamina_keep_count += 1
    events.append({
        "type": "stamina_keep", "horse": horse.index,
        "time_s": time_s, "pos_m": horse.pos_m, "section": section,
        "need_ratio": q, "coef": coef, "notice_probability": probability,
        "formula_status": "candidate_unverified_server_formula",
    })
