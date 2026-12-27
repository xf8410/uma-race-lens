"""求解器：固定步长 tick 主循环。对照 GlobalSim race_solver。
顺序：排名 -> 空间计时 -> 焦躁 -> 位置保持 -> 技能 -> 目标速度
-> 封堵限速 -> 加减速 -> 同步移动 -> 体力 -> 冲线。
含 PR#1 修复：连续出闸延迟、并列不按名单、冲线按时刻排名。
2026-12-26 日服1000包迭代：起跑加速条件、初始车道、干劲/绿技能/
地面状况、全开冲刺、空间条件计时器、技能随机区与智力预抽。
"""
import math

from . import (block, compete_fight, physics, position_keep, slope,
               skills as skill_layer, spurt, temptation)
from .constants import (BASIS_DISTANCE_M, BASHIN_M, DISTANCE_TYPE_LIMITS,
                        DISTANCE_TYPE_LONG, EPS, GROUND_DIRT, GROUND_TURF,
                        HALF, LANE_SPACING, MAX_TIME_FACTOR,
                        NO_HORSE_BASHIN, PHASE_KEYS, PHASE_LAST,
                        ROTATION_LEFT, ROTATION_RIGHT, STYLE_NIGE,
                        STYLE_OIKOMI, STYLE_SASHI, STYLE_SENKO, OVERTAKE_GAP_MAX_M,
                        OVERTAKE_GAP_MIN_M, PERCENT, PHASE_BOUNDS, PHASE_END,
                        SECTION_COUNT, SQUARE_EXPONENT, START_FLOOR_AFTER_S,
                        TICK_SECONDS, WISDOM_SECTION_DIVISOR)
from .horse import HorseState
from .rng import Rng


def _rank_key(horse):
    if horse.finished:
        return (0, horse.finish_time_s)
    return (1, -horse.pos_m, horse.start_delay_s, horse.gate)


def _distance_type(distance_m):
    for limit, kind in DISTANCE_TYPE_LIMITS:
        if distance_m <= limit:
            return kind
    return DISTANCE_TYPE_LONG


def _ground_type(course):
    return GROUND_TURF if course.surface == "芝" else GROUND_DIRT


def _static_ctx(horse, course, ground_condition, season, track_id=None,
                weather=1):
    """开赛静态条件（绿技能结算用）。"""
    return {
        "phase": 0, "section": 1, "order": horse.gate,
        "distance_rate": 0.0, "remain_distance": course.distance_m,
        "course_distance": course.distance_m,
        "running_style": horse.spec.style,
        "ground_type": _ground_type(course),
        "ground_condition": ground_condition,
        "distance_type": _distance_type(course.distance_m),
        "track_id": track_id if track_id is not None
        else course.track_id,
        "season": season, "weather": weather,
        "post_number": horse.gate, "popularity": horse.spec.popularity,
        "rotation": ROTATION_RIGHT if course.rotation.startswith("右")
        else ROTATION_LEFT,
        "motivation": horse.spec.motivation,
        "is_basis_distance": 1 if int(course.distance_m)
        % BASIS_DISTANCE_M == 0 else 0,
        "base_speed": horse.base_stat("speed"),
        "base_stamina": horse.base_stat("stamina"),
        "base_power": horse.base_stat("power"),
        "base_guts": horse.base_stat("guts"),
        "base_wiz": horse.base_stat("wisdom"),
        "always": 1,
    }


def simulate(params, course, specs, seed=0, skill_table=None, sample=False,
             ground_condition=1, season=1, track_id=None, weather=1,
             enable_compete_fight=True, enable_extra=True, enable_slope=False,
             green_fixes=frozenset(), course_type_bonus=None):
    """enable_compete_fight / enable_extra 为机制消融实验开关。

    默认双开，与 2026-12-26 校准版输出一致；关闭追比时不更新追比
    状态、不用追比增益，compete_fight_count 恒为 0（依赖它的技能
    条件随之不满足）；关闭全开时不触发全开、不加目标速度增益与
    加速抑制，extra_active 恒为 False（全力全开类技能条件随之
    不满足）。实验结论出来前不改默认值、不进 main。"""
    rng = Rng(seed)
    distance_m = course.distance_m
    base_ms = physics.base_speed(params, distance_m)
    events, samples, unknown_keys = [], [], set()
    ground_key = "_groundModifierParamTurf" \
        if _ground_type(course) == GROUND_TURF else "_groundModifierParamDirt"
    ground_mod = params.get(f"{ground_key}.Array.{ground_condition - 1}")
    horses = []
    for index, spec in enumerate(specs):
        state = HorseState(spec=spec, index=index, gate=index + 1)
        state.lane = index * LANE_SPACING  # [验证] 首帧闸位间距 1/18
        state.velocity = params.num("StartSpeed")
        state.start_delay_s = rng.uniform(
            index, "start_delay", 0, 0.0, params.num("startDelayMax"))
        if skill_table and spec.skill_ids:
            skill_layer.prepare_horse(
                params, state, course, skill_table,
                _static_ctx(state, course, ground_condition, season,
                            track_id, weather),
                rng, unknown_keys, green_fixes=green_fixes)
        else:
            state.green_fixes = frozenset(green_fixes)
        # 遗漏8：赛道类型加成 addX（_baseAdjusted 层）由调用方传入，
        # GetRaceTypeAdjust 数值表未入仓，默认无（不猜）
        if course_type_bonus:
            state.course_bonus = dict(course_type_bonus)
        # 地面状况修正（paramdefine 实物）：速度/力量增减、体力消耗倍率。
        # 遗漏6：ground_separate 开时与绿分开记账、mech_stat 不含地面；
        # 关时旧口径混入 stat_bonus（全开/积蓄默认吃地面修正）
        if "ground_separate" in green_fixes:
            state.ground_bonus["speed"] = ground_mod["addSpeed"]
            state.ground_bonus["power"] = ground_mod["addPower"]
        else:
            state.stat_bonus["speed"] = state.stat_bonus.get("speed", 0.0) \
                + ground_mod["addSpeed"]
            state.stat_bonus["power"] = state.stat_bonus.get("power", 0.0) \
                + ground_mod["addPower"]
        state.hp_sub_mult = ground_mod["multiHpSub"]
        state.freeze_stats()
        state.hp = state.hp_max = physics.initial_hp(params, state, distance_m)
        state.succession_count = sum(
            1 for sid in spec.skill_ids if str(sid).startswith("9"))
        state.temptation_section = temptation.draw_section(params, state, rng)
        state.freeze_stats()
        state._derived = _derived_constants(params, state, base_ms)
        horses.append(state)
    _lane_gap = params.num("Block.FrontBlockLaneGap")
    for _h in horses:
        _h._blocker_candidates = [o for o in horses if o is not _h
                                  and abs(o.lane - _h.lane) <= _lane_gap]
    max_time_s = distance_m / base_ms * MAX_TIME_FACTOR
    tick = 0
    ranked = sorted(horses, key=_rank_key)
    for rank, horse in enumerate(ranked, start=1):
        horse.order = rank
    while tick * TICK_SECONDS < max_time_s \
            and not all(h.finished for h in horses):
        tick += 1
        time_s = tick * TICK_SECONDS
        # tick 开始排名（上一 tick 移动后位置）；change_order 相对上 tick
        ranked = sorted(horses, key=_rank_key)
        for rank, horse in enumerate(ranked, start=1):
            horse.prev_order = horse.order or rank
            horse.order = rank
            horse.change_order_onetime = horse.prev_order - horse.order
        # 第一段：状态判定，全部读 tick 开始的位置/速度（main 7 项修复口径：
        # 整帧算完统一生效，限速不读本帧加减速结果）
        active = []
        for horse in horses:
            if horse.finished:
                continue
            frac = horse.pos_m / distance_m
            phase = physics.phase_of(frac)
            section = min(SECTION_COUNT, int(frac * SECTION_COUNT) + 1)
            if section != horse.section:
                horse.section = section
                wiz = horse.stat("wisdom")
                hi = wiz / abs(params.num(
                    "BasetTargetSpeed.BaseTargetSpeedRandomMinusVal2")) \
                    * math.log10(max(1.0, wiz / WISDOM_SECTION_DIVISOR)) \
                    / PERCENT
                lo = hi + params.num(
                    "BasetTargetSpeed.BaseTargetSpeedRandomMinusVal1") / PERCENT
                horse.section_random_ms = base_ms * rng.uniform(
                    horse.index, "section_random", section, lo, hi)
            if skill_table and horse.spec.skill_ids:
                _update_spatial(params, horse, horses, ranked)
            temptation.update(params, horse, section, time_s, rng, tick,
                              events)
            position_keep.update(params, horse, horses, section, distance_m,
                                 time_s, rng, tick)
            if enable_compete_fight:
                compete_fight.update(params, horse, horses, course, time_s,
                                     events, ranked[0].pos_m)
            if enable_slope:
                horse.slope_per = course.slope_at(horse.pos_m)
                slope.update_down_slope_mode(
                    params, horse, horse.slope_per, time_s, rng)
            if skill_table and horse.spec.skill_ids:
                ctx = _skill_ctx(horse, horses, ranked, course, phase,
                                 section, time_s, ground_condition, season,
                                 track_id, weather)
                skill_layer.check_and_fire(
                    params, horse, horses, ctx, skill_table, distance_m,
                    time_s, rng, tick, events, unknown_keys)
            # 出闸等待不积分速度；首个可动 tick 只积分实际可动时长
            move_dt = min(TICK_SECONDS, time_s - horse.start_delay_s)
            if move_dt > 0:
                active.append((horse, phase, move_dt))
        # 第二段：目标速度/封堵限速，读同一批 tick 开始速度
        targets = []
        for horse, phase, move_dt in active:
            if phase >= PHASE_END and not horse.spurt_planned:
                spurt.plan(params, horse, distance_m, base_ms, rng, tick)
            if enable_extra:
                _update_extra(params, horse)
            speed_bonus, accel_bonus = skill_layer.effect_totals(
                horse, time_s)
            if enable_compete_fight:
                speed_bonus += compete_fight.target_speed_bonus(params, horse)
                accel_bonus += compete_fight.accel_bonus(params, horse)
            if enable_slope and (horse.slope_per or horse.down_slope_mode):
                speed_bonus += slope.target_speed_add(
                    params, horse, horse.slope_per)
            target = _target_speed(params, horse, base_ms, phase,
                                   speed_bonus)
            if skill_table and horse.spec.skill_ids:
                blocker, gap_m = horse._blocker, horse._blocker_gap
            else:
                blocker, gap_m = block.front_blocker(params, horse, horses, horse._blocker_candidates)
            horse.blocked_by = blocker.index if blocker else -1
            if blocker is not None:
                target = min(target, block.speed_cap_ms(
                    params, horse, blocker, gap_m))
            targets.append((horse, phase, move_dt, target, accel_bonus))
        # 第三段：按 move_dt 积分速度、同步移动；体力只扣到插值冲线时刻
        for horse, phase, move_dt, target, accel_bonus in targets:
            _integrate_velocity(params, horse, target, phase, base_ms,
                                distance_m, accel_bonus, time_s, move_dt)
            horse.max_velocity = max(horse.max_velocity, horse.velocity)
            move_m = horse.velocity * move_dt
            remaining_m = distance_m - horse.pos_m
            if move_m >= remaining_m:
                over_s = (move_m - remaining_m) / max(horse.velocity, EPS)
                horse.finish_time_s = time_s - over_s
                move_dt -= over_s
                horse.pos_m = distance_m
                horse.finished = True
            else:
                horse.pos_m += move_m
            horse.hp = max(0.0, horse.hp - physics.hp_per_sec(
                params, horse, horse.velocity, base_ms, phase) * move_dt)
        # 采样名次与移动后位置一致
        ranked = sorted(horses, key=_rank_key)
        for rank, horse in enumerate(ranked, start=1):
            horse.order = rank
        if sample:
            samples.append({"time_s": time_s, "horses": [
                {"name": h.spec.name, "pos_m": h.pos_m,
                 "velocity": h.velocity, "hp": h.hp, "order": h.order,
                 "lane": h.lane}
                for h in horses]})
    ranked = sorted(horses, key=_rank_key)
    return {
        "course_id": course.course_id, "distance_m": distance_m, "seed": seed,
        "params_version": params.version,
        "enable_compete_fight": enable_compete_fight,
        "enable_extra": enable_extra,
        "enable_slope": enable_slope,
        "green_fixes": sorted(green_fixes),
        "results": [{"order": rank, "name": h.spec.name,
                     "finish_time_s": h.finish_time_s, "hp_left": h.hp,
                     "max_velocity": h.max_velocity,
                     "spurt_start_m": h.spurt_start_m,
                     "extra_active": h.extra_active,
                     "compete_fight_count": h.compete_fight_count,
                     "skills_fired": sorted(h.fired_skill_ids),
                     "passive_skills": sorted(h.passive_skill_ids)}
                    for rank, h in enumerate(ranked, start=1)],
        "events": events, "samples": samples,
        "unknown_condition_keys": sorted(unknown_keys),
    }


def _update_extra(params, horse):
    """全开冲刺 [候选]：终盘达冲刺速度且机制速度>2000 后，
    目标速度上限 += foundation（2001->1.0、3000->2.0 线性插值）。"""
    if horse.extra_active or not horse.spurt_planned \
            or horse.pos_m < horse.spurt_start_m or horse.hp <= 0:
        return
    if horse.velocity < horse.spurt_speed_ms - EPS:
        return
    mech_speed = horse.mech_stat("speed")
    # 遗漏9：extra_power 开时门槛读 ExtraTargetRawSpeedParam（原始侧
    # 2001，与 StartParam 同值），解放量插值入参加力量项
    # mech_power^2/ExtraPowerAdjustCoef（力量2000→等效+40 点→约
    # +0.04m/s）[推断式，官方只公布"力量越高解放越大"，未定版]
    if "extra_power" in horse.green_fixes:
        start_param = params.num(
            "ExtraTargetSpeed.ExtraTargetRawSpeedParam")
    else:
        start_param = params.num(
            "ExtraTargetSpeed.ExtraTargetSpeedStartParam")
    if mech_speed <= start_param:
        return
    eff_speed = mech_speed
    if "extra_power" in horse.green_fixes:
        eff_speed += horse.mech_stat("power") ** SQUARE_EXPONENT \
            / params.num(
            "ExtraTargetSpeed.ExtraPowerAdjustCoef")
    frac = (eff_speed - start_param) / max(
        1.0, params.num("ExtraTargetSpeed.ExtraTargetSpeedMaxParam")
        - start_param)
    horse.extra_target_add = params.num(
        "ExtraTargetSpeed.ExtraTargetSpeedStartFoundation") + (
        params.num("ExtraTargetSpeed.ExtraTargetSpeedMaxFoundation")
        - params.num("ExtraTargetSpeed.ExtraTargetSpeedStartFoundation")) \
        * min(1.0, max(0.0, frac))
    horse.extra_active = True


def _accel(params, horse, phase, upslope):
    try:
        return physics.acceleration(params, horse, phase, upslope=upslope)
    except TypeError:
        return physics.acceleration(params, horse, phase)


def _derived_constants(params, horse, base_ms):
    num = params.num
    return {
        "min_speed": physics.min_speed(params, horse, base_ms),
        "style_coef": [physics.style_speed_coef(params, horse, ph)
                       for ph in range(len(PHASE_KEYS))],
        "end_base": physics.end_base_target(params, horse, base_ms),
        "accel": [[_accel(params, horse, ph, up)
                   for up in (False, True)] for ph in range(len(PHASE_KEYS))],
        "decel": [physics.deceleration(params, horse, ph)
                  for ph in range(len(PHASE_KEYS))],
        "target_min": num("Speed.TargetSpeedMin"),
        "min_rate_speed": num("Speed.MinSpeedRate") * base_ms,
        "start_accel_add": num("StartAccelAdd"),
        "hp_gap1": num("Hp.SpeedGapParam1"),
        "hp_dec_base": num("Hp.HpDecBase"),
        "hp_gap_pow": num("Hp.SpeedGapParam1Pow"),
        "hp_tempt": num("Hp.HpDecRateBaseTemptation"),
        "hp_pace_down": num("Hp.HpDecRateBasePositionKeepPaseDown"),
        "hp_down_slope": num("Hp.HpDecRateMultiplyDownSlopeAccelMode"),
        "hp_guts_factor": 1.0 + num("Hp.HpGutsCoef") / __import__("math").sqrt(
            num("Hp.HpGutsCoefSqrt") * max(1.0, horse.stat("guts"))),
    }


def _hp_rate(params, horse, base_ms, phase):
    d = horse._derived
    if d is None:
        return physics.hp_per_sec(params, horse, horse.velocity,
                                  base_ms, phase)
    gap = horse.velocity - base_ms + d["hp_gap1"]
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


def _target_speed(params, horse, base_ms, phase, speed_bonus):
    d = horse._derived
    if horse.hp <= 0:
        return d["min_speed"] if d else physics.min_speed(
            params, horse, base_ms)
    if horse.spurt_planned and horse.pos_m >= horse.spurt_start_m:
        target = horse.spurt_speed_ms + horse.extra_target_add
    elif d:
        if phase >= PHASE_END:
            target = d["end_base"] + horse.section_random_ms
        else:
            target = base_ms * d["style_coef"][phase] \
                + horse.section_random_ms
        target *= position_keep.target_speed_multiplier(params, horse, phase)
    else:
        target = base_ms * physics.style_speed_coef(params, horse, phase) \
            + horse.section_random_ms
        if phase >= PHASE_END:
            target = physics.end_base_target(params, horse, base_ms) \
                + horse.section_random_ms
        target *= position_keep.target_speed_multiplier(params, horse, phase)
    return max(d["target_min"] if d else params.num("Speed.TargetSpeedMin"),
               target + speed_bonus)


def _integrate_velocity(params, horse, target_ms, phase, base_ms,
                        distance_m, accel_bonus, time_s, move_dt):
    d = horse._derived
    upslope = horse.slope_per > 0
    if horse.velocity < target_ms:
        rate = (d["accel"][phase][upslope] if d else physics.acceleration(
            params, horse, phase,
            **({"upslope": True} if upslope else {}))) + accel_bonus
        if horse.extra_active and horse.velocity >= horse.spurt_speed_ms:
            base_rate = d["accel"][phase][upslope] if d else \
                physics.acceleration(
                    params, horse, phase,
                    **({"upslope": True} if upslope else {}))
            rate = params.num("ExtraTargetSpeed.ExtraAccelSuppressCoef") \
                * base_rate / (distance_m / params.num(
                    "Skill.AbilityTimeDivideDistance")) ** params.num(
                    "ExtraTargetSpeed.ExtraAccelExponent") + accel_bonus
        min_rate_speed = d["min_rate_speed"] if d else \
            params.num("Speed.MinSpeedRate") * base_ms
        if horse.velocity < min_rate_speed:
            rate += d["start_accel_add"] if d else params.num("StartAccelAdd")
        horse.velocity = min(target_ms, horse.velocity + rate * move_dt)
    elif horse.velocity > target_ms:
        if d and horse.pk_mode != "pace_down" and horse.hp > 0:
            rate = d["decel"][phase]
        else:
            rate = physics.deceleration(params, horse, phase)
        horse.velocity = max(target_ms, horse.velocity - rate * move_dt)
    min_rate_speed = d["min_rate_speed"] if d else \
        params.num("Speed.MinSpeedRate") * base_ms
    if horse.velocity >= min_rate_speed or time_s > START_FLOOR_AFTER_S:
        floor = d["min_speed"] if d else physics.min_speed(
            params, horse, base_ms)
        horse.velocity = max(horse.velocity,
                             min(floor, target_ms) if horse.hp > 0 else floor)


def _update_spatial(params, horse, horses, ranked):
    """空间条件计时器 (单趟扫描版, 语义与原版逐项一致)。"""
    ahead = ranked[horse.order - 1 - 1] if horse.order > 1 else None  # order 为 1 起名次：先转 0 起下标，再取前一名
    behind = ranked[horse.order] if horse.order < len(ranked) else None
    blocker, blocker_gap = block.front_blocker(params, horse, horses)
    horse._blocker, horse._blocker_gap = blocker, blocker_gap
    num = params.num
    side_dist = num("Block.SideBlockDistanceGap")
    side_lane = num("Block.SideBlockLaneGap")
    near_dist = num("Near.DistanceThreshold")
    near_lane = num("Near.LaneDistanceThreshold")
    sur2 = num("Surrounded.DistanceGap2")
    sur_lane2 = num("Surrounded.LaneGapAbs2")
    sur1 = num("Surrounded.DistanceGapAbs1")
    sur_lane1 = num("Surrounded.LaneGap1")
    pos, lane = horse.pos_m, horse.lane
    side = False
    near_count = near_infront = 0
    sur_front = sur_back = sur_side = False
    for o in horses:
        if o is horse or o.finished:
            continue
        d = o.pos_m - pos
        ad = d if d >= 0 else -d
        dl = o.lane - lane
        adl = dl if dl >= 0 else -dl
        if ad < side_dist and 0 < adl <= side_lane:
            side = True
        if ad < near_dist and adl < near_lane:
            near_count += 1
            if d > 0:
                near_infront += 1
        if adl < sur_lane2:
            if 0 < d < sur2:
                sur_front = True
            elif 0 < -d < sur2:
                sur_back = True
        if ad < sur1 and 0 < dl < sur_lane1:
            sur_side = True
    if horse.change_order_onetime != 0:
        horse.infront_near_time = horse.behind_near_time = 0.0
        horse.behind_near_set1_time = 0.0
    infront_near = bool(
        ahead and 0 < ahead.pos_m - pos
        <= num("Skill.InfrontHorseNearDistance")
        and abs(ahead.lane - lane)
        < num("Skill.InfrontHorseNearLaneDistance"))
    behind_near = bool(
        behind and 0 < pos - behind.pos_m
        <= num("Skill.BehindHorseNearDistance")
        and abs(behind.lane - lane)
        < num("Skill.BehindHorseNearLaneDistance"))
    set1 = params.get("Skill.BehindNearParamArray.Array.0")
    behind_set1 = bool(
        behind and 0 < pos - behind.pos_m <= set1["Distance"]
        and abs(behind.lane - lane) < set1["LaneDistance"])
    overtake = bool(
        ahead and OVERTAKE_GAP_MIN_M <= ahead.pos_m - pos
        <= OVERTAKE_GAP_MAX_M and ahead.velocity < horse.velocity)
    horse.blocked_front_time = horse.blocked_front_time + TICK_SECONDS \
        if blocker is not None else 0.0
    horse.blocked_side_time = horse.blocked_side_time + TICK_SECONDS \
        if side else 0.0
    horse.infront_near_time = horse.infront_near_time + TICK_SECONDS \
        if infront_near else 0.0
    horse.behind_near_time = horse.behind_near_time + TICK_SECONDS \
        if behind_near else 0.0
    horse.behind_near_set1_time = horse.behind_near_set1_time \
        + TICK_SECONDS if behind_set1 else 0.0
    horse.overtake_time = horse.overtake_time + TICK_SECONDS \
        if overtake else 0.0
    horse._spatial = {
        "blocked_front": 1 if blocker is not None else 0,
        "blocked_front_continuetime": horse.blocked_front_time,
        "blocked_side_continuetime": horse.blocked_side_time,
        "infront_near_lane_time": horse.infront_near_time,
        "behind_near_lane_time": horse.behind_near_time,
        "behind_near_lane_time_set1": horse.behind_near_set1_time,
        "is_overtake": 1 if overtake else 0,
        "overtake_target_time": horse.overtake_time,
        "near_count": near_count,
        "near_infront_count": near_infront,
        "is_surrounded": 1 if (sur_front and sur_back and sur_side) else 0,
    }


def _skill_ctx(horse, horses, ranked, course, phase, section, time_s,
               ground_condition, season, track_id=None, weather=1):
    field = len(horses)
    leader = ranked[0]
    ahead = ranked[horse.order - 1 - 1] if horse.order > 1 else None
    behind = ranked[horse.order] if horse.order < len(ranked) else None
    frac = horse.pos_m / course.distance_m
    a, b = PHASE_BOUNDS[phase]
    seg_name, seg_corner, seg_straight = course.segment_flags(horse.pos_m)
    corner_no = 0
    if "コーナー" in seg_name:
        tail = seg_name[len("コーナー"):]
        corner_no = int(tail) if tail.isdigit() else 1
    others_fired = any(h.fired_skill_ids for h in horses if h is not horse)
    style_counts = getattr(horses[0], "_style_counts", None)
    if style_counts is None:
        style_counts = {}
        for h in horses:
            style_counts[h.spec.style] = style_counts.get(h.spec.style, 0) + 1
        horses[0]._style_counts = style_counts
    ctx = {
        "phase": phase, "section": section,
        "phase_firsthalf": phase if frac < (a + b) / HALF else -1,
        "phase_laterhalf": phase if frac >= (a + b) / HALF else -1,
        "phase_firstquarter": phase
        if frac < a + (b - a) / (HALF * HALF) else -1,
        "order": horse.order,
        "order_rate": horse.order / field * PERCENT,
        "distance_rate": frac * PERCENT,
        "remain_distance": course.distance_m - horse.pos_m,
        "course_distance": course.distance_m,
        "running_style": horse.spec.style,
        "ground_type": _ground_type(course),
        "ground_condition": ground_condition,
        "distance_type": _distance_type(course.distance_m),
        "track_id": track_id if track_id is not None
        else course.track_id,
        "season": season, "weather": weather,
        "post_number": horse.gate, "popularity": horse.spec.popularity,
        "rotation": ROTATION_RIGHT if course.rotation.startswith("右")
        else ROTATION_LEFT,
        "motivation": horse.spec.motivation,
        "is_basis_distance": 1 if int(course.distance_m)
        % BASIS_DISTANCE_M == 0 else 0,
        "is_lastspurt": 1 if horse.spurt_planned
        and horse.pos_m >= horse.spurt_start_m else 0,
        "lastspurt": 1 if horse.spurt_planned
        and horse.pos_m >= horse.spurt_start_m else 0,
        "is_finalcorner": 1 if seg_corner
        and frac >= PHASE_BOUNDS[PHASE_END][0] else 0,
        "is_finalcorner_laterhalf": 1 if seg_corner
        and frac >= (PHASE_BOUNDS[PHASE_END][0] + 1.0) / HALF else 0,
        "corner": corner_no,
        "corner_count": course.corner_count,
        "is_last_straight": 1 if seg_straight
        and frac >= PHASE_BOUNDS[PHASE_END][0] else 0,
        "accumulatetime": time_s, "time": time_s,
        "distance_diff_top_float": leader.pos_m - horse.pos_m,
        "activate_count_heal": horse.fired_heal_count,
        "is_activate_heal_skill": 1 if horse.fired_heal_count else 0,
        "is_activate_any_skill": 1 if horse.fired_skill_ids else 0,
        "succession_skill_count": horse.succession_count,
        "running_style_count_same": style_counts.get(horse.spec.style, 0),
        "running_style_equal_popularity_one": 1 if any(
            h.spec.popularity == 1 and h.spec.style == horse.spec.style
            for h in horses) else 0,
        "distance_diff_top": leader.pos_m - horse.pos_m,
        "distance_diff_rate": (leader.pos_m - horse.pos_m)
        / course.distance_m * PERCENT,
        "bashin_diff_infront": (ahead.pos_m - horse.pos_m) / BASHIN_M
        if ahead else NO_HORSE_BASHIN,
        "bashin_diff_behind": (horse.pos_m - behind.pos_m) / BASHIN_M
        if behind else NO_HORSE_BASHIN,
        "change_order_onetime": horse.change_order_onetime,
        "hp_per": horse.hp / horse.hp_max * PERCENT if horse.hp_max else 0,
        "temptation_count": horse.temptation_count,
        "compete_fight_count": horse.compete_fight_count,
        "activate_count_all": sum(horse.fired_by_phase),
        "activate_count_start": horse.fired_by_phase[0],
        "activate_count_middle": horse.fired_by_phase[1],
        "activate_count_end": horse.fired_by_phase[PHASE_END]
        + horse.fired_by_phase[PHASE_LAST],
        "activate_count_later_half": horse.fired_by_phase[PHASE_END]
        + horse.fired_by_phase[PHASE_LAST],
        "is_activate_other_skill_detail": 1 if others_fired else 0,
        "is_other_character_activate_advantage_skill":
            1 if others_fired else 0,
        "base_speed": horse.base_stat("speed"),
        "base_stamina": horse.base_stat("stamina"),
        "base_power": horse.base_stat("power"),
        "base_guts": horse.base_stat("guts"),
        "base_wiz": horse.base_stat("wisdom"),
        "always": 1,
    }
    if horse._ctx_static is None:
        static = {}
        for style, key in ((STYLE_NIGE, "nige"), (STYLE_SENKO, "senko"),
                           (STYLE_SASHI, "sashi"), (STYLE_OIKOMI, "oikomi")):
            static[f"running_style_count_{key}_otherself"] = sum(
                1 for h in horses if h is not horse and h.spec.style == style)
            static[f"running_style_count_{key}"] = sum(
                1 for h in horses if h.spec.style == style)
        horse._ctx_static = static
    ctx.update(horse._ctx_static)
    ctx.update(horse._spatial)
    return ctx
