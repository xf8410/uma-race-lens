"""独立机制实验求解器；不改原研究分支 simulate 的默认行为。"""
import math

from . import (block, compete_before_spurt, compete_fight, conserve_power,
               lane_move, physics, secure_lead, slope, position_keep,
               skills as skill_layer, spurt, solver as base, stamina_keep,
               stamina_limit, temptation)
from .constants import (EPS, LANE_SPACING, MAX_TIME_FACTOR, PHASE_END,
                        SECTION_COUNT, STAMINA_KEEP_COEF_CANDIDATE,
                        TICK_SECONDS, WISDOM_SECTION_DIVISOR, PERCENT)
from .horse import HorseState
from .rng import Rng


def simulate(params, course, specs, seed=0, skill_table=None, sample=False,
             ground_condition=1, season=1, track_id=None, weather=1,
             enable_compete_fight=True, enable_extra=True,
             enable_conserve_power=True, enable_stamina_limit=True,
             enable_lane_move=False, enable_slope=True,
             stamina_limit_trigger="max_spurt_speed",
             # 贤さ突破候选默认开【候选未定版，2026-12-27 用户批准；
             # 1000场消融 raw/floor MAE 1.5812→1.4917、命中407→415】
             enable_wiz_limit_break=True, wiz_limit_break_mode="raw",
             wiz_limit_break_alignment="floor",
             # 绿修复候选子集默认开【候选未定版】：mixed_green/
             # ground_separate/extra_power/wiz_aptitude_order；
             # lot_green/random_lot/team_course_bonus 保持关（见
             # docs/GREEN-FIX-20261227.md 逐项归因与缺口）
             green_fixes=skill_layer.GREEN_FIXES_CANDIDATE,
             # 取位 type8（旧候选公式已证伪、事件量约真实1/3）与
             # 持久力温存 StaminaKeep type9（两段式 need 候选）：
             # 候选默认开【未定版，2026-12-27 本地1000场四组消融：
             # 同开 MAE 1.4722→1.4470、命中417→419、Spearman不降，
             # SK精确率79.9%/召回74.8%；CI待账单恢复补跑】
             enable_compete_before_spurt=True,
             enable_stamina_keep=True,
             stamina_keep_coef=STAMINA_KEEP_COEF_CANDIDATE,
             # 取位 type8 新方向候选默认开【未定版，2026-12-27
             # 本地1000场消融：MAE 1.4470→1.4001、事件31017 vs
             # 真实31924、精确率95.3%/召回95.9%，命中419→412
             # 明示；CI待账单恢复补跑】；"old" 为已证伪对照。
             # 领先确保 type10 新候选 MAE 退化（长距离显著），
             # 开关默认关禁止升默认。fast 未接入三机制。
             compete_before_spurt_formula="new",
             enable_secure_lead=True,  # 候选默认开（定额消耗，2026-12-28全量消融合法，未定版）
             secure_lead_formula="new",
             course_type_bonus=None,
             # 条件键补全（2026-12-27 审计 50 键）：语义实证组
             # 默认开、推断组候选默认关，见 skills 开关组与报告
             condition_keys=skill_layer.CONDITION_KEYS_DEFAULT,
             # 位置保持纵向修正候选默认开【未定版，2026-12-28
             # 40场间距门全过+全量1000场配对-0.0251/命中432；
             # pace_up锁存间距崩塌保持关，fast未接入】：
             # 逃SpeedUp/Overtake + pace_down锁存(continue读法)
             enable_pm_speedup=True, enable_pm_overtake=True,
             pm_latch_down="continue",
             race_grade=0, is_dirtgrade=0):
    """原研究求解器 + 默认关闭的积蓄脚力、耐力胜负、变道独立开关。"""
    rng = Rng(seed)
    _pm_flags = dict(speedup=enable_pm_speedup,
                     overtake=enable_pm_overtake,
                     latch_down=pm_latch_down is not None,
                     latch_up=False,
                     latch_mode=pm_latch_down or "exit")
    distance_m = course.distance_m
    distance_type = base._distance_type(distance_m)
    base_ms = physics.base_speed(params, distance_m)
    events, samples, unknown_keys = [], [], set()
    ground_key = "_groundModifierParamTurf" \
        if base._ground_type(course) == 1 else "_groundModifierParamDirt"
    ground_mod = params.get(f"{ground_key}.Array.{ground_condition - 1}")
    horses = []
    for index, spec in enumerate(specs):
        state = HorseState(spec=spec, index=index, gate=index + 1)
        state.lane = index * LANE_SPACING
        state.velocity = params.num("StartSpeed")
        state.start_delay_s = rng.uniform(
            index, "start_delay", 0, 0.0, params.num("startDelayMax"))
        if skill_table and spec.skill_ids:
            skill_layer.prepare_horse(
                params, state, course, skill_table,
                base._static_ctx(state, course, ground_condition, season,
                                 track_id, weather,
                                 condition_keys=condition_keys,
                                 race_grade=race_grade,
                                 is_dirtgrade=is_dirtgrade,
                                 field_skill_ids=[sid for sp in specs
                                                  for sid in sp.skill_ids],
                                 field_chara_ids=[sp.chara_id
                                                  for sp in specs
                                                  if sp.chara_id]),
                rng, unknown_keys,
                green_fixes=green_fixes,
                condition_keys=condition_keys)
        else:
            state.green_fixes = frozenset(green_fixes)
            state.condition_keys = frozenset(condition_keys)
        if course_type_bonus:
            state.course_bonus = dict(course_type_bonus)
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
        horses.append(state)
    max_time_s = distance_m / base_ms * MAX_TIME_FACTOR
    tick = 0
    ranked = sorted(horses, key=base._rank_key)
    for rank, horse in enumerate(ranked, start=1):
        horse.order = rank
    while tick * TICK_SECONDS < max_time_s \
            and not all(h.finished for h in horses):
        tick += 1
        time_s = tick * TICK_SECONDS
        ranked = sorted(horses, key=base._rank_key)
        for rank, horse in enumerate(ranked, start=1):
            horse.prev_order = horse.order or rank
            horse.order = rank
            if "change_order_sign" in condition_keys:
                horse.change_order_onetime = horse.order - horse.prev_order
            else:
                horse.change_order_onetime = horse.prev_order - horse.order
            base._update_condition_counters(horse, course, len(horses))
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
                    * math.log10(max(1.0, wiz / WISDOM_SECTION_DIVISOR)) / PERCENT
                lo = hi + params.num(
                    "BasetTargetSpeed.BaseTargetSpeedRandomMinusVal1") / PERCENT
                horse.section_random_ms = base_ms * rng.uniform(
                    horse.index, "section_random", section, lo, hi)
            base._update_spatial(params, horse, horses, ranked)
            temptation.update(params, horse, section, time_s, rng, tick, events)
            position_keep.update(params, horse, horses, section, distance_m,
                                 time_s, rng, tick, flags=_pm_flags)
            if enable_compete_fight:
                compete_fight.update(params, horse, horses, course, time_s, events)
            if enable_slope:
                horse.slope_per = course.slope_at(horse.pos_m)
                slope.update_down_slope_mode(
                    params, horse, horse.slope_per, time_s, rng)
            if skill_table and horse.spec.skill_ids:
                ctx = base._skill_ctx(horse, horses, ranked, course, phase,
                                      section, time_s, ground_condition, season,
                                      track_id, weather,
                                      race_grade=race_grade,
                                      is_dirtgrade=is_dirtgrade)
                skill_layer.check_and_fire(
                    params, horse, horses, ctx, skill_table, distance_m,
                    time_s, rng, tick, events, unknown_keys,
                    wiz_limit_break=(
                        {"mode": wiz_limit_break_mode,
                         "alignment": wiz_limit_break_alignment}
                        if enable_wiz_limit_break else None))
            if enable_stamina_keep:
                stamina_keep.update(
                    params, horse, distance_m, base_ms, section, time_s,
                    tick, rng, events, stamina_keep_coef)
            if enable_compete_before_spurt:
                compete_before_spurt.update(
                    params, horse, horses, distance_m, section, time_s,
                    tick, rng, events, formula=compete_before_spurt_formula,
                    suppressed=horse.stamina_keep_active)
            if enable_secure_lead:
                secure_lead.update(
                    params, horse, horses, distance_m, section, time_s,
                    tick, rng, events, formula=secure_lead_formula)
            move_dt = min(TICK_SECONDS, time_s - horse.start_delay_s)
            if move_dt > 0:
                if enable_conserve_power:
                    conserve_power.update(params, horse, distance_m, move_dt)
                active.append((horse, phase, move_dt))
        targets = []
        for horse, phase, move_dt in active:
            if phase >= PHASE_END and not horse.spurt_planned:
                spurt.plan(params, horse, distance_m, base_ms, rng, tick)
            if enable_conserve_power and horse.spurt_planned \
                    and horse.pos_m >= horse.spurt_start_m:
                conserve_power.release(params, horse, distance_m, distance_type,
                                       time_s, events)
            if enable_stamina_limit:
                stamina_limit.update(params, horse, distance_m, rng,
                                     time_s, events,
                                     trigger=stamina_limit_trigger)
            if enable_extra:
                base._update_extra(params, horse)
            speed_bonus, accel_bonus = skill_layer.effect_totals(horse, time_s)
            if enable_compete_fight:
                speed_bonus += compete_fight.target_speed_bonus(params, horse)
                accel_bonus += compete_fight.accel_bonus(params, horse)
            if enable_compete_before_spurt:
                speed_bonus += compete_before_spurt.target_speed_bonus(horse)
            if enable_secure_lead:
                speed_bonus += secure_lead.target_speed_bonus(horse)
            if enable_conserve_power:
                accel_bonus += conserve_power.accel_bonus(horse, time_s)
            if enable_stamina_limit:
                speed_bonus += stamina_limit.target_speed_bonus(horse)
            if enable_slope:
                speed_bonus += slope.target_speed_add(
                    params, horse, horse.slope_per)
            target = base._target_speed(params, horse, base_ms, phase, speed_bonus)
            blocker, gap_m = block.front_blocker(params, horse, horses)
            horse.blocked_by = blocker.index if blocker else -1
            if blocker is not None:
                target = min(target, block.speed_cap_ms(
                    params, horse, blocker, gap_m))
            targets.append((horse, phase, move_dt, target, accel_bonus))
        for horse, phase, move_dt, target, accel_bonus in targets:
            base._integrate_velocity(params, horse, target, phase, base_ms,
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
            if horse.blocked_by >= 0:
                horse.blocked_ticks += 1
            if enable_lane_move and not horse.finished:
                lane_move.update(params, horse, horses, phase,
                                 distance_m, move_dt)
        ranked = sorted(horses, key=base._rank_key)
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
    ranked = sorted(horses, key=base._rank_key)
    return {
        "course_id": course.course_id, "distance_m": distance_m, "seed": seed,
        "params_version": params.version,
        "enable_compete_fight": enable_compete_fight,
        "enable_extra": enable_extra,
        "enable_conserve_power": enable_conserve_power,
        "enable_stamina_limit": enable_stamina_limit,
        "enable_lane_move": enable_lane_move,
        "enable_slope": enable_slope,
        "stamina_limit_trigger": stamina_limit_trigger,
        "enable_wiz_limit_break": enable_wiz_limit_break,
        "wiz_limit_break_mode": wiz_limit_break_mode,
        "wiz_limit_break_alignment": wiz_limit_break_alignment,
        "green_fixes": sorted(green_fixes),
        "condition_keys": sorted(condition_keys),
        "enable_compete_before_spurt": enable_compete_before_spurt,
        "compete_before_spurt_formula": compete_before_spurt_formula,
        "secure_lead_formula": secure_lead_formula,
        "enable_secure_lead": enable_secure_lead,
        "enable_stamina_keep": enable_stamina_keep,
        "stamina_keep_coef": stamina_keep_coef,
        "results": [{"order": rank, "name": h.spec.name,
                     "finish_time_s": h.finish_time_s, "hp_left": h.hp,
                     "max_velocity": h.max_velocity,
                     "spurt_start_m": h.spurt_start_m,
                     "extra_active": h.extra_active,
                     "compete_fight_count": h.compete_fight_count,
                     "compete_bs_count": h.compete_bs_count,
                     "compete_bs_sk_suppressed_checks":
                         h.compete_bs_sk_suppressed_checks,
                     "secure_lead_count": h.secure_lead_count,
                     "stamina_keep_count": h.stamina_keep_count,
                     "stamina_limit_count": h.stamina_limit_count,
                     "stamina_limit_add": h.stamina_limit_add,
                     "stamina_limit_input": h.stamina_limit_input,
                     "stamina_limit_random_coef": h.stamina_limit_random_coef,
                     "conserve_release_count": h.conserve_release_count,
                     "conserve_duration_s": h.conserve_duration_s,
                     "conserve_gauge": h.conserve_gauge,
                     "lane": h.lane, "blocked_ticks": h.blocked_ticks,
                     "down_slope_count": h.down_slope_count,
                     "wiz_limit_break_count": h.wiz_limit_break_count,
                     "wiz_limit_break_boost_total":
                         h.wiz_limit_break_boost_total,
                     "wiz_limit_break_input": h.wiz_limit_break_input,
                     "skills_fired": sorted(h.fired_skill_ids),
                     "passive_skills": sorted(h.passive_skill_ids)}
                    for rank, h in enumerate(ranked, start=1)],
        "events": events, "samples": samples,
        "unknown_condition_keys": sorted(unknown_keys),
    }
