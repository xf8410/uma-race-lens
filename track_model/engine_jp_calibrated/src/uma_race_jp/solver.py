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
from .constants import (ABROAD_TRACK_IDS, BADSTART_DELAY_S,
                        BASIS_DISTANCE_M, BASHIN_M, BEHIND_IN_LANE_GAP,
                        DISTANCE_TYPE_LIMITS,
                        DISTANCE_TYPE_LONG, EPS, FURLONG_M,
                        GOODSTART_DELAY_S, GROUND_DIRT, GROUND_TURF,
                        HALF, LANE_SPACING, LANE_TYPE_INSIDE_MAX,
                        LASTSPURT_FULL, MAX_TIME_FACTOR,
                        MOVE_LANE_IN, MOVE_LANE_OUT, NO_HORSE_BASHIN,
                        ORDER_RATE_CONTINUE_KEYS,
                        LASTSPURT_FULL_START_RATE_MAX,
                        ORDER_RATE_CONTINUE_LATCH_S,
                        OTHER_ADVANTAGE_WINDOW_S, PHASE_KEYS, PHASE_LAST,
                        PHASE_MIDDLE,
                        ROTATION_LEFT, ROTATION_RIGHT, SLOPE_DOWN,
                        SLOPE_FLAT, SLOPE_UP, STRAIGHT_FRONT_BACK,
                        STRAIGHT_FRONT_HOME, STYLE_NIGE,
                        STYLE_OIKOMI, STYLE_SASHI, STYLE_SENKO,
                        OVERTAKE_GAP_MAX_M,
                        OVERTAKE_GAP_MIN_M, PERCENT, PHASE_BOUNDS, PHASE_END,
                        SECTION_COUNT, SQUARE_EXPONENT, START_FLOOR_AFTER_S,
                        TICK_SECONDS, VIEWER_ABSENT_REMAIN_M,
                        VISIBLE_FRONT_M, VISIBLE_LANE_GAP,
                        WISDOM_SECTION_DIVISOR)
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


def _course_meta_ctx(horse, course, track_id, race_grade, is_dirtgrade):
    """比赛/赛道元数据条件键（course_meta 组）。grade/is_dirtgrade
    由调用方传入（默认 0=未知不猜）；is_abroad/is_tight_track 按
    track_id 实读/候选表；fan_count/is_exist_chara_id 在动态 ctx
    补全（静态结算时 is_exist_chara_id 需全场名单，此处只给本马）。"""
    tid = track_id if track_id is not None else course.track_id
    return {
        "grade": race_grade,
        "is_dirtgrade": is_dirtgrade,
        "is_abroad": 1 if tid in ABROAD_TRACK_IDS else 0,
        "is_tight_track": course.tight_track,
        "fan_count": horse.spec.fan_count,
    }


def _static_ctx(horse, course, ground_condition, season, track_id=None,
                weather=1, condition_keys=frozenset(), race_grade=0,
                is_dirtgrade=0, field_skill_ids=None,
                field_chara_ids=None):
    """开赛静态条件（绿技能结算用）。"""
    ctx = {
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
    ctx["corner_count"] = course.corner_count
    if "course_meta" in condition_keys:
        ctx.update(_course_meta_ctx(horse, course, track_id,
                                    race_grade, is_dirtgrade))
        if field_chara_ids is not None:
            ctx["is_exist_chara_id"] = frozenset(field_chara_ids)
    if "counters" in condition_keys and field_skill_ids is not None:
        ctx["is_exist_skill_id"] = frozenset(field_skill_ids)
    return ctx


def simulate(params, course, specs, seed=0, skill_table=None, sample=False,
             ground_condition=1, season=1, track_id=None, weather=1,
             enable_compete_fight=True, enable_extra=True, enable_slope=False,
             green_fixes=frozenset(), course_type_bonus=None,
             condition_keys=skill_layer.CONDITION_KEYS_DEFAULT,
             race_grade=0, is_dirtgrade=0):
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
                            track_id, weather,
                            condition_keys=condition_keys,
                            race_grade=race_grade,
                            is_dirtgrade=is_dirtgrade,
                            field_skill_ids=[sid for sp in specs
                                             for sid in sp.skill_ids],
                            field_chara_ids=[sp.chara_id for sp in specs
                                             if sp.chara_id]),
                rng, unknown_keys, green_fixes=green_fixes,
                condition_keys=condition_keys)
        else:
            state.green_fixes = frozenset(green_fixes)
            state.condition_keys = frozenset(condition_keys)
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
            # 符号 [验证] 游戏内 order-prev_order（负=超越）；
            # change_order_sign 关时复现旧符号供消融对照
            if "change_order_sign" in condition_keys:
                horse.change_order_onetime = horse.order - horse.prev_order
            else:
                horse.change_order_onetime = horse.prev_order - horse.order
            _update_condition_counters(horse, course, len(horses))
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
                                 track_id, weather,
                                 race_grade=race_grade,
                                 is_dirtgrade=is_dirtgrade)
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
        # change_order_sign 开时不在 tick 末写 order：否则下 tick
        # 开始 prev_order==order、change_order_onetime 恒 0
        # （旧引擎实测 bug，fast 求解器只在 tick 开始赋值）。
        # 关时复现旧口径供消融对照。采样名次用本地 ranked。
        if "change_order_sign" not in condition_keys:
            for rank, horse in enumerate(ranked, start=1):
                horse.order = rank
        if sample:
            samples.append({"time_s": time_s, "horses": [
                {"name": h.spec.name, "pos_m": h.pos_m,
                 "velocity": h.velocity, "hp": h.hp,
                 "order": ranked.index(h) + 1,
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
        "condition_keys": sorted(condition_keys),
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
    upslope = False if phase >= 2 else horse.slope_per > 0  # [单点消融] 终盘/末段关闭上坡加速度系数选择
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


_ORDER_RATE_CONTINUE = ORDER_RATE_CONTINUE_KEYS


def _update_condition_counters(horse, course, field):
    """条件键计数状态（每 tick 排名后调用）。
    change_order_up_*：名次前进（order<prev_order）累计次数，
    按发生时阶段分账（middle=phase1、end_after=phase>=2、
    finalcorner_after=进入最终弯后）[语义实读，计数单位
    一次 tick 名次变化计 1 还是按前进名次数未核实，现按事件计]。
    order_rate_*_continue [强候选]：order_rate 在区间内
    （in: <=阈值、out: >阈值）连续满足达
    ORDER_RATE_CONTINUE_LATCH_S 秒后标志锁存为 1（1000局方向
    实证、锁存形态支持、时长阈值分不出来）。"""
    keys = horse.condition_keys
    if not keys:
        return
    frac = horse.pos_m / course.distance_m
    phase = physics.phase_of(frac)
    if "counters" in keys and horse.order < horse.prev_order:
        if phase == PHASE_MIDDLE:
            horse.order_up_middle += 1
        if phase >= PHASE_END:
            horse.order_up_end_after += 1
        seg_corner = course.is_corner(horse.pos_m)
        if seg_corner and frac >= PHASE_BOUNDS[PHASE_END][0]:
            horse.finalcorner_seen = True
        if horse.finalcorner_seen:
            horse.order_up_finalcorner_after += 1
    elif "counters" in keys and not horse.finalcorner_seen:
        if course.is_corner(horse.pos_m) \
                and frac >= PHASE_BOUNDS[PHASE_END][0]:
            horse.finalcorner_seen = True
    if "order_rate_continue" in keys:
        rate = horse.order / field * PERCENT
        flags = horse.order_rate_continue
        timers = horse.order_rate_continue_timer
        for key, is_in, limit in _ORDER_RATE_CONTINUE:
            if flags.get(key):
                continue
            ok = rate <= limit if is_in else rate > limit
            timers[key] = timers.get(key, 0.0) + TICK_SECONDS \
                if ok else 0.0
            if timers[key] >= ORDER_RATE_CONTINUE_LATCH_S:
                flags[key] = True
    if "lane_vision" in keys:
        delta = horse.lane - horse.prev_lane
        horse.move_lane_dir = MOVE_LANE_OUT if delta > EPS else \
            MOVE_LANE_IN if delta < -EPS else 0
        horse.prev_lane = horse.lane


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
    if "overtake_no_up" in horse.condition_keys:
        # [候选] 追赶前马（overtake 几何成立）且名次未前进的
        # 持续秒；名次前进或脱离追赶几何清零。口径未核实。
        if overtake and horse.order >= horse.prev_order:
            horse.overtake_no_order_up_time += TICK_SECONDS
        else:
            horse.overtake_no_order_up_time = 0.0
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
               ground_condition, season, track_id=None, weather=1,
               race_grade=0, is_dirtgrade=0):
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
    _condition_keys_ctx(ctx, horse, horses, ranked, course, phase,
                        seg_name, seg_straight, track_id,
                        race_grade, is_dirtgrade, time_s)
    return ctx


def _condition_keys_ctx(ctx, horse, horses, ranked, course, phase,
                        seg_name, seg_straight, track_id,
                        race_grade, is_dirtgrade, time_s):
    """条件键补全 ctx（按开关组注入；关的组不注入、登记未知判假，
    复现旧口径）。逐组语义与证据等级见 skills.CONDITION_KEY_GROUPS
    与报告 CONDITION-KEYS-IMPL-20261227。"""
    keys = horse.condition_keys
    if not keys:
        return
    field = len(horses)
    behind = ranked[horse.order] if horse.order < field else None
    if "is_behind_in" in keys:
        ctx["is_behind_in"] = 1 if behind is not None \
            and horse.lane - behind.lane > BEHIND_IN_LANE_GAP else 0
    if "slope_keys" in keys:
        per = course.slope_at(horse.pos_m)
        ctx["slope"] = SLOPE_UP if per > 0 else \
            SLOPE_DOWN if per < 0 else SLOPE_FLAT
    if "lastspurt_full" in keys:
        # [候选] 2=余力充足：1000局发动位置>=冲刺开始 99.89%
        # （n=7266），且冲刺开始率中位 66.8%（最早档）。候选：
        # 已进冲刺且冲刺开始不晚于终盘起点+ε 为 2、已进冲刺
        # 为 1、其余 0。ε 与精确语义未核实，候选默认关。
        if ctx["is_lastspurt"] and horse.spurt_start_m \
                <= course.distance_m \
                * LASTSPURT_FULL_START_RATE_MAX:
            ctx["lastspurt"] = LASTSPURT_FULL
        elif ctx["is_lastspurt"]:
            ctx["lastspurt"] = 1
        else:
            ctx["lastspurt"] = 0
    if "other_advantage" in keys:
        fresh = 0 <= time_s - horse.other_advantage_time_s \
            <= OTHER_ADVANTAGE_WINDOW_S
        ctx["is_other_character_activate_advantage_skill"] = \
            horse.other_advantage_type if fresh else 0
        pop_fresh = 0 <= time_s - horse.popularity_top_time_s \
            <= OTHER_ADVANTAGE_WINDOW_S
        ctx["is_popularity_top_character_activate_advantage_skill"] = \
            -1 if horse.popularity_top_advantage and pop_fresh else 0
    if "start_flags" in keys:
        # [候选] 出闸延迟阈值未核实
        ctx["is_badstart"] = 1 if horse.start_delay_s \
            >= BADSTART_DELAY_S else 0
        ctx["is_goodstart"] = 1 if horse.start_delay_s \
            <= GOODSTART_DELAY_S else 0
    if "counters" in keys:
        ctx["change_order_up_middle"] = horse.order_up_middle
        ctx["change_order_up_end_after"] = horse.order_up_end_after
        ctx["change_order_up_finalcorner_after"] = \
            horse.order_up_finalcorner_after
        ctx["activate_count_end_after"] = \
            horse.fired_by_phase[PHASE_END] \
            + horse.fired_by_phase[PHASE_LAST]
        # 发动「发挥能力」技能数 [候选口径] 绿/被动结算数
        ctx["activate_count_param_skill"] = horse.param_skill_count
        if not horse.spec.team_id:
            # 无队伍（练习赛 team_id 全 0）计数恒 0，防误触发
            ctx["activate_count_all_team"] = 0
        else:
            ctx["activate_count_all_team"] = sum(
                sum(h.fired_by_phase) for h in horses
                if h.spec.team_id == horse.spec.team_id)
        ctx["is_exist_skill_id"] = frozenset(
            sid for h in horses for sid in h.spec.skill_ids)
    if "order_rate_continue" in keys:
        for key, _, _ in _ORDER_RATE_CONTINUE:
            ctx[key] = 1 if horse.order_rate_continue.get(key) else 0
    if "spatial_keys" in keys:
        ctx["furlong"] = int(horse.pos_m // FURLONG_M)
        on_straight = bool(ctx["is_last_straight"])
        ctx["is_last_straight_onetime"] = 1 if on_straight \
            and not horse.last_straight_seen else 0
        if on_straight:
            horse.last_straight_seen = True
        ctx["is_run_at_full_speed"] = 1 if horse.extra_active else 0
        ctx["is_temptation"] = 1 if horse.temptation else 0
        behind_t = infront_t = 0
        style_t = {STYLE_NIGE: 0, STYLE_SENKO: 0,
                   STYLE_SASHI: 0, STYLE_OIKOMI: 0}
        for other in horses:
            if other is horse or not other.temptation:
                continue
            style_t[other.spec.style] = \
                style_t.get(other.spec.style, 0) + 1
            if other.pos_m < horse.pos_m:
                behind_t += 1
            elif other.pos_m > horse.pos_m:
                infront_t += 1
        ctx["temptation_opponent_count_behind"] = behind_t
        ctx["temptation_opponent_count_infront"] = infront_t
        ctx["running_style_temptation_opponent_count_nige"] = \
            style_t[STYLE_NIGE]
        ctx["running_style_temptation_opponent_count_senko"] = \
            style_t[STYLE_SENKO]
        ctx["running_style_temptation_opponent_count_sashi"] = \
            style_t[STYLE_SASHI]
        ctx["running_style_temptation_opponent_count_oikomi"] = \
            style_t[STYLE_OIKOMI]
        ctx["running_style_count_same_rate"] = \
            ctx["running_style_count_same"] / field * PERCENT
    if "lane_vision" in keys:
        ctx["lane_type"] = 0 if horse.lane <= LANE_TYPE_INSIDE_MAX else 1
        ctx["is_move_lane"] = horse.move_lane_dir
        ctx["visiblehorse"] = sum(
            1 for other in horses if other is not horse
            and 0 < other.pos_m - horse.pos_m <= VISIBLE_FRONT_M
            and abs(other.lane - horse.lane) <= VISIBLE_LANE_GAP)
        if seg_name == "直線1":
            ctx["straight_front_type"] = STRAIGHT_FRONT_HOME
        elif seg_name == "直線2":
            ctx["straight_front_type"] = STRAIGHT_FRONT_BACK
        else:
            ctx["straight_front_type"] = 0
    if "overtake_no_up" in keys:
        ctx["overtake_target_no_order_up_time"] = \
            horse.overtake_no_order_up_time
    if "course_meta" in keys:
        ctx.update(_course_meta_ctx(horse, course, track_id,
                                    race_grade, is_dirtgrade))
        ctx["is_exist_chara_id"] = frozenset(
            h.spec.chara_id for h in horses if h.spec.chara_id)
        # [候选] 玩家马剩余距离（722 ViewerId 类名实读，选马
        # 规则未定）；无玩家马标记时哨兵恒假
        viewer = next((h for h in horses if h.spec.is_player), None)
        ctx["remain_distance_viewer_id"] = \
            course.distance_m - viewer.pos_m if viewer is not None \
            else VIEWER_ABSENT_REMAIN_M
