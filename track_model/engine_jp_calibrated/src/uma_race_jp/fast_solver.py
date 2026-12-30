"""Numba 整 tick + 技能条件字节码快速路径（2026-12-27 提速第二/三轮）。

语义与 solver.simulate 逐项对齐：tick 主循环整体进 njit；技能条件编译
为扁平字节码 (term 数组 + group 偏移)，ctx 为 float64 数组按 key_idx
直读。随机数在 njit 内复刻 Rng 的 sha256 分流
（seed:horse:purpose:counter），同种子逐场结果应与 Python 版逐位一致
（黄金哈希验证）。
第三轮 setup 模板缓存：同构型（spec 全字段 + course/params/skill_table
对象 + ground/season/weather/track_id）只构建一次模板——派生常数 D/S、
F/I/B 初值、G、封堵候选、技能字节码（含 lot 未通过分支，kernel 以
b_active 跳过，与分支不存在等价）、绿结算结果、未知键静态集全部缓存；
每场只注入种子相关量：start_delay（绿倍率逐个连乘保浮点序）、焦躁
赛段、智力检定 lot、随机区抽取（抽取规格缓存、按本场种子重抽，
绝不缓存抽中值）。模板构建走 Python 原 setup 路径保证口径。
不支持 sample 采样；缓冲区溢出时回退 Python 版，保证正确性优先。
2026-12-27 接入贤さ突破+绿修复候选子集（与实验求解器默认口径一致，
候选未定版）：绿结算走 prepare_horse 同路径进模板（wiz_aptitude_order/
mixed_green/ground_separate 在 setup 层生效，extra_power 在 kernel 全开
段生效）；贤さ增幅按分支×阶段在模板预计算（入参智力开赛恒定），
kernel 发动时对正值 27/22 效果乘 (1+boost)，与 skills.check_and_fire
同式。变道仍只在实验求解器（净退化默认关）。
2026-12-27 接入 StaminaKeep 两段式 + 取位 type8 新公式（候选默认
开）与领先 type10 新候选（默认关），开关/公式与实验求解器同名
同默认，逐场对账见 FAST-SK-COMPETE-20261227.md。
2026-12-27 接入积蓄 type6+耐力 type7（候选未定版，开关与实验
求解器同名同默认关、显式同开逐场等价；系数模板预计算、kernel
判定；分支 perf/fast-conserve-stamina-20261227 移植到 SK/type8
口径，状态索引重映射 F31-41/I31-33/B12-20、事件 8/9）。
2026-12-28 接新口径：条件键默认五组+既有实证组、位置保持纵向修正
（speedup/overtake + pace_down continue 锁存）、type10 新触发结构
（旧对称门候选已证伪，新结构为方向非对称候选，非官方公式；HP 为
单次定额）均与实验求解器同名同默认并逐场对账；默认关闭的
lane_vision/overtake_no_up 组仍走未知键，变道仍只在实验求解器。
tick 末重写 order 仅在 change_order_sign 关闭（旧口径消融）时执行。
"""
import math
from collections import OrderedDict

import numpy as np
from numba import njit

from . import (compete_before_spurt as cbs_mod,
               conserve_power as conserve_mod, physics,
               secure_lead as sl_mod, skills as skill_layer,
               slope as slope_mod, spurt,
               stamina_limit as stamina_mod, temptation,
               wiz_limit_break as wiz_mod)
from .constants import (APTITUDE_SPEED, APTITUDE_STYLE_WIZ,
                        BASIS_DISTANCE_M, BASHIN_M,
                        CONSERVE_CUTOFF_SECTION, CONSERVE_GAIN_INTERVAL_S,
                        CONSERVE_MODE_NORMAL, CONSERVE_MODE_PACE_DOWN,
                        CONSERVE_MODE_RUSHING, CONSERVE_POWER_THRESHOLD,
                        CONSERVE_SECTION_COUNT, DISTANCE_TYPE_LIMITS,
                        DISTANCE_TYPE_LONG, EPS, GROUND_DIRT, GROUND_TURF,
                        HALF, LANE_SPACING, MAX_TIME_FACTOR, NO_HORSE_BASHIN,
                        PERCENT, PHASE_BOUNDS, PHASE_END, PHASE_LAST_INDEX,
                        QUARTER, RANDOM_ZONE_M, ROTATION_LEFT,
                        ROTATION_RIGHT, SECTION_COUNT,
                        COMPETE_BS_FAR_PROBABILITY,
                        COMPETE_BS_NEAR_PROBABILITY,
                        COMPETE_LEAD_CHECK_TICKS,
                        SECURE_LEAD_GATE_POINTS,
                        SECURE_LEAD_TRIGGER_P0,
                        SECURE_LEAD_BEHIND_BASE_MULT,
                        SECURE_LEAD_BEHIND_COEF_MULT,
                        SECURE_LEAD_BEHIND_OFFSET_M,
                        SECURE_LEAD_BEHIND_SIGMOID_WIDTH_M,
                        BEHIND_IN_LANE_GAP, BADSTART_DELAY_S,
                        GOODSTART_DELAY_S, LASTSPURT_FULL,
                        OTHER_ADVANTAGE_WINDOW_S,
                        ORDER_RATE_CONTINUE_LATCH_S,
                        LASTSPURT_FULL_START_RATE_MAX,
                        ABROAD_TRACK_IDS, TIGHT_TRACK_IDS,
                        VIEWER_ABSENT_REMAIN_M, SLOPE_UP, SLOPE_DOWN,
                        STAMINA_KEEP_COEF_CANDIDATE,
                        STAMINA_KEEP_NOTICE_HIGH_WIZ,
                        STAMINA_KEEP_NOTICE_LOW_WIZ,
                        STAMINA_KEEP_WIZ_THRESHOLD,
                        STAMINA_LIMIT_PROBABILITY_SCALE,
                        STAMINA_LIMIT_THRESHOLD,
                        STAMINA_LIMIT_VALUE_SCALE,
                        TEMPTATION_VAL_DIVISOR, TICK_SECONDS,
                        WISDOM_LOG_COEF)
from .horse import HorseState
from .rng import Rng
from .solver import (_derived_constants, _distance_type, _ground_type,
                     _rank_key, _static_ctx, simulate as _simulate_py)

CTX_KEYS = [
    "phase", "section", "phase_firsthalf", "phase_laterhalf",
    "phase_firstquarter", "order", "order_rate", "distance_rate",
    "remain_distance", "course_distance", "running_style", "ground_type",
    "ground_condition", "distance_type", "track_id", "season", "weather",
    "post_number", "popularity", "rotation", "motivation",
    "is_basis_distance", "is_lastspurt", "lastspurt", "is_finalcorner",
    "is_finalcorner_laterhalf", "corner", "corner_count", "is_last_straight",
    "accumulatetime", "time", "distance_diff_top_float",
    "activate_count_heal", "is_activate_heal_skill",
    "is_activate_any_skill", "succession_skill_count",
    "running_style_count_same", "running_style_equal_popularity_one",
    "distance_diff_top", "distance_diff_rate", "bashin_diff_infront",
    "bashin_diff_behind", "change_order_onetime", "hp_per",
    "temptation_count", "compete_fight_count", "activate_count_all",
    "activate_count_start", "activate_count_middle", "activate_count_end",
    "activate_count_later_half", "is_activate_other_skill_detail",
    "is_other_character_activate_advantage_skill", "base_speed",
    "base_stamina", "base_power", "base_guts", "base_wiz", "always",
    "running_style_count_nige_otherself", "running_style_count_nige",
    "running_style_count_senko_otherself", "running_style_count_senko",
    "running_style_count_sashi_otherself", "running_style_count_sashi",
    "running_style_count_oikomi_otherself", "running_style_count_oikomi",
    "blocked_front", "blocked_front_continuetime",
    "blocked_side_continuetime", "infront_near_lane_time",
    "behind_near_lane_time", "behind_near_lane_time_set1", "is_overtake",
    "overtake_target_time", "near_count", "near_infront_count",
    "is_surrounded",
    # 条件键补全（2026-12-28 接入：默认五组+既有实证组）
    "is_behind_in", "is_badstart", "is_goodstart",
    "order_rate_in20_continue", "order_rate_in40_continue",
    "order_rate_in50_continue", "order_rate_in80_continue",
    "order_rate_out20_continue", "order_rate_out40_continue",
    "order_rate_out50_continue", "order_rate_out70_continue",
    "change_order_up_middle", "change_order_up_end_after",
    "change_order_up_finalcorner_after", "activate_count_end_after",
    "activate_count_param_skill", "activate_count_all_team",
    "slope", "furlong", "is_last_straight_onetime",
    "is_run_at_full_speed", "is_temptation",
    "temptation_opponent_count_behind",
    "temptation_opponent_count_infront",
    "running_style_temptation_opponent_count_nige",
    "running_style_temptation_opponent_count_senko",
    "running_style_temptation_opponent_count_sashi",
    "running_style_temptation_opponent_count_oikomi",
    "running_style_count_same_rate",
    "grade", "is_dirtgrade", "is_abroad", "is_tight_track",
    "fan_count", "is_other_character_activate_advantage_skill",
    "is_popularity_top_character_activate_advantage_skill",
    "remain_distance_viewer_id",
]
_CTX_IDX = {k: i for i, k in enumerate(CTX_KEYS)}

_PARAM_KEYS = [
    "Block.FrontBlockDistanceGap", "Block.FrontBlockLaneGap",
    "Block.FrontBlockMaxSpeedRateMin", "Block.FrontBlockMaxSpeedRateMax",
    "Block.SideBlockDistanceGap", "Block.SideBlockLaneGap",
    "Near.DistanceThreshold", "Near.LaneDistanceThreshold",
    "Surrounded.DistanceGap2", "Surrounded.LaneGapAbs2",
    "Surrounded.DistanceGapAbs1", "Surrounded.LaneGap1",
    "Skill.InfrontHorseNearDistance", "Skill.InfrontHorseNearLaneDistance",
    "Skill.BehindHorseNearDistance", "Skill.BehindHorseNearLaneDistance",
    None, None,  # 16,17 set1 Distance/LaneDistance（dict 取）
    "Temptation.TemptationEndCheckTime", "Temptation.TemptationForceEndTime",
    "Temptation.TemptationEndPer", "Temptation.SashiToNigePer",
    "Temptation.OikomiToNigePer", "Temptation.OikomiToSenkoPer",
    "PositionKeep.PositionKeepStartSection",
    "PositionKeep.PositionKeepEndSection",
    "PositionKeep.PositionKeepCheckIntervalSec",
    "PositionKeep.PositionKeepPaseBaseDistance",
    "PositionKeep.PositionKeepPaseBaseDistanceCoef",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMinSenko",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMaxSenko",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMinSashi",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMaxSashi",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMinOikomi",
    "PositionKeep.PositionKeepPaseUpDownDistanceDiffMaxOikomi",
    "PositionKeep.PositionKeepPaseUpStartPerVal1",
    "PositionKeep.PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle",
    "PositionKeep.PositionKeepPaseDownBaseTargetSpeedMultiply",
    "PositionKeep.PositionKeepPaseUpBaseTargetSpeedMultiply",
    "CompeteFight.HpPer2", "CompeteFight.DistanceGap",
    "CompeteFight.LaneGap", "CompeteFight.SpeedGap",
    "CompeteFight.TargetOrderPer", "CompeteFight.TargetContinueTime",
    "CompeteFight.TargetContinueDistance", "CompeteFight.HpPer",
    "Slope.UpSlopeAddSpeedVal1", "Slope.DownSlopeAddSpeedVal1",
    "Slope.DownSlopeAddSpeedVal2", "Slope.DownSlopeAddSpeedEndPer",
    "Slope.DownSlopeAddSpeedStartWizRate",
    "ExtraTargetSpeed.ExtraTargetSpeedStartParam",
    "ExtraTargetSpeed.ExtraTargetSpeedMaxParam",
    "ExtraTargetSpeed.ExtraTargetSpeedStartFoundation",
    "ExtraTargetSpeed.ExtraTargetSpeedMaxFoundation",
    "ExtraTargetSpeed.ExtraAccelSuppressCoef",
    "ExtraTargetSpeed.ExtraAccelExponent",
    "Skill.AbilityTimeDivideDistance", "Skill.CoolDownTimeDivideDistance",
    "declRateStart", "declRateMiddle", "declRateEnd",
    "DeclRatePositionKeepPaseDown", "declRateHpZero", "declBase",
    "LastSpurtDistanceGoalBuffer", "lastSpurtSpeedDelta",
    "lastSpurtStep2PerVal1", "lastSpurtStep2PerVal2",
    "BasetTargetSpeed.BaseTargetSpeedRandomMinusVal2",
    "BasetTargetSpeed.BaseTargetSpeedRandomMinusVal1",
    "ExtraTargetSpeed.ExtraTargetRawSpeedParam",   # 72 extra_power 门槛
    "ExtraTargetSpeed.ExtraPowerAdjustCoef",       # 73 extra_power 系数
    "CompeteFight.AddParam1Coef1", "CompeteFight.AddParam1Coef2",
    "CompeteFight.AddParam1Coef3", "CompeteFight.AddParam2Coef1",
    "CompeteFight.AddParam2Coef2", "CompeteFight.AddParam2Coef3",
    "LastSpurtTargetSpeedGutsCoef1", "LastSpurtTargetSpeedGutsPow",
    "LastSpurtTargetSpeedGutsCoef2", "lastSpurtBaseTargetSpeedAddCoef",
    "baseTargetSpeedCoef", "AccelPowCoefSqrt", "addSpeedParamCoef",
    # 87+ SK/type8/type10（2026-12-27 接入）
    "Hp.SpeedGapParam1", "Hp.HpDecBase", "Hp.SpeedGapParam1Pow",
    "Hp.HpGutsCoef", "Hp.HpGutsCoefSqrt",                       # 87-91
    "CompeteBeforeSpurt.CompeteBeforeSpurtStartSection",
    "CompeteBeforeSpurt.CompeteBeforeSpurtEndSection",
    "CompeteBeforeSpurt.CompeteBeforeSpurtCheckIntervalSec",
    "CompeteBeforeSpurt.CompeteBeforeSpurtActiveSec",
    "CompeteBeforeSpurt.CompeteBeforeSpurtCoolDownSec",
    "CompeteBeforeSpurt.CompeteBeforeSpurtNearDistanceForward",
    "CompeteBeforeSpurt.CompeteBeforeSpurtNearDistanceBackward",
    "CompeteBeforeSpurt.CompeteBeforeSpurtCoefOfNearCharaNumCoef",
    "CompeteBeforeSpurt.CompeteBeforeSpurtStaminaKeepCheckNoticePerCoef",
    "CompeteBeforeSpurt.CompeteBeforeSpurtStaminaKeepWizDivisor",
    "CompeteBeforeSpurt.CompeteBeforeSpurtStaminaKeepWizExponent",
    "CompeteBeforeSpurt.CompeteBeforeSpurtStaminaKeepRandomRangeMin",
    "CompeteBeforeSpurt.CompeteBeforeSpurtStaminaKeepRandomRangeMax",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpCoef",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpPowDivisor",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpPowExponent",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpPowCoef",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpGutsDivisor",
    "CompeteBeforeSpurt.CompeteBeforeSpurtSpeedUpGutsExponent",  # 92-110
    "SecureLead.SecureLeadStartSection",
    "SecureLead.SecureLeadEndSection",
    "SecureLead.SecureLeadCheckIntervalSec",
    "SecureLead.SecureLeadActiveSec",
    "SecureLead.SecureLeadCoolDownSec",
    "SecureLead.SecureLeadPerCoef",
    "SecureLead.SecureLeadSpeedUpCoef",
    "SecureLead.SecureLeadSpeedUpGutsDivisor",
    "SecureLead.SecureLeadSpeedUpGutsExponent",                 # 111-119
]
_OPS = {">=": 0, "<=": 1, "==": 2, "!=": 3, ">": 4, "<": 5}
# term kind: 0 ctx / 1 unknown / 2 random zone / 3 full_speed / 4 const /
# 5 detail 集合
_PURPOSES = ["section_random", "temptation_style", "temptation_end",
             "pk_pace", "down_slope_mode", "spurt_pick",
             "stamina_keep_notice", "compete_bs_roll",
             "compete_bs_stamina_keep", "secure_lead_roll",
             "stamina_limit_table", "stamina_limit_coef",
             "pk_speed_up", "pk_overtake"]
_PURPOSE_BYTES = np.zeros((len(_PURPOSES), 24), dtype=np.uint8)
_PURPOSE_LEN = np.zeros(len(_PURPOSES), dtype=np.int64)
for _i, _p in enumerate(_PURPOSES):
    _b = _p.encode()
    _PURPOSE_BYTES[_i, :len(_b)] = list(_b)
    _PURPOSE_LEN[_i] = len(_b)

MAX_EFFECTS = 2048
MAX_EVENTS = 8192


# ---------------- njit: sha256 分流随机 ----------------
@njit(cache=True)
def _rotr(x, n):
    return np.uint32(((x >> np.uint32(n)) | (x << np.uint32(32 - n)))
                     & np.uint64(4294967295))


@njit(cache=True)
def _sha_random(seed, horse_index, purpose_code, counter,
                purpose_bytes, purpose_len):
    msg = np.zeros(128, dtype=np.uint8)
    pos = 0
    # seed 十进制（可负）
    val = seed
    if val < 0:
        msg[pos] = np.uint8(45)
        pos += 1
        val = -val
    digits = np.zeros(20, dtype=np.uint8)
    nd = 0
    if val == 0:
        digits[0] = np.uint8(48)
        nd = 1
    while val > 0:
        digits[nd] = np.uint8(48 + val % 10)
        nd += 1
        val //= 10
    for i in range(nd - 1, -1, -1):
        msg[pos] = digits[i]
        pos += 1
    msg[pos] = np.uint8(58)
    pos += 1
    for part in range(3):
        if part == 0:
            v = horse_index
            if v < 0:
                msg[pos] = np.uint8(45)
                pos += 1
                v = -v
            nd = 0
            if v == 0:
                digits[0] = np.uint8(48)
                nd = 1
            while v > 0:
                digits[nd] = np.uint8(48 + v % 10)
                nd += 1
                v //= 10
            for i in range(nd - 1, -1, -1):
                msg[pos] = digits[i]
                pos += 1
        elif part == 1:
            for i in range(purpose_len[purpose_code]):
                msg[pos] = purpose_bytes[purpose_code, i]
                pos += 1
        else:
            v = counter
            if v < 0:
                msg[pos] = np.uint8(45)
                pos += 1
                v = -v
            nd = 0
            if v == 0:
                digits[0] = np.uint8(48)
                nd = 1
            while v > 0:
                digits[nd] = np.uint8(48 + v % 10)
                nd += 1
                v //= 10
            for i in range(nd - 1, -1, -1):
                msg[pos] = digits[i]
                pos += 1
        if part < 2:
            msg[pos] = np.uint8(58)
            pos += 1
    # sha256 padding
    bit_len = pos * 8
    msg[pos] = np.uint8(0x80)
    total = ((pos + 9 + 63) // 64) * 64
    for i in range(8):
        msg[total - 1 - i] = np.uint8((bit_len >> (8 * i)) & 0xFF)
    h = np.zeros(8, dtype=np.uint32)
    h[0] = np.uint32(0x6a09e667); h[1] = np.uint32(0xbb67ae85)
    h[2] = np.uint32(0x3c6ef372); h[3] = np.uint32(0xa54ff53a)
    h[4] = np.uint32(0x510e527f); h[5] = np.uint32(0x9b05688c)
    h[6] = np.uint32(0x1f83d9ab); h[7] = np.uint32(0x5be0cd19)
    k = np.zeros(64, dtype=np.uint32)
    k[0]=np.uint32(0x428a2f98);k[1]=np.uint32(0x71374491);k[2]=np.uint32(0xb5c0fbcf);k[3]=np.uint32(0xe9b5dba5)
    k[4]=np.uint32(0x3956c25b);k[5]=np.uint32(0x59f111f1);k[6]=np.uint32(0x923f82a4);k[7]=np.uint32(0xab1c5ed5)
    k[8]=np.uint32(0xd807aa98);k[9]=np.uint32(0x12835b01);k[10]=np.uint32(0x243185be);k[11]=np.uint32(0x550c7dc3)
    k[12]=np.uint32(0x72be5d74);k[13]=np.uint32(0x80deb1fe);k[14]=np.uint32(0x9bdc06a7);k[15]=np.uint32(0xc19bf174)
    k[16]=np.uint32(0xe49b69c1);k[17]=np.uint32(0xefbe4786);k[18]=np.uint32(0x0fc19dc6);k[19]=np.uint32(0x240ca1cc)
    k[20]=np.uint32(0x2de92c6f);k[21]=np.uint32(0x4a7484aa);k[22]=np.uint32(0x5cb0a9dc);k[23]=np.uint32(0x76f988da)
    k[24]=np.uint32(0x983e5152);k[25]=np.uint32(0xa831c66d);k[26]=np.uint32(0xb00327c8);k[27]=np.uint32(0xbf597fc7)
    k[28]=np.uint32(0xc6e00bf3);k[29]=np.uint32(0xd5a79147);k[30]=np.uint32(0x06ca6351);k[31]=np.uint32(0x14292967)
    k[32]=np.uint32(0x27b70a85);k[33]=np.uint32(0x2e1b2138);k[34]=np.uint32(0x4d2c6dfc);k[35]=np.uint32(0x53380d13)
    k[36]=np.uint32(0x650a7354);k[37]=np.uint32(0x766a0abb);k[38]=np.uint32(0x81c2c92e);k[39]=np.uint32(0x92722c85)
    k[40]=np.uint32(0xa2bfe8a1);k[41]=np.uint32(0xa81a664b);k[42]=np.uint32(0xc24b8b70);k[43]=np.uint32(0xc76c51a3)
    k[44]=np.uint32(0xd192e819);k[45]=np.uint32(0xd6990624);k[46]=np.uint32(0xf40e3585);k[47]=np.uint32(0x106aa070)
    k[48]=np.uint32(0x19a4c116);k[49]=np.uint32(0x1e376c08);k[50]=np.uint32(0x2748774c);k[51]=np.uint32(0x34b0bcb5)
    k[52]=np.uint32(0x391c0cb3);k[53]=np.uint32(0x4ed8aa4a);k[54]=np.uint32(0x5b9cca4f);k[55]=np.uint32(0x682e6ff3)
    k[56]=np.uint32(0x748f82ee);k[57]=np.uint32(0x78a5636f);k[58]=np.uint32(0x84c87814);k[59]=np.uint32(0x8cc70208)
    k[60]=np.uint32(0x90befffa);k[61]=np.uint32(0xa4506ceb);k[62]=np.uint32(0xbef9a3f7);k[63]=np.uint32(0xc67178f2)
    w = np.zeros(64, dtype=np.uint32)
    for block in range(total // 64):
        base = block * 64
        for i in range(16):
            j = base + i * 4
            w[i] = (np.uint32(msg[j]) << np.uint32(24)) \
                | (np.uint32(msg[j + 1]) << np.uint32(16)) \
                | (np.uint32(msg[j + 2]) << np.uint32(8)) \
                | np.uint32(msg[j + 3])
        for i in range(16, 64):
            s0 = _rotr(w[i - 15], 7) ^ _rotr(w[i - 15], 18) \
                ^ (w[i - 15] >> np.uint32(3))
            s1 = _rotr(w[i - 2], 17) ^ _rotr(w[i - 2], 19) \
                ^ (w[i - 2] >> np.uint32(10))
            w[i] = np.uint32((np.uint64(w[i - 16]) + s0 + w[i - 7] + s1)
                             & np.uint64(4294967295))
        a, b, c, d = h[0], h[1], h[2], h[3]
        e, f, g, hh = h[4], h[5], h[6], h[7]
        for i in range(64):
            s1 = _rotr(e, 6) ^ _rotr(e, 11) ^ _rotr(e, 25)
            ch = (e & f) ^ ((~e) & g)
            t1 = np.uint32((np.uint64(hh) + s1 + ch + k[i] + w[i])
                           & np.uint64(4294967295))
            s0 = _rotr(a, 2) ^ _rotr(a, 13) ^ _rotr(a, 22)
            maj = (a & b) ^ (a & c) ^ (b & c)
            t2 = np.uint32((np.uint64(s0) + maj)
                           & np.uint64(4294967295))
            hh = g; g = f; f = e
            e = np.uint32((np.uint64(d) + t1) & np.uint64(4294967295))
            d = c; c = b; b = a
            a = np.uint32((np.uint64(t1) + t2) & np.uint64(4294967295))
        h[0] = np.uint32((np.uint64(h[0]) + a) & np.uint64(4294967295))
        h[1] = np.uint32((np.uint64(h[1]) + b) & np.uint64(4294967295))
        h[2] = np.uint32((np.uint64(h[2]) + c) & np.uint64(4294967295))
        h[3] = np.uint32((np.uint64(h[3]) + d) & np.uint64(4294967295))
        h[4] = np.uint32((np.uint64(h[4]) + e) & np.uint64(4294967295))
        h[5] = np.uint32((np.uint64(h[5]) + f) & np.uint64(4294967295))
        h[6] = np.uint32((np.uint64(h[6]) + g) & np.uint64(4294967295))
        h[7] = np.uint32((np.uint64(h[7]) + hh) & np.uint64(4294967295))
    u = (np.uint64(h[0]) << np.uint64(32)) | np.uint64(h[1])
    return np.float64(u) / np.float64(18446744073709551616.0)


@njit(cache=True)
def _compare(actual, op, expected):
    if op == 0:
        return actual >= expected
    if op == 1:
        return actual <= expected
    if op == 2:
        return actual == expected
    if op == 3:
        return actual != expected
    if op == 4:
        return actual > expected
    return actual < expected


@njit(cache=True)
def _eval_groups(gs, ge, g_ts, g_te, t_kind, t_key, t_op, t_neg,
                 t_unknown, t_zone_s, t_zone_e, t_value, t_const,
                 t_zone_value, z_a, z_b, ctx, pos_m, extra_active,
                 detail_mask, used_any, used_b1, h, unknown_flags):
    if gs >= ge:
        return True
    for g in range(gs, ge):
        ok = True
        for t in range(g_ts[g], g_te[g]):
            kind = t_kind[t]
            if kind == 1:
                unknown_flags[t_unknown[t]] = True
                ok = False
                break
            if kind == 5:
                v = t_value[t]
                if t_op[t] == 2:
                    hit = v == int(v) and 1 <= int(v) <= 3 \
                        and (detail_mask >> int(v)) & 1 == 1
                elif t_op[t] == 3:
                    hit = not (v == int(v) and 1 <= int(v) <= 3
                               and (detail_mask >> int(v)) & 1 == 1)
                else:
                    hit = False
            elif kind == 7:
                hit = t_const[t] > 0.5
            elif kind == 6 or kind == 8:
                idx = int(t_const[t])
                if kind == 6:
                    flag_u = bool(used_any[h, idx])
                else:
                    flag_u = bool(used_b1[h, idx])
                if t_op[t] == 2:
                    hit = flag_u
                elif t_op[t] == 3:
                    hit = not flag_u
                else:
                    hit = False
            else:
                if kind == 0:
                    actual = ctx[t_key[t]]
                elif kind == 2:
                    actual = -1.0
                    for zi in range(t_zone_s[t], t_zone_e[t]):
                        if z_a[zi] <= pos_m <= z_b[zi]:
                            actual = t_zone_value[t]
                            break
                elif kind == 3:
                    actual = 1.0 if extra_active else -1.0
                else:
                    actual = t_const[t]
                hit = _compare(actual, t_op[t], t_value[t])
            if t_neg[t]:
                hit = not hit
            if not hit:
                ok = False
                break
        if ok:
            return True
    return False


@njit(cache=True)
def _rank_less(a, b, F, I, B):
    # _rank_key: finished (0, finish) / else (1, -pos, start_delay, gate)
    fa = B[a, 0]
    fb = B[b, 0]
    if fa != fb:
        return fa
    if fa:
        if F[a, 23] != F[b, 23]:
            return F[a, 23] < F[b, 23]
        return a < b
    if F[a, 0] != F[b, 0]:
        return F[a, 0] > F[b, 0]
    if F[a, 7] != F[b, 7]:
        return F[a, 7] < F[b, 7]
    return I[a, 0] < I[b, 0]


@njit(cache=True)
def _sort_ranked(ranked, F, I, B):
    n = ranked.shape[0]
    for i in range(1, n):
        key = ranked[i]
        j = i - 1
        while j >= 0 and _rank_less(key, ranked[j], F, I, B):
            ranked[j + 1] = ranked[j]
            j -= 1
        ranked[j + 1] = key


@njit(cache=True)
def _front_blocker(h, cand_s, cand_e, cand, F, B, P):
    max_gap = P[0]
    lane_gap = P[1]
    best = -1
    best_gap = 0.0
    for ci in range(cand_s, cand_e):
        o = cand[ci]
        if o == h or B[o, 0]:
            continue
        gap = F[o, 0] - F[h, 0]
        if gap <= 0.0 or gap >= max_gap:
            continue
        envelope = lane_gap * (1.0 - 0.6 * gap / max_gap)
        dl = F[o, 1] - F[h, 1]
        if dl < 0.0:
            dl = -dl
        if dl <= envelope:
            if best < 0 or gap < best_gap:
                best = o
                best_gap = gap
    return best, best_gap


@njit(cache=False, inline='never')
def _sk_update(seed, h, n, section, tick, time_s, distance_m, base_ms,
               P, F, I, B, D, sl_base, ev_type, ev_horse, ev_skill,
               ev_branch, ev_time, ev_pos, ev_f, ev_i, ev_n, overflow,
               purpose_bytes,
               purpose_len, enable_sk, sk_coef, enable_t8, t8_new,
               enable_t10, t10_new):
    # StaminaKeep 两段式（stamina_keep.update 镜像）
    if enable_sk:
        healed = I[h, 16] > I[h, 20]
        I[h, 20] = I[h, 16]
        if B[h, 9] and healed:
            B[h, 9] = False
            if ev_n < ev_type.shape[0]:
                ev_type[ev_n] = 5; ev_horse[ev_n] = h
                ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                ev_n += 1
            else:
                overflow = True
            if P[92] <= section <= P[93]:
                I[h, 19] = tick
        if not B[h, 9] and section >= P[92]:
            if I[h, 19] < 0:
                I[h, 19] = tick
            if section <= P[93] and tick >= I[h, 19]:
                I[h, 19] = tick + 31
                I[h, 18] += 1
                if not B[h, 10]:
                    pos = F[h, 0]
                    remain = distance_m - pos
                    if remain < 0.0:
                        remain = 0.0
                    split_m = 2.0 / 3.0 * distance_m
                    mid_end = pos + remain
                    if mid_end > split_m:
                        mid_end = split_m
                    mid_m = mid_end - pos
                    if mid_m < 0.0:
                        mid_m = 0.0
                    end_m = remain - mid_m
                    mid_v = base_ms * D[h, 2]
                    end_v = D[h, 41]
                    need = 0.0
                    if mid_m > 0.0:
                        gap = mid_v - base_ms + P[87]
                        rate = P[88] * gap * gap / P[89]
                        need += mid_m * (rate * F[h, 6]) / mid_v
                    if end_m > 0.0:
                        gap = end_v - base_ms + P[87]
                        rate = P[88] * gap * gap / P[89]
                        guts = D[h, 31]
                        if guts < 1.0:
                            guts = 1.0
                        rate *= 1.0 + P[90] / np.sqrt(
                            P[91] * guts)
                        need += end_m * (rate * F[h, 6]) / end_v
                    q = F[h, 4] / need if need > 0.0 else 1e308
                    if q < sk_coef:
                        prob = P[142] if D[h, 32] < P[141] \
                            else P[143]
                        if _sha_random(seed, h, 6, tick,
                                       purpose_bytes,
                                       purpose_len) < prob:
                            B[h, 9] = True
                            I[h, 17] += 1
                            if ev_n < ev_type.shape[0]:
                                ev_type[ev_n] = 4
                                ev_horse[ev_n] = h
                                ev_skill[ev_n] = 0
                                ev_branch[ev_n] = 0
                                ev_time[ev_n] = time_s
                                ev_pos[ev_n] = F[h, 0]
                                ev_f[ev_n, 0] = q
                                ev_f[ev_n, 1] = sk_coef
                                ev_f[ev_n, 2] = prob
                                ev_i[ev_n, 0] = section
                                ev_n += 1
                            else:
                                overflow = True
    return ev_n, overflow


@njit(cache=False, inline='never')
def _t8_update(seed, h, n, section, tick, time_s, distance_m, base_ms,
               P, F, I, B, D, sl_base, ev_type, ev_horse, ev_skill,
               ev_branch, ev_time, ev_pos, ev_f, ev_i, ev_n, overflow,
               purpose_bytes,
               purpose_len, enable_sk, sk_coef, enable_t8, t8_new,
               enable_t10, t10_new):
    # 取位 type8（compete_before_spurt.update 镜像）
    if enable_t8:
        if t8_new:
            if B[h, 10] and tick >= I[h, 23]:
                B[h, 10] = False
            if P[92] <= section <= P[93]:
                if I[h, 22] < 0:
                    I[h, 40] = tick  # 诊断：进入11段的31-tick网格锚点
                    I[h, 22] = tick
                if tick >= I[h, 22]:
                    # 网格推进算术式：while 版触发本机 numba
                    # LLVM __udivti3 段错误（2026-12-27 实测）
                    I[h, 22] += (int((tick - I[h, 22]) / 31.0) + 1) * 31
                    if tick >= I[h, 24]:
                        if B[h, 9]:
                            I[h, 25] += 1
                        else:
                            near = 0
                            same = 0
                            top_pos = F[h, 0]
                            for o in range(n):
                                if F[o, 0] > top_pos:
                                    top_pos = F[o, 0]
                                if o == h or B[o, 0]:
                                    continue
                                delta = F[o, 0] - F[h, 0]
                                if -P[98] <= delta <= P[97]:
                                    near += 1
                                    if I[o, 1] == I[h, 1]:
                                        same += 1
                            gap_top = top_pos - F[h, 0]
                            # [单点候选] 长距离far阈值统一为0；非官方公式
                            threshold = 0.0 if distance_m > 2400.0 else D[h, 46]
                            far = gap_top > threshold
                            if far:
                                prob = P[120]
                            else:
                                ni = near if near < 5 else 5
                                prob = P[121 + ni]
                            if prob > 0.0 and _sha_random(
                                    seed, h, 7, tick,
                                    purpose_bytes,
                                    purpose_len) < prob:
                                I[h, 23] = tick + 31
                                I[h, 24] = tick + 46
                                B[h, 10] = True
                                I[h, 21] += 1
                                power = D[h, 30]
                                if power < 1.0:
                                    power = 1.0
                                guts = D[h, 31]
                                if guts < 1.0:
                                    guts = 1.0
                                bonus = P[105] * (
                                    (power / P[106]) ** P[107]
                                    * P[108]
                                    + (guts / P[109]) ** P[110]) \
                                    * D[h, 47]
                                F[h, 25] = bonus
                                nv = F[h, 4] - D[h, 48]
                                F[h, 4] = nv if nv > 0.0 else 0.0
                                if ev_n < ev_type.shape[0]:
                                    ev_type[ev_n] = 6
                                    ev_horse[ev_n] = h
                                    ev_time[ev_n] = time_s
                                    ev_pos[ev_n] = F[h, 0]
                                    ev_f[ev_n, 0] = bonus
                                    ev_f[ev_n, 1] = D[h, 48]
                                    ev_f[ev_n, 2] = prob
                                    ev_f[ev_n, 3] = gap_top
                                    rem = distance_m - F[h, 0]
                                    if rem < 1e-9:
                                        rem = 1e-9
                                    ev_f[ev_n, 4] = F[h, 4] / rem
                                    ev_i[ev_n, 0] = section
                                    ev_i[ev_n, 1] = near
                                    ev_i[ev_n, 2] = same
                                    ev_i[ev_n, 3] = 1 if far else 2
                                    ev_n += 1
                                else:
                                    overflow = True
        else:
            if B[h, 10] and time_s >= F[h, 28] - 1e-9:
                B[h, 10] = False
            if P[92] <= section <= P[93] \
                    and time_s >= F[h, 27] - 1e-9:
                F[h, 27] = time_s + P[94]
                if not B[h, 9]:
                    near = 0
                    same = 0
                    top_pos = F[h, 0]
                    for o in range(n):
                        if F[o, 0] > top_pos:
                            top_pos = F[o, 0]
                        if o == h or B[o, 0]:
                            continue
                        delta = F[o, 0] - F[h, 0]
                        if -P[98] <= delta <= P[97]:
                            near += 1
                            if I[o, 1] == I[h, 1]:
                                same += 1
                    gap_top = top_pos - F[h, 0]
                    far = gap_top > D[h, 46]
                    if far or near > 0:
                        wiz = D[h, 32]
                        if wiz < 1.0:
                            wiz = 1.0
                        scale = (wiz / P[101]) ** P[102]
                        roll = P[103] + (P[104] - P[103]) \
                            * _sha_random(seed, h, 8, tick,
                                          purpose_bytes,
                                          purpose_len)
                        threshold = P[100] * scale * roll
                        hp_ok = True
                        if F[h, 5] > 0.0:
                            hp_ok = F[h, 4] / F[h, 5] * 100.0 \
                                >= threshold
                        prob = P[99] / 1000.0
                        if prob > 1.0:
                            prob = 1.0
                        if hp_ok and _sha_random(
                                seed, h, 7, tick, purpose_bytes,
                                purpose_len) < prob:
                            F[h, 28] = time_s + P[95]
                            F[h, 27] = time_s + P[95] + P[96]
                            B[h, 10] = True
                            I[h, 21] += 1
                            power = D[h, 30]
                            if power < 1.0:
                                power = 1.0
                            guts = D[h, 31]
                            if guts < 1.0:
                                guts = 1.0
                            bonus = P[105] * (
                                (power / P[106]) ** P[107] * P[108]
                                + (guts / P[109]) ** P[110]) \
                                * D[h, 47]
                            F[h, 25] = bonus
                            nv = F[h, 4] - D[h, 48]
                            F[h, 4] = nv if nv > 0.0 else 0.0
                            if ev_n < ev_type.shape[0]:
                                ev_type[ev_n] = 6
                                ev_horse[ev_n] = h
                                ev_time[ev_n] = time_s
                                ev_pos[ev_n] = F[h, 0]
                                ev_f[ev_n, 0] = bonus
                                ev_f[ev_n, 1] = D[h, 48]
                                ev_f[ev_n, 2] = prob
                                ev_f[ev_n, 3] = gap_top
                                rem = distance_m - F[h, 0]
                                if rem < 1e-9:
                                    rem = 1e-9
                                ev_f[ev_n, 4] = F[h, 4] / rem
                                ev_i[ev_n, 0] = section
                                ev_i[ev_n, 1] = near
                                ev_i[ev_n, 2] = same
                                ev_i[ev_n, 3] = 0
                                ev_n += 1
                            else:
                                overflow = True
    return ev_n, overflow


@njit(cache=False, inline='never')
def _t10_update(seed, h, n, section, tick, time_s, distance_m, base_ms,
               P, F, I, B, D, sl_base, ev_type, ev_horse, ev_skill,
               ev_branch, ev_time, ev_pos, ev_f, ev_i, ev_n, overflow,
               purpose_bytes,
               purpose_len, enable_sk, sk_coef, enable_t8, t8_new,
               enable_t10, t10_new):
    # 领先确保 type10（secure_lead.update 镜像）
    if enable_t10:
        if t10_new:
            if B[h, 11] and tick >= I[h, 28]:
                B[h, 11] = False
            if P[111] <= section <= P[112]:
                if I[h, 27] < 0:
                    I[h, 27] = tick
                if tick >= I[h, 27]:
                    I[h, 27] += (int((tick - I[h, 27]) / 31.0) + 1) * 31
                    if tick >= I[h, 29]:
                        best_ahead = -1.0
                        ahead_gap = 0.0
                        ahead_ratio = 0.0
                        ahead_base = 0.0
                        best_behind_prob = -1.0
                        behind_gap = 0.0
                        behind_ratio = 0.0
                        behind_base = 0.0
                        coef_p = P[144] * (distance_m + P[145])
                        for o in range(n):
                            if o == h or B[o, 0]:
                                continue
                            base = sl_base[h, o]
                            if base <= 0.0:
                                continue
                            signed = F[h, 0] - F[o, 0]
                            if signed < 0.0:
                                gap = -signed
                                ratio = gap / base
                                if best_ahead < 0.0 \
                                        or gap < ahead_gap:
                                    best_ahead = 1.0
                                    ahead_gap = gap
                                    ahead_ratio = ratio
                                    ahead_base = base
                            else:
                                thr = P[159] * base \
                                    + P[160] * coef_p + P[161]
                                z = (thr - signed) / P[162]
                                if z < -30.0:
                                    z = -30.0
                                if z > 30.0:
                                    z = 30.0
                                pr = P[158] / (1.0 + np.exp(-z))
                                if best_behind_prob < 0.0 \
                                        or pr > best_behind_prob:
                                    best_behind_prob = pr
                                    behind_gap = signed
                                    behind_ratio = signed / base
                                    behind_base = base
                        opp_ahead = False
                        found_sl = False
                        prob = 0.0
                        best_gap = 0.0
                        best_ratio = 0.0
                        best_base = 0.0
                        if best_ahead > 0.0:
                            opp_ahead = True
                            found_sl = True
                            prob = P[158]
                            best_gap = ahead_gap
                            best_ratio = ahead_ratio
                            best_base = ahead_base
                        elif best_behind_prob >= 0.0:
                            found_sl = True
                            prob = best_behind_prob
                            best_gap = behind_gap
                            best_ratio = behind_ratio
                            best_base = behind_base
                        if found_sl:
                            if prob > 0.0 and _sha_random(
                                    seed, h, 9, tick,
                                    purpose_bytes,
                                    purpose_len) < prob:
                                I[h, 28] = tick + 31
                                I[h, 29] = tick + 46
                                B[h, 11] = True
                                I[h, 26] += 1
                                guts = D[h, 31]
                                if guts < 1.0:
                                    guts = 1.0
                                bonus = P[117] * (
                                    guts / P[118]) ** P[119] \
                                    * D[h, 49]
                                F[h, 26] = bonus
                                nv = F[h, 4] - D[h, 50]
                                F[h, 4] = nv if nv > 0.0 else 0.0
                                top_pos = F[h, 0]
                                for o in range(n):
                                    if F[o, 0] > top_pos:
                                        top_pos = F[o, 0]
                                if ev_n < ev_type.shape[0]:
                                    ev_type[ev_n] = 7
                                    ev_horse[ev_n] = h
                                    ev_time[ev_n] = time_s
                                    ev_pos[ev_n] = F[h, 0]
                                    ev_f[ev_n, 0] = bonus
                                    ev_f[ev_n, 1] = D[h, 50]
                                    ev_f[ev_n, 2] = prob
                                    ev_f[ev_n, 3] = top_pos \
                                        - F[h, 0]
                                    ev_f[ev_n, 4] = best_gap
                                    ev_f[ev_n, 5] = best_ratio
                                    ev_f[ev_n, 6] = best_base
                                    ev_i[ev_n, 0] = section
                                    ev_i[ev_n, 3] = 1
                                    ev_i[ev_n, 2] = 1 if opp_ahead else 0
                                    ev_i[ev_n, 1] = 1 if B[h, 9] else 0
                                    ev_n += 1
                                else:
                                    overflow = True
        else:
            if B[h, 11] and time_s >= F[h, 30] - 1e-9:
                B[h, 11] = False
            if P[111] <= section <= P[112] \
                    and time_s >= F[h, 29] - 1e-9:
                F[h, 29] = time_s + P[113]
                best_gap = -1.0
                for o in range(n):
                    if o == h or B[o, 0]:
                        continue
                    gap = F[h, 0] - F[o, 0]
                    if gap <= 0.0:
                        continue
                    base = sl_base[h, o]
                    if base <= 0.0:
                        continue
                    threshold = base + P[144] * (
                        distance_m + P[145])
                    if gap < threshold and (
                            best_gap < 0.0 or gap < best_gap):
                        best_gap = gap
                prob = P[116] / 100.0
                if prob > 1.0:
                    prob = 1.0
                if best_gap >= 0.0 and _sha_random(
                        seed, h, 9, tick, purpose_bytes,
                        purpose_len) < prob:
                    F[h, 30] = time_s + P[114]
                    F[h, 29] = time_s + P[114] + P[115]
                    B[h, 11] = True
                    I[h, 26] += 1
                    guts = D[h, 31]
                    if guts < 1.0:
                        guts = 1.0
                    bonus = P[117] * (guts / P[118]) ** P[119] \
                        * D[h, 49]
                    F[h, 26] = bonus
                    nv = F[h, 4] - D[h, 50]
                    F[h, 4] = nv if nv > 0.0 else 0.0
                    top_pos = F[h, 0]
                    for o in range(n):
                        if F[o, 0] > top_pos:
                            top_pos = F[o, 0]
                    if ev_n < ev_type.shape[0]:
                        ev_type[ev_n] = 7
                        ev_horse[ev_n] = h
                        ev_time[ev_n] = time_s
                        ev_pos[ev_n] = F[h, 0]
                        ev_f[ev_n, 0] = bonus
                        ev_f[ev_n, 1] = D[h, 50]
                        ev_f[ev_n, 2] = prob
                        ev_f[ev_n, 3] = top_pos - F[h, 0]
                        ev_f[ev_n, 4] = best_gap
                        ev_f[ev_n, 5] = -1.0
                        ev_f[ev_n, 6] = 0.0
                        ev_i[ev_n, 0] = section
                        ev_i[ev_n, 2] = 0
                        ev_i[ev_n, 3] = 0
                        ev_i[ev_n, 1] = 1 if B[h, 9] else 0
                        ev_n += 1
                    else:
                        overflow = True
    return ev_n, overflow


@njit(cache=False, inline='never')
def _sk_t8_t10(seed, h, n, section, tick, time_s, distance_m, base_ms,
               P, F, I, B, D, sl_base, ev_type, ev_horse, ev_skill,
               ev_branch, ev_time, ev_pos, ev_f, ev_i, ev_n, overflow,
               purpose_bytes,
               purpose_len, enable_sk, sk_coef, enable_t8, t8_new,
               enable_t10, t10_new):
    ev_n, overflow = _sk_update(
        seed, h, n, section, tick, time_s, distance_m, base_ms, P, F, I,
        B, D, sl_base, ev_type, ev_horse, ev_skill, ev_branch, ev_time,
        ev_pos, ev_f, ev_i, ev_n, overflow, purpose_bytes, purpose_len,
        enable_sk, sk_coef, enable_t8, t8_new, enable_t10, t10_new)
    ev_n, overflow = _t8_update(
        seed, h, n, section, tick, time_s, distance_m, base_ms, P, F, I,
        B, D, sl_base, ev_type, ev_horse, ev_skill, ev_branch, ev_time,
        ev_pos, ev_f, ev_i, ev_n, overflow, purpose_bytes, purpose_len,
        enable_sk, sk_coef, enable_t8, t8_new, enable_t10, t10_new)
    ev_n, overflow = _t10_update(
        seed, h, n, section, tick, time_s, distance_m, base_ms, P, F, I,
        B, D, sl_base, ev_type, ev_horse, ev_skill, ev_branch, ev_time,
        ev_pos, ev_f, ev_i, ev_n, overflow, purpose_bytes, purpose_len,
        enable_sk, sk_coef, enable_t8, t8_new, enable_t10, t10_new)
    return ev_n, overflow


@njit(cache=True)
def _kernel(seed, P, G, F, I, B, D, S, bounds, iv_corner, iv_straight,
            iv_corner_no, slopes, cand, cand_off, plan_off,
            b_skill_idx, b_branch_no, b_skill_id, b_duration, b_cooldown,
            b_zone_lo, b_zone_hi, b_pre_gs, b_pre_ge, b_cond_gs, b_cond_ge,
            b_eff_s, b_eff_e, b_active, g_ts, g_te, t_kind, t_key, t_op,
            t_neg,
            t_unknown, t_zone_s, t_zone_e, t_value, t_const, t_zone_value,
            z_a, z_b, e_kind, e_ttype, e_tvalue, e_value,
            skill_mask, pre_latched, cooldown_until, unknown_flags,
            fired_by_phase, eff_kind, eff_value, eff_until, eff_count,
            ev_type, ev_horse, ev_skill, ev_branch, ev_time, ev_pos, ev_boost,
            ev_f, ev_i, sl_base, mech_coef, st_cum, st_lo, st_hi, st_type,
            b_boost, e_boostable, wiz_count, wiz_total,
            purpose_bytes, purpose_len, enable_compete, enable_extra,
            enable_slope, enable_extra_power, wiz_apt_order,
            enable_sk, sk_coef, enable_t8, t8_new, enable_t10, t10_new,
            used_ids, used_any, used_b1, ck_mask,
            enable_pm_speedup, enable_pm_overtake, pm_latch_down,
            enable_conserve, enable_stamina, stamina_trigger_code):
    n = F.shape[0]
    distance_m = G[0]
    base_ms = G[1]
    tick_s = 1.0 / 15.0
    ranked = np.zeros(n, dtype=np.int64)
    for i in range(n):
        ranked[i] = i
    _sort_ranked(ranked, F, I, B)
    for r in range(n):
        I[ranked[r], 4] = r + 1
    ctx = np.zeros(144, dtype=np.float64)
    active = np.zeros(n, dtype=np.int64)
    active_phase = np.zeros(n, dtype=np.int64)
    active_dt = np.zeros(n, dtype=np.float64)
    targets = np.zeros(n, dtype=np.float64)
    accel_bonuses = np.zeros(n, dtype=np.float64)
    ev_n = 0
    overflow = False
    tick = 0
    while tick * tick_s < G[12]:
        all_finished = True
        for h in range(n):
            if not B[h, 0]:
                all_finished = False
                break
        if all_finished:
            break
        tick += 1
        time_s = tick * tick_s
        for i in range(n):
            ranked[i] = i
        _sort_ranked(ranked, F, I, B)
        for r in range(n):
            h = ranked[r]
            prev = I[h, 4]
            if prev == 0:
                prev = r + 1
            I[h, 5] = prev
            I[h, 4] = r + 1
            if ck_mask & 1:
                # change_order_onetime 符号 [验证] order-prev_order
                # （负=超越）
                I[h, 11] = (r + 1) - prev
            else:
                # 旧口径（消融复现）：prev_order-order，tick末重写 order
                I[h, 11] = prev - (r + 1)
            if ck_mask & 64:
                frac0 = F[h, 0] / distance_m
                ph0 = 0
                if frac0 >= 2.0 / 3.0:
                    ph0 = 2
                    if frac0 >= 5.0 / 6.0:
                        ph0 = 3
                elif frac0 >= 1.0 / 6.0:
                    ph0 = 1
                # course.is_corner(pos)：区间二分
                lo_c = 0
                hi_c = bounds.shape[0]
                while lo_c < hi_c:
                    mid_c = (lo_c + hi_c) // 2
                    if bounds[mid_c] <= F[h, 0]:
                        lo_c = mid_c + 1
                    else:
                        hi_c = mid_c
                seg_c = lo_c - 1
                if seg_c < 0:
                    seg_c = 0
                if seg_c > bounds.shape[0] - 1:
                    seg_c = bounds.shape[0] - 1
                is_corner = bool(iv_corner[seg_c])
                if (r + 1) < prev:
                    if ph0 == 1:
                        I[h, 35] += 1
                    if ph0 >= 2:
                        I[h, 36] += 1
                    if is_corner and frac0 >= 2.0 / 3.0:
                        I[h, 38] = 1
                    if I[h, 38] == 1:
                        I[h, 37] += 1
                elif I[h, 38] == 0:
                    if is_corner and frac0 >= 2.0 / 3.0:
                        I[h, 38] = 1
            if ck_mask & 32:
                rate0 = (r + 1) / n * 100.0
                for kk in range(8):
                    if F[h, 54 + kk] < 0.5:
                        if kk < 4:
                            lim = 20.0 if kk == 0 else \
                                40.0 if kk == 1 else \
                                50.0 if kk == 2 else 80.0
                            ok0 = rate0 <= lim
                        else:
                            lim = 20.0 if kk == 4 else \
                                40.0 if kk == 5 else \
                                50.0 if kk == 6 else 70.0
                            ok0 = rate0 > lim
                        if ok0:
                            F[h, 46 + kk] += tick_s
                        else:
                            F[h, 46 + kk] = 0.0
                        if F[h, 46 + kk] >= P[168] - 1e-12:
                            F[h, 54 + kk] = 1.0
        leader = ranked[0]
        leader_pos = F[leader, 0]
        n_active = 0
        # ---- 第一段
        for h in range(n):
            if B[h, 0]:
                continue
            frac = F[h, 0] / distance_m
            if frac < 1.0 / 6.0:
                phase = 0
            elif frac < 2.0 / 3.0:
                phase = 1
            elif frac < 5.0 / 6.0:
                phase = 2
            else:
                phase = 3
            section = int(frac * 24.0) + 1
            if section > 24:
                section = 24
            if section != I[h, 6]:
                I[h, 6] = section
                wiz = D[h, 32]
                hi = wiz / abs(P[70]) \
                    * np.log10(max(1.0, wiz / 10.0)) / 100.0
                lo = hi + P[71] / 100.0
                r = _sha_random(seed, h, 0, section,
                                purpose_bytes, purpose_len)
                F[h, 8] = base_ms * (lo + (hi - lo) * r)
            blocker = -1
            blocker_gap = 0.0
            if B[h, 7]:
                # 空间更新
                ahead = ranked[I[h, 4] - 2] if I[h, 4] > 1 else -1
                behind = ranked[I[h, 4]] if I[h, 4] < n else -1
                # front_blocker 全场扫描（candidates=None 口径）
                max_gap = P[0]
                lane_gap = P[1]
                best = -1
                best_gap = 0.0
                for o in range(n):
                    if o == h or B[o, 0]:
                        continue
                    gap = F[o, 0] - F[h, 0]
                    if gap <= 0.0 or gap >= max_gap:
                        continue
                    envelope = lane_gap * (1.0 - 0.6 * gap / max_gap)
                    dl = F[o, 1] - F[h, 1]
                    if dl < 0.0:
                        dl = -dl
                    if dl <= envelope and (best < 0 or gap < best_gap):
                        best = o
                        best_gap = gap
                blocker = best
                blocker_gap = best_gap
                pos = F[h, 0]
                lane = F[h, 1]
                side = False
                near_count = 0
                near_infront = 0
                sur_front = False
                sur_back = False
                sur_side = False
                for o in range(n):
                    if o == h or B[o, 0]:
                        continue
                    d = F[o, 0] - pos
                    ad = d if d >= 0.0 else -d
                    dl = F[o, 1] - lane
                    adl = dl if dl >= 0.0 else -dl
                    if ad < P[4] and 0.0 < adl <= P[5]:
                        side = True
                    if ad < P[6] and adl < P[7]:
                        near_count += 1
                        if d > 0.0:
                            near_infront += 1
                    if adl < P[9]:
                        if 0.0 < d < P[8]:
                            sur_front = True
                        elif 0.0 < -d < P[8]:
                            sur_back = True
                    if ad < P[10] and 0.0 < dl < P[11]:
                        sur_side = True
                if I[h, 11] != 0:
                    F[h, 19] = 0.0
                    F[h, 20] = 0.0
                    F[h, 21] = 0.0
                infront_near = False
                if ahead >= 0:
                    dl = F[ahead, 1] - lane
                    if dl < 0.0:
                        dl = -dl
                    infront_near = 0.0 < F[ahead, 0] - pos <= P[12] \
                        and dl < P[13]
                behind_near = False
                behind_set1 = False
                if behind >= 0:
                    dl = F[behind, 1] - lane
                    if dl < 0.0:
                        dl = -dl
                    behind_near = 0.0 < pos - F[behind, 0] <= P[14] \
                        and dl < P[15]
                    behind_set1 = 0.0 < pos - F[behind, 0] <= P[16] \
                        and dl < P[17]
                overtake = ahead >= 0 \
                    and 1.0 <= F[ahead, 0] - pos <= 20.0 \
                    and F[ahead, 2] < F[h, 2]
                F[h, 17] = F[h, 17] + tick_s if blocker >= 0 else 0.0
                F[h, 18] = F[h, 18] + tick_s if side else 0.0
                F[h, 19] = F[h, 19] + tick_s if infront_near else 0.0
                F[h, 20] = F[h, 20] + tick_s if behind_near else 0.0
                F[h, 21] = F[h, 21] + tick_s if behind_set1 else 0.0
                F[h, 22] = F[h, 22] + tick_s if overtake else 0.0
                # spatial ctx 暂存到 ctx 尾部，技能段直接用
                ctx[67] = 1.0 if blocker >= 0 else 0.0
                ctx[68] = F[h, 17]
                ctx[69] = F[h, 18]
                ctx[70] = F[h, 19]
                ctx[71] = F[h, 20]
                ctx[72] = F[h, 21]
                ctx[73] = 1.0 if overtake else 0.0
                ctx[74] = F[h, 22]
                ctx[75] = float(near_count)
                ctx[76] = float(near_infront)
                ctx[77] = 1.0 if (sur_front and sur_back
                                  and sur_side) else 0.0
                # blocker 暂存：借用 targets/accel 数组下标 h
                targets[h] = float(blocker)
                accel_bonuses[h] = blocker_gap
            # 焦躁
            if section == I[h, 7] and not B[h, 1] and F[h, 15] == 0.0:
                B[h, 1] = True
                I[h, 9] += 1
                style = I[h, 1]
                if style <= 2:
                    I[h, 8] = 1
                else:
                    roll = _sha_random(seed, h, 1, 0,
                                       purpose_bytes, purpose_len) * 100.0
                    if style == 3:
                        I[h, 8] = 1 if roll < P[21] else 2
                    elif roll < P[22]:
                        I[h, 8] = 1
                    elif roll < P[22] + P[23]:
                        I[h, 8] = 2
                    else:
                        I[h, 8] = 3
                F[h, 14] = time_s + P[18]
                F[h, 15] = time_s + P[19]
                if ev_n < ev_type.shape[0]:
                    ev_type[ev_n] = 1; ev_horse[ev_n] = h
                    ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                    ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                    ev_n += 1
                else:
                    overflow = True
            if B[h, 1]:
                ended = time_s >= F[h, 15]
                if not ended and time_s >= F[h, 14]:
                    F[h, 14] += P[18]
                    ended = _sha_random(seed, h, 2, tick,
                                        purpose_bytes,
                                        purpose_len) * 100.0 < P[20]
                if ended:
                    B[h, 1] = False
                    if ev_n < ev_type.shape[0]:
                        ev_type[ev_n] = 2; ev_horse[ev_n] = h
                        ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                        ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                        ev_n += 1
                    else:
                        overflow = True
            # 位置保持（镜像 position_keep.update；纵向修正候选默认开）
            # 无逃子集单点盲测：没有逃马时关闭位置保持。
            n_nige_total = 0
            for o in range(n):
                if I[o, 1] == 1:
                    n_nige_total += 1
            if n_nige_total == 0:
                I[h, 14] = 0
            elif not (P[24] <= section <= P[25]):
                I[h, 14] = 0
            elif time_s >= F[h, 13]:
                F[h, 13] = time_s + P[26]
                latched = False
                if pm_latch_down and I[h, 14] == 1 \
                        and section < I[h, 34]:
                    latched = True
                if not latched:
                    marker = -1
                    for o in range(n):
                        if I[o, 1] == 1 and not B[o, 0]:
                            if marker < 0 or F[o, 0] > F[marker, 0]:
                                marker = o
                    if marker < 0:
                        for o in range(n):
                            if not B[o, 0]:
                                if marker < 0 or F[o, 0] > F[marker, 0]:
                                    marker = o
                    if marker < 0:
                        I[h, 14] = 0
                    elif marker == h:
                        triggered = False
                        if enable_pm_speedup and I[h, 1] == 1:
                            has_b = False
                            max_b = -1.0
                            n_nige = 0
                            for o in range(n):
                                if I[o, 1] == 1:
                                    n_nige += 1
                                if o != h and not B[o, 0]:
                                    if not has_b or F[o, 0] > max_b:
                                        max_b = F[o, 0]
                                        has_b = True
                            if has_b:
                                gap_b = F[h, 0] - max_b
                                if D[h, 51] > 0.5:
                                    end_d = P[151]
                                elif n_nige == 1:
                                    end_d = P[150]
                                else:
                                    end_d = P[149]
                                wiz = D[h, 32]
                                success = P[146] * np.log10(
                                    max(1.0, wiz * 0.1) + 1.0)
                                if gap_b < end_d and _sha_random(
                                        seed, h, 12, tick,
                                        purpose_bytes, purpose_len) \
                                        * 100.0 < success:
                                    I[h, 14] = 3
                                    triggered = True
                        if not triggered:
                            I[h, 14] = 0
                    else:
                        gap_m = F[marker, 0] - F[h, 0]
                        style = I[h, 8] if B[h, 1] else I[h, 1]
                        if style == 1:
                            triggered = False
                            if enable_pm_overtake and I[h, 1] == 1 \
                                    and not B[h, 1]:
                                if D[h, 51] > 0.5:
                                    end_d = P[153]
                                else:
                                    end_d = P[152]
                                wiz = D[h, 32]
                                success = P[147] * np.log10(
                                    max(1.0, wiz * 0.1) + 1.0)
                                if gap_m < end_d and _sha_random(
                                        seed, h, 13, tick,
                                        purpose_bytes, purpose_len) \
                                        * 100.0 < success:
                                    I[h, 14] = 4
                                    triggered = True
                            if not triggered:
                                I[h, 14] = 0
                        else:
                            dist_coef = 1.0 + (distance_m - P[27]) * P[28]
                            lo = P[29 + (style - 2) * 2] * dist_coef
                            hi = P[30 + (style - 2) * 2] * dist_coef
                            if gap_m < lo:
                                mode = 1
                            elif gap_m > hi:
                                mode = 2
                            else:
                                mode = 0
                            if mode != 0:
                                wiz = D[h, 32]
                                success = P[35] * np.log10(
                                    max(1.0, wiz * 0.1) + 1.0)
                                if not (_sha_random(seed, h, 3, tick,
                                                    purpose_bytes,
                                                    purpose_len)
                                        * 100.0 < success):
                                    mode = 0
                            I[h, 14] = mode
                            if mode == 1 and pm_latch_down:
                                I[h, 34] = section + int(P[148])
            # 追比
            if enable_compete:
                if B[h, 5]:
                    near_active = False
                    for o in range(n):
                        if o != h and B[o, 5] \
                                and abs(F[o, 0] - F[h, 0]) <= P[45]:
                            near_active = True
                            break
                    if near_active:
                        B[h, 6] = True
                    hp_per = F[h, 4] / F[h, 5] * 100.0 \
                        if F[h, 5] != 0.0 else 0.0
                    if hp_per < P[46] or (B[h, 6] and not near_active):
                        B[h, 5] = False
                        F[h, 16] = 0.0
                elif I[h, 10] == 0:
                    if leader_pos < G[11]:
                        F[h, 16] = 0.0
                    else:
                        hp_per_h = F[h, 4] / F[h, 5] * 100.0 \
                            if F[h, 5] != 0.0 else 0.0
                        has_partner = False
                        if hp_per_h >= P[39]:
                            self_straight = F[h, 0] >= G[11]
                            self_top = I[h, 4] / n * 100.0 <= P[43]
                            for o in range(n):
                                if o == h or B[o, 0]:
                                    continue
                                if I[o, 10] > 0 and not B[o, 5]:
                                    continue
                                hp_o = F[o, 4] / F[o, 5] * 100.0 \
                                    if F[o, 5] != 0.0 else 0.0
                                if hp_o < P[39]:
                                    continue
                                if abs(F[o, 0] - F[h, 0]) >= P[40]:
                                    continue
                                if abs(F[o, 1] - F[h, 1]) >= P[41]:
                                    continue
                                if abs(F[o, 2] - F[h, 2]) >= P[42]:
                                    continue
                                if not self_straight \
                                        and F[o, 0] < G[11]:
                                    continue
                                if not self_top \
                                        and I[o, 4] / n * 100.0 > P[43]:
                                    continue
                                has_partner = True
                                break
                        if has_partner:
                            F[h, 16] += tick_s
                            if F[h, 16] >= P[44] - 1e-9:
                                B[h, 5] = True
                                I[h, 10] += 1
                                F[h, 16] = 0.0
                                if ev_n < ev_type.shape[0]:
                                    ev_type[ev_n] = 3; ev_horse[ev_n] = h
                                    ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                                    ev_time[ev_n] = time_s
                                    ev_pos[ev_n] = F[h, 0]
                                    ev_n += 1
                                else:
                                    overflow = True
                        else:
                            F[h, 16] = 0.0
            # 坡度
            if enable_slope or (ck_mask & 256):
                slope_per = 0.0
                for si in range(slopes.shape[0]):
                    if slopes[si, 0] <= F[h, 0] < slopes[si, 1]:
                        slope_per = slopes[si, 2]
                        break
                F[h, 12] = slope_per
                if not enable_slope:
                    pass
                elif slope_per >= 0.0:
                    B[h, 4] = False
                    F[h, 24] = time_s
                elif time_s >= F[h, 24]:
                    F[h, 24] = time_s + 1.0
                    I[h, 15] += 1
                    roll = _sha_random(seed, h, 4, I[h, 15],
                                       purpose_bytes, purpose_len) * 100.0
                    if B[h, 4]:
                        if roll < P[50]:
                            B[h, 4] = False
                    else:
                        start_per = min(100.0, P[51] * D[h, 32])
                        if roll < start_per:
                            B[h, 4] = True
            # 技能
            if B[h, 7]:
                ahead = ranked[I[h, 4] - 2] if I[h, 4] > 1 else -1
                behind = ranked[I[h, 4]] if I[h, 4] < n else -1
                if phase == 0:
                    pa, pb = 0.0, 1.0 / 6.0
                elif phase == 1:
                    pa, pb = 1.0 / 6.0, 2.0 / 3.0
                elif phase == 2:
                    pa, pb = 2.0 / 3.0, 5.0 / 6.0
                else:
                    pa, pb = 5.0 / 6.0, 1.0
                seg_i = 0
                lo_i, hi_i = 0, bounds.shape[0]
                while lo_i < hi_i:
                    mid = (lo_i + hi_i) // 2
                    if bounds[mid] <= F[h, 0]:
                        lo_i = mid + 1
                    else:
                        hi_i = mid
                seg_i = lo_i - 1
                if seg_i < 0:
                    seg_i = 0
                if seg_i > bounds.shape[0] - 1:
                    seg_i = bounds.shape[0] - 1
                others_fired = False
                for o in range(n):
                    if o != h and B[o, 8]:
                        others_fired = True
                        break
                ctx[0] = float(phase)
                ctx[1] = float(section)
                ctx[2] = float(phase) if frac < (pa + pb) / 2.0 else -1.0
                ctx[3] = float(phase) if frac >= (pa + pb) / 2.0 else -1.0
                ctx[4] = float(phase) \
                    if frac < pa + (pb - pa) / 4.0 else -1.0
                ctx[5] = float(I[h, 4])
                ctx[6] = I[h, 4] / n * 100.0
                ctx[7] = frac * 100.0
                ctx[8] = distance_m - F[h, 0]
                ctx[9] = distance_m
                ctx[10] = float(I[h, 1])
                ctx[11] = G[2]
                ctx[12] = G[3]
                ctx[13] = G[4]
                ctx[14] = G[5]
                ctx[15] = G[6]
                ctx[16] = G[7]
                ctx[17] = float(I[h, 0])
                ctx[18] = float(I[h, 2])
                ctx[19] = G[8]
                ctx[20] = float(I[h, 3])
                ctx[21] = G[9]
                spurt_on = B[h, 2] and F[h, 0] >= F[h, 9]
                ctx[22] = 1.0 if spurt_on else 0.0
                if ck_mask & 4:
                    if spurt_on and F[h, 9] <= distance_m * P[166]:
                        ctx[23] = 2.0
                    elif spurt_on:
                        ctx[23] = 1.0
                    else:
                        ctx[23] = 0.0
                else:
                    ctx[23] = ctx[22]
                ctx[24] = 1.0 if iv_corner[seg_i] \
                    and frac >= 2.0 / 3.0 else 0.0
                ctx[25] = 1.0 if iv_corner[seg_i] \
                    and frac >= (2.0 / 3.0 + 1.0) / 2.0 else 0.0
                ctx[26] = float(iv_corner_no[seg_i])
                ctx[27] = G[10]
                ctx[28] = 1.0 if iv_straight[seg_i] \
                    and frac >= 2.0 / 3.0 else 0.0
                ctx[29] = time_s
                ctx[30] = time_s
                ctx[31] = leader_pos - F[h, 0]
                ctx[32] = float(I[h, 16])
                ctx[33] = 1.0 if I[h, 16] else 0.0
                ctx[34] = 1.0 if B[h, 8] else 0.0
                ctx[35] = float(I[h, 13])
                ctx[36] = S[h, 8]
                ctx[37] = S[h, 9]
                ctx[38] = leader_pos - F[h, 0]
                ctx[39] = (leader_pos - F[h, 0]) / distance_m * 100.0
                ctx[40] = (F[ahead, 0] - F[h, 0]) / 2.5 \
                    if ahead >= 0 else 99.0
                ctx[41] = (F[h, 0] - F[behind, 0]) / 2.5 \
                    if behind >= 0 else 99.0
                ctx[42] = float(I[h, 11])
                ctx[43] = F[h, 4] / F[h, 5] * 100.0 \
                    if F[h, 5] != 0.0 else 0.0
                ctx[44] = float(I[h, 9])
                ctx[45] = float(I[h, 10])
                ctx[46] = float(fired_by_phase[h, 0]
                                + fired_by_phase[h, 1]
                                + fired_by_phase[h, 2]
                                + fired_by_phase[h, 3])
                ctx[47] = float(fired_by_phase[h, 0])
                ctx[48] = float(fired_by_phase[h, 1])
                ctx[49] = float(fired_by_phase[h, 2]
                                + fired_by_phase[h, 3])
                ctx[50] = ctx[49]
                ctx[51] = 1.0 if others_fired else 0.0
                ctx[52] = ctx[51]
                ctx[53] = D[h, 33]
                ctx[54] = D[h, 34]
                ctx[55] = D[h, 35]
                ctx[56] = D[h, 36]
                ctx[57] = D[h, 37]
                ctx[58] = 1.0
                for ci in range(8):
                    ctx[59 + ci] = S[h, ci]
                if ck_mask & 2:
                    ctx[78] = 1.0 if behind >= 0 \
                        and F[h, 1] - F[behind, 1] > P[163] else 0.0
                if ck_mask & 16:
                    ctx[79] = 1.0 if F[h, 7] >= P[164] else 0.0
                    ctx[80] = 1.0 if F[h, 7] <= P[165] else 0.0
                if ck_mask & 32:
                    for kk in range(8):
                        ctx[81 + kk] = 1.0 if F[h, 54 + kk] > 0.5 \
                            else 0.0
                if ck_mask & 64:
                    ctx[89] = float(I[h, 35])
                    ctx[90] = float(I[h, 36])
                    ctx[91] = float(I[h, 37])
                    ctx[92] = float(fired_by_phase[h, 2]
                                    + fired_by_phase[h, 3])
                    ctx[93] = D[h, 52]
                    team_h = I[h, 30]
                    if team_h == 0:
                        ctx[94] = 0.0
                    else:
                        tot_t = 0
                        for o in range(n):
                            if I[o, 30] == team_h:
                                tot_t += fired_by_phase[o, 0] \
                                    + fired_by_phase[o, 1] \
                                    + fired_by_phase[o, 2] \
                                    + fired_by_phase[o, 3]
                        ctx[94] = float(tot_t)
                if ck_mask & 256:
                    ctx[95] = 1.0 if F[h, 12] > 0.0 else \
                        2.0 if F[h, 12] < 0.0 else 0.0
                if ck_mask & 128:
                    ctx[96] = float(int(F[h, 0] // 200.0))
                    on_st = bool(iv_straight[seg_i]) \
                        and frac >= 2.0 / 3.0
                    if on_st and I[h, 39] == 0:
                        I[h, 39] = 1
                        ctx[97] = 1.0
                    else:
                        ctx[97] = 0.0
                    ctx[98] = 1.0 if B[h, 3] else 0.0
                    ctx[99] = 1.0 if B[h, 1] else 0.0
                    tb = 0
                    ti = 0
                    ts1 = 0
                    ts2 = 0
                    ts3 = 0
                    ts4 = 0
                    for o in range(n):
                        if o == h or not B[o, 1]:
                            continue
                        if F[o, 0] < F[h, 0]:
                            tb += 1
                        elif F[o, 0] > F[h, 0]:
                            ti += 1
                        if I[o, 1] == 1:
                            ts1 += 1
                        elif I[o, 1] == 2:
                            ts2 += 1
                        elif I[o, 1] == 3:
                            ts3 += 1
                        elif I[o, 1] == 4:
                            ts4 += 1
                    ctx[100] = float(tb)
                    ctx[101] = float(ti)
                    ctx[102] = float(ts1)
                    ctx[103] = float(ts2)
                    ctx[104] = float(ts3)
                    ctx[105] = float(ts4)
                    ctx[106] = S[h, 8] / n * 100.0
                if ck_mask & 512:
                    ctx[107] = G[32]
                    ctx[108] = G[33]
                    ctx[109] = G[34]
                    ctx[110] = G[35]
                    ctx[111] = D[h, 53]
                    pidx = int(G[36])
                    if pidx >= 0:
                        ctx[114] = distance_m - F[pidx, 0]
                    else:
                        ctx[114] = G[37]
                if ck_mask & 8:
                    fresh = 0.0 <= time_s - F[h, 42] <= P[167]
                    ctx[112] = F[h, 44] if fresh else 0.0
                    fresh2 = 0.0 <= time_s - F[h, 43] <= P[167]
                    if F[h, 45] > 0.5 and fresh2:
                        ctx[113] = -1.0
                    else:
                        ctx[113] = 0.0
                cur_skill = -1
                for bi in range(plan_off[h], plan_off[h + 1]):
                    if not b_active[bi]:
                        # 智力检定未通过：与该分支不存在等价
                        # （不判定、不登记未知键、不设 cur_skill）
                        continue
                    if b_skill_idx[bi] == cur_skill:
                        continue
                    if time_s < cooldown_until[bi]:
                        continue
                    zlo = b_zone_lo[bi]
                    if zlo == zlo and not (zlo <= F[h, 0]
                                           <= b_zone_hi[bi]):
                        continue
                    mask = skill_mask[b_skill_idx[bi]]
                    if b_pre_gs[bi] < b_pre_ge[bi] \
                            and not pre_latched[bi]:
                        if _eval_groups(
                                b_pre_gs[bi], b_pre_ge[bi], g_ts, g_te,
                                t_kind, t_key, t_op, t_neg, t_unknown,
                                t_zone_s, t_zone_e, t_value, t_const,
                                t_zone_value, z_a, z_b, ctx, F[h, 0],
                                B[h, 3], mask, used_any, used_b1, h,
                                unknown_flags):
                            pre_latched[bi] = True
                        else:
                            continue
                    if not _eval_groups(
                            b_cond_gs[bi], b_cond_ge[bi], g_ts, g_te,
                            t_kind, t_key, t_op, t_neg, t_unknown,
                            t_zone_s, t_zone_e, t_value, t_const,
                            t_zone_value, z_a, z_b, ctx, F[h, 0],
                            B[h, 3], mask, used_any, used_b1, h,
                            unknown_flags):
                        continue
                    duration_s = b_duration[bi] * distance_m / P[58]
                    boost = b_boost[bi, phase]
                    if boost > 0.0:
                        for ei in range(b_eff_s[bi], b_eff_e[bi]):
                            if e_boostable[ei] and e_value[ei] > 0.0:
                                wiz_count[h] += 1
                                wiz_total[h] += boost
                                break
                    heal = False
                    adv_type = 0
                    for ei in range(b_eff_s[bi], b_eff_e[bi]):
                        kind = e_kind[ei]
                        value = e_value[ei]
                        if adv_type == 0 and e_value[ei] > 0.0 \
                                and (kind == 9 or kind == 21
                                     or kind == 22 or kind == 27
                                     or kind == 31):
                            adv_type = kind
                        if boost > 0.0 and value > 0.0 and e_boostable[ei]:
                            value = value * (1.0 + boost)
                        if kind == 9 and value > 0.0:
                            heal = True
                        for o in range(n):
                            if e_ttype[ei] == 1:
                                if o != h:
                                    continue
                            elif e_ttype[ei] == 18:
                                if o == h or B[o, 0]:
                                    continue
                                if e_tvalue[ei] != I[o, 1]:
                                    continue
                                if I[h, 30] > 0 and I[h, 30] == I[o, 30]:
                                    continue
                            elif e_ttype[ei] == 9 or e_ttype[ei] == 10:
                                if o == h or B[o, 0]:
                                    continue
                                gap_o = F[o, 0] - F[h, 0]
                                if e_ttype[ei] == 9 and gap_o <= 0.0:
                                    continue
                                if e_ttype[ei] == 10 and gap_o >= 0.0:
                                    continue
                                if gap_o < 0.0:
                                    gap_o = -gap_o
                                nearer = 0
                                for q in range(n):
                                    if q == h or q == o or B[q, 0]:
                                        continue
                                    gap_q = F[q, 0] - F[h, 0]
                                    if e_ttype[ei] == 9 and gap_q <= 0.0:
                                        continue
                                    if e_ttype[ei] == 10 and gap_q >= 0.0:
                                        continue
                                    if gap_q < 0.0:
                                        gap_q = -gap_q
                                    if gap_q < gap_o:
                                        nearer += 1
                                if nearer >= e_tvalue[ei]:
                                    continue
                                if I[h, 30] > 0 and I[h, 30] == I[o, 30]:
                                    continue
                            else:
                                continue
                            if kind == 27 or kind == 31 or kind == 48 \
                                    or kind == 8 or kind == 28:
                                c = eff_count[o]
                                if c < eff_kind.shape[1]:
                                    eff_kind[o, c] = kind
                                    eff_value[o, c] = value
                                    eff_until[o, c] = time_s + duration_s
                                    eff_count[o] = c + 1
                                else:
                                    overflow = True
                            elif kind == 21 or kind == 22:
                                F[o, 2] += value
                            elif kind == 9:
                                nv = F[o, 4] + value * F[o, 5]
                                F[o, 4] = nv if nv > 0.0 else 0.0
                            elif kind == 13:
                                if B[o, 1]:
                                    F[o, 15] += value
                            elif kind >= 1 and kind <= 5 or kind == 32:
                                # 动态属性效果（混合技能未赛前结算分支）：
                                # 与 skills._apply 同口径累加 stat_bonus，
                                # 同步 kernel 读到的派生量；_derived 缓存
                                # 量（加速度/HP/最低速）Python 版亦不更新
                                for si in range(5):
                                    if kind == 32 or si == kind - 1:
                                        dv = value
                                        if si == 4 and not wiz_apt_order:
                                            dv = value * D[o, 45]
                                        D[o, 28 + si] += dv
                                if kind == 1 or kind == 32:
                                    D[o, 38] += value
                                    sb = np.sqrt(P[85] * D[o, 28]) \
                                        * D[o, 43] * P[86]
                                    D[o, 5] += sb - D[o, 44]
                                    D[o, 44] = sb
                                if kind == 3 or kind == 32:
                                    D[o, 42] += value
                                if kind == 1 or kind == 4 or kind == 32:
                                    guts = D[o, 31]
                                    if guts < 1.0:
                                        guts = 1.0
                                    D[o, 39] = P[76] * (P[74] * guts) ** P[75]
                                    D[o, 40] = P[79] * (P[77] * guts) ** P[78]
                                    gt = (P[80] * D[o, 31]) ** P[81] * P[82]
                                    sp = (D[o, 5] + P[83] * base_ms) * P[84] \
                                        + D[o, 44] + gt
                                    D[o, 41] = sp if sp > D[o, 5] else D[o, 5]
                    if (ck_mask & 8) and adv_type != 0:
                        for o in range(n):
                            if o != h:
                                F[o, 44] = float(adv_type)
                                F[o, 42] = time_s
                                if I[h, 2] == 1:
                                    F[o, 45] = 1.0
                                    F[o, 43] = time_s
                    B[h, 8] = True
                    skill_mask[b_skill_idx[bi]] = mask \
                        | (1 << b_branch_no[bi])
                    for ui in range(used_ids.shape[0]):
                        if used_ids[ui] == b_skill_id[bi]:
                            used_any[h, ui] = True
                            if b_branch_no[bi] == 1:
                                used_b1[h, ui] = True
                    cooldown_until[bi] = time_s \
                        + b_cooldown[bi] * distance_m / P[59]
                    fired_by_phase[h, min(phase, 3)] += 1
                    if heal:
                        I[h, 16] += 1
                    if ev_n < ev_type.shape[0]:
                        ev_type[ev_n] = 0; ev_horse[ev_n] = h
                        ev_skill[ev_n] = b_skill_id[bi]
                        ev_branch[ev_n] = b_branch_no[bi]
                        ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                        ev_boost[ev_n] = boost
                        ev_n += 1
                    else:
                        overflow = True
                    cur_skill = b_skill_idx[bi]
            ev_n, overflow = _sk_t8_t10(
                seed, h, n, section, tick, time_s, distance_m, base_ms,
                P, F, I, B, D, sl_base, ev_type, ev_horse, ev_skill,
                ev_branch, ev_time, ev_pos, ev_f, ev_i, ev_n, overflow,
                purpose_bytes,
                purpose_len, enable_sk, sk_coef, enable_t8, t8_new,
                enable_t10, t10_new)
            move_dt = tick_s
            remain_dt = time_s - F[h, 7]
            if remain_dt < move_dt:
                move_dt = remain_dt
            if enable_conserve and move_dt > 0.0:
                # 积蓄 type6 台账（conserve_power.update 同式同序）：
                # F31 gauge/32 gain_elapsed/33 gain_threshold/
                # 34 initial_power/35 previous_rate；B12 has_threshold/
                # 13 has_initial/14 was_blocked/15 was_rushing/
                # 16 rushing_seen/17 cutoff_observed/18 unsupported/
                # 19 released；G14 停积位置/15 焦躁衰减/16 通常增长/
                # 17 放缓增长/18 冷却+间隔；mech_coef[h,0] 跑法系数
                if not B[h, 19] and not B[h, 18] \
                        and not (B[h, 2] and F[h, 0] >= F[h, 9]):
                    if B[h, 12]:
                        F[h, 32] += move_dt
                    accumulating = F[h, 0] < G[14]
                    cons_skip = False
                    if accumulating:
                        power_c = D[h, 42]
                        if power_c <= G[29] or (B[h, 13]
                                                and F[h, 34] != power_c):
                            B[h, 18] = True
                            cons_skip = True
                        elif not B[h, 13]:
                            F[h, 34] = power_c
                            B[h, 13] = True
                            F[h, 32] = 0.0
                            F[h, 33] = G[31]
                            B[h, 12] = True
                    if not cons_skip:
                        if not B[h, 17]:
                            while B[h, 12] and F[h, 32] >= F[h, 33]:
                                F[h, 31] += F[h, 35]
                                F[h, 33] += G[31]
                        if B[h, 1] and not B[h, 15]:
                            F[h, 31] *= G[15]
                            B[h, 16] = True
                        B[h, 15] = B[h, 1]
                        if not accumulating:
                            B[h, 17] = True
                            B[h, 12] = False
                        else:
                            mode_coef = G[17] if I[h, 14] == 1 else G[16]
                            F[h, 35] = mode_coef * mech_coef[h, 0]
                            if I[h, 14] not in (0, 1) or B[h, 1]:
                                B[h, 12] = False
                                B[h, 14] = True
                            elif B[h, 14]:
                                F[h, 32] = 0.0
                                F[h, 33] = G[18]
                                B[h, 12] = True
                                B[h, 14] = False
            if move_dt > 0.0:
                active[n_active] = h
                active_phase[n_active] = phase
                active_dt[n_active] = move_dt
                n_active += 1
        # ---- 第二段
        for ai in range(n_active):
            h = active[ai]
            phase = active_phase[ai]
            if phase >= 2 and not B[h, 2]:
                # 冲刺规划
                remain = distance_m - F[h, 0]
                end_base = D[h, 5]
                budget_m = remain - P[66]
                if budget_m < 0.0:
                    budget_m = 0.0
                gap = end_base - base_ms + D[h, 21]
                rate = D[h, 22] * gap * gap / D[h, 23]
                rate *= D[h, 27]
                cost_pre = rate * F[h, 6] / end_base
                cand_est = np.zeros(1024, dtype=np.float64)
                cand_speed = np.zeros(1024, dtype=np.float64)
                cand_m = np.zeros(1024, dtype=np.float64)
                nc = 0
                speed = D[h, 41]
                while speed >= end_base - 1e-9:
                    gap = speed - base_ms + D[h, 21]
                    rate = D[h, 22] * gap * gap / D[h, 23]
                    rate *= D[h, 27]
                    cost_spurt = rate * F[h, 6] / speed
                    if cost_spurt > cost_pre:
                        spurt_m = (F[h, 4] - cost_pre * budget_m) \
                            / (cost_spurt - cost_pre)
                    else:
                        spurt_m = budget_m
                    spurt_m = min(max(spurt_m, 0.0), budget_m)
                    length_m = spurt_m + P[66] if spurt_m > 0.0 else 0.0
                    est_s = (budget_m - spurt_m) / end_base \
                        + length_m / speed
                    if nc < 1024:
                        cand_est[nc] = est_s
                        cand_speed[nc] = speed
                        cand_m[nc] = spurt_m
                        nc += 1
                    else:
                        overflow = True
                    speed -= P[67]
                for i in range(1, nc):
                    ke, ks, km = cand_est[i], cand_speed[i], cand_m[i]
                    j = i - 1
                    while j >= 0 and (ke < cand_est[j]
                                      or (ke == cand_est[j]
                                          and (ks < cand_speed[j]
                                               or (ks == cand_speed[j]
                                                   and km < cand_m[j])))):
                        cand_est[j + 1] = cand_est[j]
                        cand_speed[j + 1] = cand_speed[j]
                        cand_m[j + 1] = cand_m[j]
                        j -= 1
                    cand_est[j + 1] = ke
                    cand_speed[j + 1] = ks
                    cand_m[j + 1] = km
                pick_per = (P[68] + P[69] * D[h, 32]) / 100.0
                if pick_per >= 1.0:
                    pick = 0
                elif pick_per <= 0.0:
                    pick = nc - 1
                else:
                    unit = _sha_random(seed, h, 5, tick,
                                       purpose_bytes, purpose_len)
                    pick = int(np.log1p(-unit) / np.log1p(-pick_per))
                    if pick > nc - 1:
                        pick = nc - 1
                F[h, 10] = cand_speed[pick]
                F[h, 9] = F[h, 0] + (budget_m - cand_m[pick]) \
                    if cand_m[pick] > 0.0 else distance_m
                B[h, 2] = True
            if enable_conserve and B[h, 2] and F[h, 0] >= F[h, 9] \
                    and not B[h, 19]:
                # 积蓄释放（conserve_power.release 同式）：F36 duration/
                # 37 release_until/38 accel；G19 距离系数/20 活动系数/
                # 21 时长门/22 加速系数/23 衰减系数/24 焦躁加速衰减/
                # 25 sqrt(距离)；mech_coef[h,1] 跑法×距离系数
                B[h, 19] = True
                power_c = D[h, 42]
                if B[h, 13] and not B[h, 18] and power_c > G[29]:
                    duration_c = F[h, 31] * G[25] * G[19] / G[20]
                    if duration_c >= G[21]:
                        activity_c = 1.0
                        if B[h, 16]:
                            activity_c *= G[24]
                        accel_c = G[22] * np.sqrt(
                            max(0.0, power_c - G[29]) * G[23]) \
                            * mech_coef[h, 1] * activity_c
                        I[h, 31] = 1
                        F[h, 36] = duration_c
                        F[h, 37] = time_s + duration_c
                        F[h, 38] = accel_c
                        if ev_n < ev_type.shape[0]:
                            ev_type[ev_n] = 8; ev_horse[ev_n] = h
                            ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                            ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                            ev_f[ev_n, 0] = duration_c
                            ev_f[ev_n, 1] = F[h, 31]
                            ev_f[ev_n, 2] = accel_c
                            ev_n += 1
                        else:
                            overflow = True
            if enable_stamina and not B[h, 20] and B[h, 2] \
                    and F[h, 0] >= F[h, 9] \
                    and not (stamina_trigger_code == 0
                             and F[h, 2] < F[h, 10] - G[30]):
                # 耐力 type7（stamina_limit.update 同式）：F39 add/
                # 40 input/41 random_coef；G26 距离系数/27 耐力系数/
                # 28 全体系数；随机表 st_cum/lo/hi/type 模板预计算
                stamina_input = D[h, 29]
                if stamina_input > G[29] and G[26] > 0.0:
                    unit_s = _sha_random(seed, h, 10, 0,
                                         purpose_bytes, purpose_len)
                    row_s = st_cum.shape[0] - 1
                    for ri in range(st_cum.shape[0]):
                        if unit_s < st_cum[ri]:
                            row_s = ri
                            break
                    random_coef = st_lo[row_s] + (st_hi[row_s]
                                                  - st_lo[row_s]) \
                        * _sha_random(seed, h, 11, 0,
                                      purpose_bytes, purpose_len)
                    target_add = np.sqrt(stamina_input - G[29]) \
                        * G[27] * G[28] * G[26] * random_coef
                    B[h, 20] = True
                    I[h, 32] = 1
                    I[h, 33] = st_type[row_s]
                    F[h, 39] = target_add
                    F[h, 40] = stamina_input
                    F[h, 41] = random_coef
                    if ev_n < ev_type.shape[0]:
                        ev_type[ev_n] = 9; ev_horse[ev_n] = h
                        ev_skill[ev_n] = 0; ev_branch[ev_n] = 0
                        ev_time[ev_n] = time_s; ev_pos[ev_n] = F[h, 0]
                        ev_f[ev_n, 0] = target_add
                        ev_f[ev_n, 1] = stamina_input
                        ev_f[ev_n, 2] = G[26]
                        ev_f[ev_n, 3] = random_coef
                        ev_n += 1
                    else:
                        overflow = True
            extra_start = P[72] if enable_extra_power else P[52]
            if enable_extra and not B[h, 3] and B[h, 2] \
                    and F[h, 0] >= F[h, 9] and F[h, 4] > 0.0 \
                    and F[h, 2] >= F[h, 10] - 1e-9 \
                    and D[h, 38] > extra_start:
                eff_speed = D[h, 38]
                if enable_extra_power:
                    eff_speed += D[h, 42] * D[h, 42] / P[73]
                frac_e = (eff_speed - extra_start) / max(
                    1.0, P[53] - extra_start)
                F[h, 11] = P[54] + (P[55] - P[54]) \
                    * min(1.0, max(0.0, frac_e))
                B[h, 3] = True
            # effect_totals
            speed_bonus = 0.0
            accel_bonus = 0.0
            c = eff_count[h]
            w = 0
            for ei in range(c):
                if eff_until[h, ei] > time_s:
                    eff_kind[h, w] = eff_kind[h, ei]
                    eff_value[h, w] = eff_value[h, ei]
                    eff_until[h, w] = eff_until[h, ei]
                    w += 1
            eff_count[h] = w
            for ei in range(w):
                if eff_kind[h, ei] == 27:
                    speed_bonus += eff_value[h, ei]
                elif eff_kind[h, ei] == 31 \
                        or (eff_kind[h, ei] == 48 and B[h, 3]):
                    accel_bonus += eff_value[h, ei]
            if enable_compete and B[h, 5]:
                speed_bonus += D[h, 39]
                accel_bonus += D[h, 40]
            if enable_t8 and B[h, 10]:
                speed_bonus += F[h, 25]
            if enable_t10 and B[h, 11]:
                speed_bonus += F[h, 26]
            if enable_conserve and time_s < F[h, 37]:
                accel_bonus += F[h, 38]
            if enable_stamina and B[h, 20]:
                speed_bonus += F[h, 39]
            if enable_slope and (F[h, 12] != 0.0 or B[h, 4]):
                if False and F[h, 12] > 0.0:  # [单点消融] 关闭上坡目标速度惩罚
                    speed_bonus += -abs(F[h, 12]) * P[47] \
                        / max(1.0, D[h, 30])
                if B[h, 4] and F[h, 12] < 0.0:
                    speed_bonus += P[48] + abs(F[h, 12]) / P[49]
            if F[h, 4] <= 0.0:
                target = D[h, 0]
            else:
                if B[h, 2] and F[h, 0] >= F[h, 9]:
                    target = F[h, 10] + F[h, 11]
                else:
                    if phase >= 2:
                        target = D[h, 5] + F[h, 8]
                    else:
                        target = base_ms * D[h, 1 + phase] + F[h, 8]
                    if I[h, 14] == 1:
                        target *= P[36] if phase == 1 else P[37]
                    elif I[h, 14] == 2:
                        target *= P[38]
                    elif I[h, 14] == 3:
                        target *= P[155] if D[h, 51] > 0.5 else P[154]
                    elif I[h, 14] == 4:
                        target *= P[157] if D[h, 51] > 0.5 else P[156]
                target = max(D[h, 18], target + speed_bonus)
            if B[h, 7]:
                blocker = int(targets[h])
                blocker_gap = accel_bonuses[h]
            else:
                blocker, blocker_gap = _front_blocker(
                    h, cand_off[h], cand_off[h + 1], cand, F, B, P)
            I[h, 12] = blocker
            if blocker >= 0:
                rate = P[2] + (P[3] - P[2]) * (blocker_gap / P[0])
                cap = F[blocker, 2] * rate
                if cap < target:
                    target = cap
            targets[h] = target
            accel_bonuses[h] = accel_bonus
        # ---- 第三段
        for ai in range(n_active):
            h = active[ai]
            phase = active_phase[ai]
            move_dt = active_dt[ai]
            target = targets[h]
            accel_bonus = accel_bonuses[h]
            upslope = 0 if phase >= 2 else (1 if F[h, 12] > 0.0 else 0)  # [单点消融] 终盘/末段关闭上坡加速度系数选择
            if F[h, 2] < target:
                rate = D[h, 6 + phase * 2 + upslope] + accel_bonus
                if B[h, 3] and F[h, 2] >= F[h, 10]:
                    base_rate = D[h, 6 + phase * 2 + upslope]
                    rate = P[56] * base_rate / G[13] + accel_bonus
                if F[h, 2] < D[h, 19]:
                    rate += D[h, 20]
                nv = F[h, 2] + rate * move_dt
                F[h, 2] = target if nv > target else nv
            elif F[h, 2] > target:
                if I[h, 14] != 1 and F[h, 4] > 0.0:
                    rate = D[h, 14 + phase]
                else:
                    if phase == 0:
                        rr = P[60]
                    elif phase == 1:
                        rr = P[61]
                    else:
                        rr = P[62]
                    if I[h, 14] == 1:
                        rr = P[63]
                    if F[h, 4] <= 0.0:
                        rr = max(rr, P[64])
                    rate = P[65] * rr
                nv = F[h, 2] - rate * move_dt
                F[h, 2] = target if nv < target else nv
            if F[h, 2] >= D[h, 19] or time_s > 2.0:
                floor = D[h, 0]
                lim = min(floor, target) if F[h, 4] > 0.0 else floor
                if F[h, 2] < lim:
                    F[h, 2] = lim
            if F[h, 2] > F[h, 3]:
                F[h, 3] = F[h, 2]
            move_m = F[h, 2] * move_dt
            remaining_m = distance_m - F[h, 0]
            if move_m >= remaining_m:
                over_s = (move_m - remaining_m) / max(F[h, 2], 1e-9)
                F[h, 23] = time_s - over_s
                move_dt -= over_s
                F[h, 0] = distance_m
                B[h, 0] = True
            else:
                F[h, 0] += move_m
            gap = F[h, 2] - base_ms + D[h, 21]
            rate = D[h, 22] * gap * gap / D[h, 23]
            if B[h, 1]:
                rate *= D[h, 24]
            if I[h, 14] == 1:
                rate *= D[h, 25]
            if B[h, 4]:
                rate *= D[h, 26]
            if phase >= 2:
                rate *= D[h, 27]
            hp_rate = rate * F[h, 6]
            nv = F[h, 4] - hp_rate * move_dt
            F[h, 4] = nv if nv > 0.0 else 0.0
        if not (ck_mask & 1):
            for i in range(n):
                ranked[i] = i
            _sort_ranked(ranked, F, I, B)
            for r in range(n):
                I[ranked[r], 4] = r + 1
    return ev_n, overflow


_P_CACHE = {}
_COURSE_CACHE = {}


def _params_array(params):
    hit = _P_CACHE.get(id(params))
    if hit is not None and hit[0] is params:
        return hit[1]
    vals = []
    for key in _PARAM_KEYS:
        vals.append(0.0 if key is None else params.num(key))
    set1 = params.get("Skill.BehindNearParamArray.Array.0")
    vals[16] = float(set1["Distance"])
    vals[17] = float(set1["LaneDistance"])
    # 120+ 候选经验常数（constants.py 单一事实源）
    vals += [COMPETE_BS_FAR_PROBABILITY]                 # 120
    vals += list(COMPETE_BS_NEAR_PROBABILITY)            # 121-126
    for _x, _y in SECURE_LEAD_GATE_POINTS:               # 127-140
        vals += [_x, _y]
    vals += [STAMINA_KEEP_WIZ_THRESHOLD,
             STAMINA_KEEP_NOTICE_LOW_WIZ,
             STAMINA_KEEP_NOTICE_HIGH_WIZ]               # 141-143
    vals += [params.num("SecureLead.SecureLeadSafetyLeadCoef"),
             params.num("SecureLead.SecureLeadSafetyLeadAddend")]  # 144-145
    vals += [params.num("PositionKeep.PositionKeepSpeedUpStartPerVal1"),
             params.num("PositionKeep.PositionKeepOvertakeStartPerVal1"),
             params.num("PositionKeep.PositionKeepContinueSection"),
             params.num("PositionKeep.PositionKeepSpeedUpEndDistanceDiff"),
             params.num("PositionKeep.PositionKeepSpeedUpEndDistanceDiffOne"),
             params.num("PositionKeep.PositionKeepSpeedUpEndDistanceDiffOonige"),
             params.num("PositionKeep.PositionKeepOvertakeEndDistanceDiff"),
             params.num("PositionKeep.PositionKeepOvertakeEndDistanceDiffOonige"),
             params.num("PositionKeep.PositionKeepSpeedUpBaseTargetSpeedMultiply"),
             params.num("PositionKeep.PositionKeepSpeedUpBaseTargetSpeedMultiplyOonige"),
             params.num("PositionKeep.PositionKeepOvertakeBaseTargetSpeedMultiply"),
             params.num("PositionKeep.PositionKeepOvertakeBaseTargetSpeedMultiplyOonige")]  # 146-157
    vals += [SECURE_LEAD_TRIGGER_P0,
             SECURE_LEAD_BEHIND_BASE_MULT,
             SECURE_LEAD_BEHIND_COEF_MULT,
             SECURE_LEAD_BEHIND_OFFSET_M,
             SECURE_LEAD_BEHIND_SIGMOID_WIDTH_M,
             BEHIND_IN_LANE_GAP, BADSTART_DELAY_S,
             GOODSTART_DELAY_S, LASTSPURT_FULL_START_RATE_MAX,
             OTHER_ADVANTAGE_WINDOW_S,
             ORDER_RATE_CONTINUE_LATCH_S]  # 158-168
    arr = np.array(vals, dtype=np.float64)
    _P_CACHE[id(params)] = (params, arr)
    return arr


def _course_arrays(course):
    hit = _COURSE_CACHE.get(id(course))
    if hit is not None and hit[0] is course:
        return hit[1]
    corner_no = []
    for name in course._iv_name:
        no = 0
        if "コーナー" in name:
            tail = name[len("コーナー"):]
            no = int(tail) if tail.isdigit() else 1
        corner_no.append(no)
    slopes = np.array(course._slopes, dtype=np.float64) \
        if course._slopes else np.zeros((0, 3), dtype=np.float64)
    out = (np.array(course._bounds, dtype=np.float64),
           np.array(course._iv_corner, dtype=np.bool_),
           np.array(course._iv_straight, dtype=np.bool_),
           np.array(corner_no, dtype=np.int64), slopes)
    _COURSE_CACHE[id(course)] = (course, out)
    return out


# ---------------- setup 模板缓存（第三轮） ----------------
# 同构型只构建一次：派生常数/字节码/绿结算等静态量进模板，每场只注入
# 种子相关量（start_delay/焦躁赛段/lot/随机区）。随机区只缓存抽取规格
# （stream/counter/候选段），抽中值按本场种子重抽，绝不缓存错种子。


class _DelayFactor(float):
    """构建期记录绿技能对 start_delay 的倍率序列。

    settle_passive 做 state.start_delay_s *= value；记录每个倍率，
    每场按原序逐个连乘，浮点结果与原路径逐位一致（合并成单个
    乘积会差 1ulp）。构建期 start_delay 初值取 1.0，值本身不用。
    """

    def __new__(cls, value=1.0, factors=None):
        obj = float.__new__(cls, value)
        obj.factors = [] if factors is None else factors
        return obj

    def __imul__(self, other):
        self.factors.append(other)
        return _DelayFactor(float(self) * other, self.factors)

    def __mul__(self, other):
        self.factors.append(other)
        return _DelayFactor(float(self) * other, self.factors)


def _zone_item(stream, counter, a, b):
    # skills._zone 的抽取规格版：短段不抽、长段抽起点
    if b - a <= RANDOM_ZONE_M:
        return (0, a, b)
    return (1, stream, counter, a, b)


def _pick_item(stream, segs):
    # skills._draw_zones.pick 的规格版：counter0 选段、counter1 抽区
    if not segs:
        return None
    return [(2, stream, tuple(segs))]


def _zone_spec(var, value, course, corners, straights, stream):
    """镜像 skills._draw_zones，返回抽取规格 items 或 None（抽不了）。

    a/b 等浮点表达式与原函数逐字同序，保证抽中区逐位一致。
    item: (0,a,b) 固定区 / (1,stream,counter,a,b) 抽起点 /
          (2,stream,segs) 先选段再抽区。
    """
    dist = course.distance_m
    if var.startswith("phase_") and var not in (
            "phase_first_half_straight_random",
            "phase_latter_half_straight_random"):
        phase = int(value) if 0 <= value <= PHASE_LAST_INDEX else 0
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        if "firsthalf" in var:
            b = (a + b) / HALF
        elif "laterhalf" in var:
            a = (a + b) / HALF
        elif "firstquarter" in var:
            b = a + (b - a) / QUARTER
        if "corner" in var:
            segs = [(max(x, a), min(y, b)) for x, y, _ in corners
                    if y > a and x < b]
            return _pick_item(stream, segs)
        if "straight" in var:
            segs = [(max(x, a), min(y, b)) for x, y, _ in straights
                    if y > a and x < b]
            return _pick_item(stream, segs)
        return [_zone_item(stream, 1, a, b)]
    if var in ("phase_first_half_straight_random",
               "phase_latter_half_straight_random"):
        phase = int(value) if 0 <= value <= PHASE_LAST_INDEX else 0
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        mid = (a + b) / HALF
        lo, hi = (a, mid) if "first" in var else (mid, b)
        segs = [(max(x, lo), min(y, hi)) for x, y, _ in straights
                if y > lo and x < hi]
        return _pick_item(stream, segs)
    if var == "corner_random":
        segs = [(x, y) for x, y, name in corners
                if name.rstrip("0123456789") != name
                and int(name[len("コーナー"):]) == int(value)]
        return [_zone_item(stream, 1, segs[-1][0], segs[-1][1])] \
            if segs else None
    if var == "all_corner_random":
        return [_zone_item(stream, i + 1, x, y)
                for i, (x, y, _) in enumerate(corners)] or None
    if var == "straight_random":
        return _pick_item(stream, [(x, y) for x, y, _ in straights])
    if var == "is_finalcorner_random":
        if not corners:
            return None
        x, y, _ = max(corners, key=lambda seg: seg[1])
        return [_zone_item(stream, 1, x, y)]
    if var == "last_straight_random":
        if not straights:
            return None
        x, y, _ = max(straights, key=lambda seg: seg[1])
        return [_zone_item(stream, 1, x, y)]
    if var == "distance_rate_after_random":
        return [_zone_item(stream, 1, value / PERCENT * dist, dist)]
    if var in skill_layer.SLOPE_RANDOM_VARS:
        want_up = var.startswith("up_")
        segs = [(a, b) for a, b, per in course._slopes
                if (per > 0) == want_up and per != 0]
        if var == "up_slope_random_later_half":
            half = dist / HALF
            segs = [(max(a, half), b) for a, b in segs if b > half]
        return _pick_item(stream, segs)
    return None


class _Template:
    __slots__ = (
        "refs", "n", "course_id", "distance_m", "params_version",
        "params_arr", "course_arrays", "G", "F0", "I0", "B0", "D", "S",
        "cand", "cand_off", "plan_off", "branch_arrays", "b_active0",
        "b_zone_lo0", "b_zone_hi0", "group_arrays", "term_arrays",
        "z_len", "effect_arrays", "unknown_names", "unknown_static",
        "plan_skill_ids", "passive", "oonige_after", "delay_factors",
        "start_delay_max", "tempt_start_per", "tempt_lo", "tempt_span",
        "lots", "lot_branches", "entries", "zone_branches", "nb",
        "b_boost", "e_boostable", "wiz_input", "green_fixes", "dyn_fallback",
        "wiz_enabled", "wiz_mode", "wiz_alignment", "sl_base",
        "mech_coef", "stamina_table", "used_ids", "cond_keys")


_TEMPLATE_CACHE = OrderedDict()
_TEMPLATE_CACHE_MAX = 512
_TEMPLATE_STATS = {"hit": 0, "miss": 0}


def _clear_template_cache():
    _TEMPLATE_CACHE.clear()
    _TEMPLATE_STATS["hit"] = 0
    _TEMPLATE_STATS["miss"] = 0


def _spec_key(spec):
    # name 不影响模拟（结果/事件用当场 specs 的名字），不进键；
    # oonige 进键：绿结算可能把它改 True，改前/改后是两个模板。
    return (spec.style, spec.speed, spec.stamina, spec.power, spec.guts,
            spec.wisdom, spec.distance_aptitude, spec.surface_aptitude,
            spec.style_aptitude, spec.motivation, spec.popularity,
            tuple(spec.skill_ids), spec.oonige, spec.team_id,
            tuple(sorted(spec.team_bonus.items())), spec.chara_id,
            spec.fan_count, spec.is_player)


def _template_key(params, course, specs, skill_table, ground_condition,
                  season, track_id, weather, green_fixes,
                  enable_wiz_limit_break, wiz_limit_break_mode,
                  wiz_limit_break_alignment, condition_keys=frozenset(),
                  race_grade=0, is_dirtgrade=0):
    # course/params/skill_table 按对象身份（模板持有引用防 id 复用）：
    # 同对象复用是跑批常态；换对象即使同 course_id 也重建，不吃陈旧数据。
    return (id(params), id(skill_table), id(course), course.course_id,
            ground_condition, season, track_id, weather,
            tuple(_spec_key(s) for s in specs),
            frozenset(green_fixes), bool(enable_wiz_limit_break),
            wiz_limit_break_mode, wiz_limit_break_alignment,
            frozenset(condition_keys), int(race_grade), int(is_dirtgrade))


def _build_template(params, course, specs, skill_table, ground_condition,
                    season, track_id, weather, green_fixes,
                    enable_wiz_limit_break, wiz_limit_break_mode,
                    wiz_limit_break_alignment, condition_keys=frozenset(),
                    race_grade=0, is_dirtgrade=0):
    """走原 setup 路径构建模板（dummy 种子，lot/随机区抽中值丢弃）。"""
    rng = Rng(0)
    distance_m = course.distance_m
    base_ms = physics.base_speed(params, distance_m)
    unknown_keys = set()
    ground_key = "_groundModifierParamTurf" \
        if _ground_type(course) == GROUND_TURF else "_groundModifierParamDirt"
    ground_mod = params.get(f"{ground_key}.Array.{ground_condition - 1}")
    tempt_lo = int(params.num("Temptation.TemptationLotSectionMin"))
    tempt_hi = int(params.num("Temptation.TemptationLotSectionMax"))
    horses = []
    delay_factors = []
    tempt_start_per = []
    for index, spec in enumerate(specs):
        state = HorseState(spec=spec, index=index, gate=index + 1)
        state.lane = index * LANE_SPACING
        state.velocity = params.num("StartSpeed")
        delay = _DelayFactor()
        state.start_delay_s = delay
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
        delay_factors.append(tuple(delay.factors))
        if not (skill_table and spec.skill_ids):
            state.green_fixes = frozenset(green_fixes)
            state.condition_keys = frozenset(condition_keys)
        if "ground_separate" in green_fixes:
            state.ground_bonus["speed"] = ground_mod["addSpeed"]
            state.ground_bonus["power"] = ground_mod["addPower"]
        else:
            state.stat_bonus["speed"] = state.stat_bonus.get("speed", 0.0) \
                + ground_mod["addSpeed"]
            state.stat_bonus["power"] = state.stat_bonus.get("power", 0.0) \
                + ground_mod["addPower"]
        state.hp_sub_mult = ground_mod["multiHpSub"]
        state.hp = state.hp_max = physics.initial_hp(params, state,
                                                     distance_m)
        state.succession_count = sum(
            1 for sid in spec.skill_ids if str(sid).startswith("9"))
        # 焦躁：缓存判定阈值（temptation.draw_section 同式），赛段每场抽
        wiz = state.stat("wisdom")
        x = (params.num("Temptation.TemptationStartPerVal1")
             / TEMPTATION_VAL_DIVISOR) \
            / math.log10(wiz * WISDOM_LOG_COEF + 1.0)
        tempt_start_per.append(x * x + state.temptation_rate_add)
        state.freeze_stats()
        state._derived = _derived_constants(params, state, base_ms)
        horses.append(state)
    n = len(horses)
    # F31-41/I31-33/B12-20 为积蓄 type6+耐力 type7 状态（见 kernel 注释）
    F = np.zeros((n, 62), dtype=np.float64)
    I = np.zeros((n, 41), dtype=np.int64)
    B = np.zeros((n, 21), dtype=np.bool_)
    D = np.zeros((n, 55), dtype=np.float64)
    S = np.zeros((n, 10), dtype=np.float64)
    for h, st in enumerate(horses):
        F[h, 1] = st.lane
        F[h, 2] = st.velocity
        F[h, 4] = st.hp
        F[h, 5] = st.hp_max
        F[h, 6] = st.hp_sub_mult
        F[h, 42] = -1.0
        F[h, 43] = -1.0
        # F[h, 7] start_delay / I[h, 7] 焦躁赛段：每场注入
        I[h, 0] = st.gate
        I[h, 1] = st.spec.style
        I[h, 2] = st.spec.popularity
        I[h, 3] = st.spec.motivation
        I[h, 7] = -1
        I[h, 13] = st.succession_count
        I[h, 30] = st.spec.team_id or 0
        I[h, 19] = -1   # SK 下一检查 tick
        I[h, 22] = -1   # type8 下一检查 tick（新公式）
        I[h, 27] = -1   # type10 下一检查 tick（新公式）
        B[h, 7] = bool(skill_table and st.spec.skill_ids)
        d = st._derived
        D[h, 0] = d["min_speed"]
        D[h, 1:5] = d["style_coef"]
        D[h, 5] = d["end_base"]
        for ph in range(4):
            D[h, 6 + ph * 2] = d["accel"][ph][0]
            D[h, 7 + ph * 2] = d["accel"][ph][1]
        D[h, 14:18] = d["decel"]
        D[h, 18] = d["target_min"]
        D[h, 19] = d["min_rate_speed"]
        D[h, 20] = d["start_accel_add"]
        D[h, 21] = d["hp_gap1"]
        D[h, 22] = d["hp_dec_base"]
        D[h, 23] = d["hp_gap_pow"]
        D[h, 24] = d["hp_tempt"]
        D[h, 25] = d["hp_pace_down"]
        D[h, 26] = d["hp_down_slope"]
        D[h, 27] = d["hp_guts_factor"]
        for j, name in enumerate(("speed", "stamina", "power", "guts",
                                  "wisdom")):
            D[h, 28 + j] = st.stat(name)
            D[h, 33 + j] = st.base_stat(name)
        D[h, 38] = st.mech_stat("speed")
        guts = max(1.0, st.stat("guts"))
        D[h, 39] = params.num("CompeteFight.AddParam1Coef3") * (
            params.num("CompeteFight.AddParam1Coef1") * guts) ** params.num(
                "CompeteFight.AddParam1Coef2")
        D[h, 40] = params.num("CompeteFight.AddParam2Coef3") * (
            params.num("CompeteFight.AddParam2Coef1") * guts) ** params.num(
                "CompeteFight.AddParam2Coef2")
        D[h, 41] = spurt.max_spurt_speed(params, st, base_ms)
        D[h, 42] = st.mech_stat("power")
        D[h, 43] = APTITUDE_SPEED[st.spec.distance_aptitude]
        D[h, 44] = physics.speed_stat_bonus(params, st)
        D[h, 45] = APTITUDE_STYLE_WIZ[st.spec.style_aptitude]
        # SK/type8/type10 静态量（速度增量随动态属性在 kernel 算）
        D[h, 46] = cbs_mod.far_from_top_threshold(params, st)
        D[h, 47] = cbs_mod.style_coef(
            params, "CompeteBeforeSpurtSpeedUpRunningStyleCoefArray", st)
        D[h, 48] = params.num(
            "CompeteBeforeSpurt.CompeteBeforeSpurtConsumeStaminaValue") \
            * cbs_mod.distance_coef(params, distance_m) \
            * cbs_mod.style_coef(
                params,
                "CompeteBeforeSpurtConsumeStaminaRunningStyleCoefArray",
                st) * params.num(
                    "CompeteBeforeSpurt.CompeteBeforeSpurtActiveSec")
        D[h, 49] = sl_mod.style_coef(
            params, "SecureLeadSpeedUpRunningStyleCoefArray", st)
        D[h, 50] = params.num("SecureLead.SecureLeadConsumeStaminaValue") \
            * sl_mod.distance_coef(params, distance_m) \
            * sl_mod.style_coef(
                params, "SecureLeadConsumeStaminaRunningStyleCoefArray",
                st)
        D[h, 51] = 1.0 if st.spec.oonige else 0.0
        D[h, 52] = float(st.param_skill_count)
        D[h, 53] = float(st.spec.fan_count)
        for j, style in enumerate((1, 2, 3, 4)):
            S[h, j * 2] = sum(1 for o in horses
                              if o is not st and o.spec.style == style)
            S[h, j * 2 + 1] = sum(1 for o in horses
                                  if o.spec.style == style)
        S[h, 8] = sum(1 for o in horses if o.spec.style == st.spec.style)
        S[h, 9] = 1 if any(o.spec.popularity == 1
                           and o.spec.style == st.spec.style
                           for o in horses) else 0
    lane_gap = params.num("Block.FrontBlockLaneGap")
    cand, cand_off = [], [0]
    for st in horses:
        cand += [o.index for o in horses if o is not st
                 and abs(o.lane - st.lane) <= lane_gap]
        cand_off.append(len(cand))
    sl_base = np.zeros((n, n), dtype=np.float64)
    for a, st in enumerate(horses):
        for b, other in enumerate(horses):
            base = sl_mod.safety_lead_base(
                params, st.spec.style, st.spec.oonige,
                other.spec.style, other.spec.oonige)
            sl_base[a, b] = base if base else 0.0
    G = np.array([distance_m, base_ms, float(_ground_type(course)),
                  float(ground_condition),
                  float(_distance_type(distance_m)),
                  float(track_id if track_id is not None
                        else course.track_id),
                  float(season), float(weather),
                  float(ROTATION_RIGHT if course.rotation.startswith("右")
                        else ROTATION_LEFT),
                  1.0 if int(distance_m) % BASIS_DISTANCE_M == 0 else 0.0,
                  float(course.corner_count),
                  course.final_straight_start_m(),
                  distance_m / base_ms * MAX_TIME_FACTOR,
                  (distance_m / params.num(
                      "Skill.AbilityTimeDivideDistance")) ** params.num(
                          "ExtraTargetSpeed.ExtraAccelExponent")],
                 dtype=np.float64)
    # 积蓄 type6/耐力 type7 系数模板预计算（paramdefine 实物经原模块
    # 同路径读取，kernel 只判定；两门同为 STATUS_THRESHOLD=1200）
    assert CONSERVE_POWER_THRESHOLD == STAMINA_LIMIT_THRESHOLD
    distance_type = _distance_type(distance_m)
    G = np.concatenate([G, np.array([
        math.floor(distance_m / CONSERVE_SECTION_COUNT)
        * CONSERVE_CUTOFF_SECTION,                                   # 14
        conserve_mod._row_coef(
            params, "ConservePowerDecreaseCoefArray", "Mode",
            CONSERVE_MODE_RUSHING),                                  # 15
        conserve_mod._row_coef(
            params, "ConservePowerIncreaseCoefArray", "Mode",
            CONSERVE_MODE_NORMAL),                                   # 16
        conserve_mod._row_coef(
            params, "ConservePowerIncreaseCoefArray", "Mode",
            CONSERVE_MODE_PACE_DOWN),                                # 17
        params.num("ConservePower.ConservePowerDefaultCoolDownTime")
        + CONSERVE_GAIN_INTERVAL_S,                                  # 18
        conserve_mod._row_coef(
            params,
            "ReleaseConservePowerActivityTimeDistanceTypeCoefArray",
            "DistanceType", distance_type),                          # 19
        params.num("ConservePower.ReleaseConservePowerActivityTimeCoef"),
        params.num(
            "ConservePower.ConservePowerReleasableActivityTimeThreshold"),
        params.num("ConservePower.ReleaseConservePowerAccelCoef"),   # 22
        params.num("ConservePower.ReleaseConservePowerDeclCoef"),    # 23
        conserve_mod._row_coef(
            params, "ConservePowerDecreaseAccelCoefArray", "Mode",
            CONSERVE_MODE_RUSHING),                                  # 24
        math.sqrt(distance_m),                                       # 25
        stamina_mod.distance_coef(params, distance_m),               # 26
        params.num("StaminaLimitBreakBuff.TargetSpeedForStaminaCoef"),
        params.num("StaminaLimitBreakBuff.TargetSpeedForWholeCoef"),  # 28
        CONSERVE_POWER_THRESHOLD,                                    # 29
        EPS,                                                         # 30
        CONSERVE_GAIN_INTERVAL_S,                                    # 31
    ], dtype=np.float64)])
    G = np.concatenate([G, np.array([
        float(race_grade),                                           # 32
        float(is_dirtgrade),                                         # 33
        1.0 if track_id in ABROAD_TRACK_IDS else 0.0,                # 34
        1.0 if course.tight_track else 0.0,                          # 35
        float(next((i for i, sp in enumerate(specs) if sp.is_player),
                   -1)),                                             # 36
        VIEWER_ABSENT_REMAIN_M,                                      # 37
    ], dtype=np.float64)])
    mech_coef = np.zeros((n, 2), dtype=np.float64)
    for h, st in enumerate(horses):
        mech_coef[h, 0] = conserve_mod._row_coef(
            params, "ConservePowerRunningStyleCoefArray",
            "RunningStyle", st.spec.style)
        mech_coef[h, 1] = conserve_mod._release_style_coef(
            params, st.spec.style, distance_type)
    _st_rows = params.get(
        "StaminaLimitBreakBuff.TargetSpeedRandomTableArray.Array")
    _st_cum, _st_lo, _st_hi, _st_type = [], [], [], []
    _cum = 0.0
    for _row in _st_rows:
        _cum += float(_row["Probability"]) \
            / STAMINA_LIMIT_PROBABILITY_SCALE
        _st_cum.append(_cum)
        _st_lo.append(float(_row["LowerLimit"])
                      / STAMINA_LIMIT_VALUE_SCALE)
        _st_hi.append(float(_row["UpperLimit"])
                      / STAMINA_LIMIT_VALUE_SCALE)
        _st_type.append(int(_row["TableType"]))
    stamina_table = (np.array(_st_cum, dtype=np.float64),
                     np.array(_st_lo, dtype=np.float64),
                     np.array(_st_hi, dtype=np.float64),
                     np.array(_st_type, dtype=np.int64))
    # ---- 技能计划（lot 无关全量）+ 字节码编译
    corners = skill_layer._segments(course, "コーナー")
    straights = skill_layer._segments(course, "直線")
    entries = []        # [h, items, zs, ze, needed, key, value]
    entry_dedup = {}
    lots = []           # (h, purpose, threshold)
    lot_dedup = {}
    unknown_names, unknown_idx = [], {}
    groups_t, terms, effects, branches = [], [], [], []
    branch_boosts, effect_boostable = [], []
    wiz_tables = wiz_mod.load_tables(params) \
        if enable_wiz_limit_break else None
    plan_off = [0]
    plan_skill_ids = []
    zone_branches = []  # (branch_idx, tuple(entry_idx))
    z_total = [0]
    # 仅追加在 base 78 键之后的条件组键受 condition_keys 控制
    _key_to_group = {k: g for g, ks in skill_layer.CONDITION_KEY_GROUPS.items()
                     for k in ks}
    _cond_added = {k: _key_to_group[k] for k in CTX_KEYS[78:]
                   if k in _key_to_group}
    field_skill_id_set = {sid for sp in specs for sid in sp.skill_ids}
    field_chara_id_set = {sp.chara_id for sp in specs if sp.chara_id}
    used_idx = {}
    used_ids_list = []

    def compile_groups(term_groups, zl, full_speed, same_skill, same_count):
        gs = len(groups_t)
        for terms_g in term_groups:
            ts = len(terms)
            for neg, key, op, value in terms_g:
                kind, key_idx, unk = 1, -1, -1
                zs = ze = 0
                zval = const = 0.0
                if op is not None:
                    if key == "is_activate_other_skill_detail":
                        kind = 5
                    elif key == "run_at_full_speed_random":
                        if full_speed:
                            kind = 3
                    elif key in skill_layer.RANDOM_VARS:
                        entry = None
                        for ei in zl:
                            if entries[ei][5] == key:
                                entry = ei
                        if entry is not None:
                            kind = 2
                            zval = entries[entry][6]
                            ent = entries[entry]
                            if ent[2] < 0:
                                ent[2] = z_total[0]
                                ent[3] = z_total[0] + len(ent[1])
                                z_total[0] = ent[3]
                            ent[4] = True
                            zs, ze = ent[2], ent[3]
                    elif key in skill_layer.SLOPE_RANDOM_VARS \
                            and "slope_keys" in condition_keys:
                        entry = None
                        for ei in zl:
                            if entries[ei][5] == key:
                                entry = ei
                        if entry is not None:
                            kind = 2
                            zval = entries[entry][6]
                            ent = entries[entry]
                            if ent[2] < 0:
                                ent[2] = z_total[0]
                                ent[3] = z_total[0] + len(ent[1])
                                z_total[0] = ent[3]
                            ent[4] = True
                            zs, ze = ent[2], ent[3]
                    elif key == "same_skill_horse_count":
                        if zl or full_speed or same_skill:
                            kind = 4
                            const = float(same_count)
                    elif key in ("is_exist_skill_id", "is_exist_chara_id"):
                        grp = _cond_added.get(key)
                        if grp is not None and grp in condition_keys:
                            kind = 7
                            if key == "is_exist_skill_id":
                                const = 1.0 if int(value) in \
                                    field_skill_id_set else 0.0
                            else:
                                const = 1.0 if int(value) in \
                                    field_chara_id_set else 0.0
                    elif key in ("is_used_skill_id",
                                 "is_used_skill_id_with_detail_one"):
                        if "counters" in condition_keys \
                                and op in ("==", "!="):
                            iv = int(value)
                            uid = used_idx.get(iv)
                            if uid is None:
                                uid = len(used_ids_list)
                                used_idx[iv] = uid
                                used_ids_list.append(iv)
                            kind = 6 if key == "is_used_skill_id" else 8
                            const = float(uid)
                    elif key in _cond_added:
                        if _cond_added[key] in condition_keys:
                            kind = 0
                            key_idx = _CTX_IDX[key]
                    elif key in _CTX_IDX:
                        kind = 0
                        key_idx = _CTX_IDX[key]
                if kind == 1:
                    unk = unknown_idx.get(key)
                    if unk is None:
                        unk = len(unknown_names)
                        unknown_idx[key] = unk
                        unknown_names.append(key)
                terms.append((kind, key_idx, _OPS.get(op, 0), bool(neg),
                              unk, zs, ze,
                              float(value) if value is not None else 0.0,
                              const, zval))
            groups_t.append((ts, len(terms)))
        return gs, len(groups_t)

    if skill_table:
        for h, st in enumerate(horses):
            spec = specs[h]
            # 第一遍镜像 prepare_horse：随机区条目（规格）按
            # (skill,branch) 累积，顺序与 random_zones 一致
            zone_lists = {}
            occ = []
            for skill_id in spec.skill_ids:
                row = skill_table.get(skill_id)
                if row is None:
                    occ.append((skill_id, None, False))
                    continue
                if skill_layer.is_passive(row):
                    occ.append((skill_id, row, True))
                    continue
                occ.append((skill_id, row, False))
                for branch in skill_layer.SKILL_BRANCHES:
                    for expr in (row.get(f"precondition_{branch}", ""),
                                 row.get(f"condition_{branch}", "")):
                        for term_group in \
                                skill_layer.parse_condition(expr):
                            for _, key, op, value in term_group:
                                _zkey_ok = (key in skill_layer.RANDOM_VARS
                                            or (key in skill_layer.SLOPE_RANDOM_VARS
                                                and "slope_keys" in condition_keys))
                                if _zkey_ok and \
                                        key != "run_at_full_speed_random":
                                    stream = f"skill_zone_{skill_id}" \
                                             f"_{branch}_{key}"
                                    items = _zone_spec(
                                        key, value, course, corners,
                                        straights, stream)
                                    if items:
                                        dkey = (h, stream, value)
                                        ei = entry_dedup.get(dkey)
                                        if ei is None:
                                            ei = len(entries)
                                            entry_dedup[dkey] = ei
                                            entries.append(
                                                [h, items, -1, -1, False,
                                                 key, value])
                                        zone_lists.setdefault(
                                            (skill_id, branch),
                                            []).append(ei)
            # 第二遍镜像 skill_plan 构建（lot 过滤改由 b_active 承担）
            for skill_id, row, passive in occ:
                if row is None or passive:
                    continue
                brs = []
                for branch in skill_layer.SKILL_BRANCHES:
                    effs = list(skill_layer._branch_effects(row, branch))
                    if "mixed_green" in green_fixes \
                            and skill_id in st.passive_skill_ids:
                        effs = [e for e in effs
                                if e[1] not in skill_layer.PASSIVE_TYPES]
                    if not effs:
                        continue
                    cond_groups = skill_layer.parse_condition(
                        row.get(f"condition_{branch}", ""))
                    zl = zone_lists.get((skill_id, branch), ())
                    zone_required = bool(zl) and all(
                        any(k in skill_layer.RANDOM_VARS
                            or (k in skill_layer.SLOPE_RANDOM_VARS
                                and "slope_keys" in condition_keys)
                            for _, k, _, _ in term_group)
                        for term_group in cond_groups)
                    brs.append((
                        branch,
                        skill_layer.parse_condition(
                            row.get(f"precondition_{branch}", "")),
                        cond_groups, effs, zl,
                        row[f"float_ability_time_{branch}"]
                        / skill_layer.SKILL_TIME_DIVISOR,
                        (row.get(f"float_cooldown_time_{branch}")
                         or skill_layer.SKILL_COOLDOWN_DEFAULT_RAW)
                        / skill_layer.SKILL_COOLDOWN_DIVISOR,
                        "run_at_full_speed_random" in (
                            row.get(f"condition_{branch}", "") or ""),
                        "same_skill_horse_count" in (
                            row.get(f"condition_{branch}", "") or ""),
                        zone_required))
                if not brs:
                    continue
                skill_idx = len(plan_skill_ids)
                plan_skill_ids.append((h, skill_id))
                if row.get("activate_lot"):
                    lkey = (h, skill_id)
                    lot_idx = lot_dedup.get(lkey)
                    if lot_idx is None:
                        lot_idx = len(lots)
                        lot_dedup[lkey] = lot_idx
                        lots.append((h, f"skill_lot_{skill_id}",
                                     skill_layer.activation_per(params,
                                                                st)))
                else:
                    lot_idx = -1
                same_count = sum(1 for o in horses if o is not st
                                 and skill_id in o.spec.skill_ids)
                for (branch, pre_terms, cond_terms, effs, zl,
                     duration_base, cooldown_base, full_speed, same_skill,
                     zone_required) in brs:
                    pre_gs, pre_ge = compile_groups(
                        pre_terms, zl, full_speed, same_skill, same_count)
                    cond_gs, cond_ge = compile_groups(
                        cond_terms, zl, full_speed, same_skill, same_count)
                    eff_s = len(effects)
                    for slot, kind_e, value_e in effs:
                        effects.append(
                            (kind_e, row[f"target_type_{branch}_{slot}"],
                             row[f"target_value_{branch}_{slot}"], value_e))
                        effect_boostable.append(
                            wiz_tables is not None
                            and kind_e in wiz_tables["target_types"])
                    if wiz_tables is not None \
                            and wiz_mod.eligible(row, wiz_tables):
                        branch_boosts.append(tuple(
                            wiz_mod.boost_pct(
                                params, st, ph, distance_m,
                                mode=wiz_limit_break_mode,
                                alignment=wiz_limit_break_alignment)
                            for ph in range(4)))
                    else:
                        branch_boosts.append((0.0, 0.0, 0.0, 0.0))
                    branch_idx = len(branches)
                    branches.append((skill_idx, branch, skill_id,
                                     duration_base, cooldown_base,
                                     pre_gs, pre_ge, cond_gs, cond_ge,
                                     eff_s, len(effects), lot_idx))
                    if zone_required:
                        uniq = tuple(dict.fromkeys(zl))
                        zone_branches.append((branch_idx, uniq))
                        for ei in uniq:
                            entries[ei][4] = True
            plan_off.append(len(branches))
    else:
        plan_off = [0] * (n + 1)
    nb = len(branches)
    lot_branches = [[] for _ in lots]
    for bi, br in enumerate(branches):
        if br[11] >= 0:
            lot_branches[br[11]].append(bi)

    def col(rows, j, dtype):
        return np.array([r[j] for r in rows], dtype=dtype) \
            if rows else np.zeros(0, dtype=dtype)

    tpl = _Template()
    tpl.refs = (params, skill_table, course)
    tpl.n = n
    tpl.course_id = course.course_id
    tpl.distance_m = distance_m
    tpl.params_version = params.version
    tpl.params_arr = _params_array(params)
    tpl.course_arrays = _course_arrays(course)
    tpl.G = G
    tpl.F0, tpl.I0, tpl.B0, tpl.D, tpl.S = F, I, B, D, S
    tpl.cand = np.array(cand, dtype=np.int64)
    tpl.cand_off = np.array(cand_off, dtype=np.int64)
    tpl.plan_off = np.array(plan_off, dtype=np.int64)
    tpl.branch_arrays = (
        col(branches, 0, np.int64), col(branches, 1, np.int64),
        col(branches, 2, np.int64), col(branches, 3, np.float64),
        col(branches, 4, np.float64), col(branches, 5, np.int64),
        col(branches, 6, np.int64), col(branches, 7, np.int64),
        col(branches, 8, np.int64), col(branches, 9, np.int64),
        col(branches, 10, np.int64))
    tpl.b_active0 = np.ones(nb, dtype=np.bool_)
    tpl.b_zone_lo0 = np.full(nb, float("nan"), dtype=np.float64)
    tpl.b_zone_hi0 = np.full(nb, float("nan"), dtype=np.float64)
    tpl.group_arrays = (col(groups_t, 0, np.int64),
                        col(groups_t, 1, np.int64))
    tpl.term_arrays = (
        col(terms, 0, np.int64), col(terms, 1, np.int64),
        col(terms, 2, np.int64), col(terms, 3, np.bool_),
        col(terms, 4, np.int64), col(terms, 5, np.int64),
        col(terms, 6, np.int64), col(terms, 7, np.float64),
        col(terms, 8, np.float64), col(terms, 9, np.float64))
    tpl.z_len = z_total[0]
    tpl.effect_arrays = (col(effects, 0, np.int64),
                         col(effects, 1, np.int64),
                         col(effects, 2, np.int64),
                         col(effects, 3, np.float64))
    tpl.unknown_names = tuple(unknown_names)
    tpl.unknown_static = frozenset(unknown_keys)
    tpl.plan_skill_ids = tuple(plan_skill_ids)
    tpl.passive = tuple(tuple(sorted(st.passive_skill_ids))
                        for st in horses)
    tpl.oonige_after = tuple(bool(st.spec.oonige) for st in horses)
    tpl.delay_factors = tuple(delay_factors)
    tpl.start_delay_max = params.num("startDelayMax")
    tpl.tempt_start_per = tuple(tempt_start_per)
    tpl.tempt_lo = tempt_lo
    tpl.tempt_span = tempt_hi - tempt_lo + 1
    tpl.lots = tuple(lots)
    tpl.lot_branches = tuple(np.array(b, dtype=np.int64)
                             for b in lot_branches)
    tpl.entries = tuple((e[0], tuple(e[1]), e[2], e[3], e[4])
                        for e in entries)
    tpl.zone_branches = tuple(zone_branches)
    tpl.nb = nb
    tpl.b_boost = np.array(branch_boosts, dtype=np.float64).reshape(nb, 4) \
        if nb else np.zeros((0, 4), dtype=np.float64)
    tpl.e_boostable = np.array(effect_boostable, dtype=np.bool_)
    tpl.wiz_input = tuple(
        wiz_mod.wiz_input(st, wiz_limit_break_mode)
        if enable_wiz_limit_break else 0.0 for st in horses)
    # 种子相关赛前结算不可烘焙进模板：混合技能带 activate_lot 时
    # lot_gate 决定属性部分是否结算（全表 2 个）；lot_green/random_lot
    # 开时纯绿结算亦随种子变。命中整场回退实验求解器保逐场精确。
    seed_settle = False
    if skill_table:
        for spec in specs:
            for sid in spec.skill_ids:
                row = skill_table.get(sid)
                if row is None:
                    continue
                has_passive = any(
                    kind in skill_layer.PASSIVE_TYPES
                    for branch in (1, 2, 3)
                    for _, kind, _ in skill_layer._branch_effects(row, branch))
                if ("mixed_green" in green_fixes and row.get("activate_lot")
                        and has_passive
                        and not skill_layer.is_passive(row)):
                    seed_settle = True
                if ("lot_green" in green_fixes and row.get("activate_lot")
                        and skill_layer.is_passive(row)):
                    seed_settle = True
                if "random_lot" in green_fixes and has_passive:
                    seed_settle = True
    tpl.dyn_fallback = seed_settle or any(e[0] in (6, 10, 29)
                                          for e in effects)
    tpl.sl_base = sl_base
    tpl.mech_coef = mech_coef
    tpl.stamina_table = stamina_table
    tpl.green_fixes = frozenset(green_fixes)
    tpl.wiz_enabled = bool(enable_wiz_limit_break)
    tpl.wiz_mode = wiz_limit_break_mode
    tpl.wiz_alignment = wiz_limit_break_alignment
    tpl.used_ids = np.array(used_ids_list, dtype=np.int64) \
        if used_ids_list else np.zeros(0, dtype=np.int64)
    tpl.cond_keys = frozenset(condition_keys)
    return tpl


def _run_template(tpl, params, course, specs, seed, skill_table,
                  ground_condition, season, track_id, weather,
                  enable_compete_fight, enable_extra, enable_slope,
                  enable_stamina_keep=True,
                  stamina_keep_coef=STAMINA_KEEP_COEF_CANDIDATE,
                  enable_compete_before_spurt=True,
                  compete_before_spurt_formula="new",
                  enable_secure_lead=True,
                  secure_lead_formula="new",
                  enable_conserve_power=False, enable_stamina_limit=False,
                  stamina_limit_trigger="max_spurt_speed",
                  condition_keys=skill_layer.CONDITION_KEYS_DEFAULT,
                  enable_pm_speedup=True, enable_pm_overtake=True,
                  pm_latch_down="continue",
                  race_grade=0, is_dirtgrade=0, trace_type8=False):
    """模板命中路径：注入种子量 -> kernel -> 结果组装。"""
    rng = Rng(seed)
    n = tpl.n
    if tpl.dyn_fallback:
        from .experimental_conserve_solver import simulate as _simulate_exp
        return _simulate_exp(
            params, course, specs, seed=seed, skill_table=skill_table,
            ground_condition=ground_condition, season=season,
            track_id=track_id, weather=weather,
            enable_compete_fight=enable_compete_fight,
            enable_extra=enable_extra, enable_slope=enable_slope,
            enable_wiz_limit_break=tpl.wiz_enabled,
            wiz_limit_break_mode=tpl.wiz_mode,
            wiz_limit_break_alignment=tpl.wiz_alignment,
            green_fixes=tpl.green_fixes,
            enable_stamina_keep=enable_stamina_keep,
            stamina_keep_coef=stamina_keep_coef,
            enable_compete_before_spurt=enable_compete_before_spurt,
            compete_before_spurt_formula=compete_before_spurt_formula,
            enable_secure_lead=enable_secure_lead,
            secure_lead_formula=secure_lead_formula,
            enable_conserve_power=enable_conserve_power,
            enable_stamina_limit=enable_stamina_limit,
            stamina_limit_trigger=stamina_limit_trigger,
            condition_keys=condition_keys, race_grade=race_grade,
            is_dirtgrade=is_dirtgrade,
            enable_pm_speedup=enable_pm_speedup,
            enable_pm_overtake=enable_pm_overtake,
            pm_latch_down=pm_latch_down)
    for h in range(n):
        if tpl.oonige_after[h]:
            specs[h].oonige = True  # 与原路径绿结算副作用一致
    F = tpl.F0.copy()
    I = tpl.I0.copy()
    B = tpl.B0.copy()
    sd_max = tpl.start_delay_max
    tempt_lo, tempt_span = tpl.tempt_lo, tpl.tempt_span
    for h in range(n):
        d = rng.uniform(h, "start_delay", 0, 0.0, sd_max)
        for factor in tpl.delay_factors[h]:
            d *= factor
        F[h, 7] = d
        if rng.random(h, "temptation_lot", 0) * PERCENT \
                >= tpl.tempt_start_per[h]:
            I[h, 7] = -1
        else:
            I[h, 7] = tempt_lo + int(
                rng.random(h, "temptation_section", 0)
                * tempt_span) % tempt_span
    b_active = tpl.b_active0.copy()
    for lot_idx, (h, purpose, threshold) in enumerate(tpl.lots):
        if not rng.random(h, purpose, 0) * PERCENT < threshold:
            b_active[tpl.lot_branches[lot_idx]] = False
    z_a = np.empty(tpl.z_len, dtype=np.float64)
    z_b = np.empty(tpl.z_len, dtype=np.float64)
    drawn = [None] * len(tpl.entries)
    for ei, (h, items, zs, ze, needed) in enumerate(tpl.entries):
        if not needed:
            continue
        bounds = []
        for item in items:
            kind = item[0]
            if kind == 0:
                bounds.append((item[1], item[2]))
            elif kind == 1:
                _, stream, counter, a, b = item
                start = a + rng.random(h, stream, counter) \
                    * (b - a - RANDOM_ZONE_M)
                bounds.append((start, start + RANDOM_ZONE_M))
            else:
                _, stream, segs = item
                seg = segs[min(len(segs) - 1,
                               int(rng.random(h, stream, 0) * len(segs)))]
                a, b = seg
                if b - a <= RANDOM_ZONE_M:
                    bounds.append((a, b))
                else:
                    start = a + rng.random(h, stream, 1) \
                        * (b - a - RANDOM_ZONE_M)
                    bounds.append((start, start + RANDOM_ZONE_M))
        drawn[ei] = bounds
        if zs >= 0:
            for j, (a, b) in enumerate(bounds):
                z_a[zs + j] = a
                z_b[zs + j] = b
    b_zone_lo = tpl.b_zone_lo0.copy()
    b_zone_hi = tpl.b_zone_hi0.copy()
    for bi, eis in tpl.zone_branches:
        lo = hi = None
        for ei in eis:
            for a, b in drawn[ei]:
                if lo is None or a < lo:
                    lo = a
                if hi is None or b > hi:
                    hi = b
        b_zone_lo[bi] = lo
        b_zone_hi[bi] = hi
    bounds, iv_corner, iv_straight, iv_corner_no, slopes = \
        tpl.course_arrays
    ba = tpl.branch_arrays
    skill_mask = np.zeros(len(tpl.plan_skill_ids), dtype=np.int64)
    unknown_flags = np.zeros(len(tpl.unknown_names), dtype=np.bool_)
    fired_by_phase = np.zeros((n, 4), dtype=np.int64)
    # eff_*/ev_* 只读已写区间（< eff_count / < ev_n），empty 免清零
    eff_kind = np.empty((n, MAX_EFFECTS), dtype=np.int64)
    eff_value = np.empty((n, MAX_EFFECTS), dtype=np.float64)
    eff_until = np.empty((n, MAX_EFFECTS), dtype=np.float64)
    eff_count = np.zeros(n, dtype=np.int64)
    ev_type = np.empty(MAX_EVENTS, dtype=np.int64)
    ev_horse = np.empty(MAX_EVENTS, dtype=np.int64)
    ev_skill = np.empty(MAX_EVENTS, dtype=np.int64)
    ev_branch = np.empty(MAX_EVENTS, dtype=np.int64)
    ev_time = np.empty(MAX_EVENTS, dtype=np.float64)
    ev_pos = np.empty(MAX_EVENTS, dtype=np.float64)
    ev_boost = np.zeros(MAX_EVENTS, dtype=np.float64)
    ev_f = np.zeros((MAX_EVENTS, 7), dtype=np.float64)
    ev_i = np.zeros((MAX_EVENTS, 4), dtype=np.int64)
    ck_mask = 0
    if "change_order_sign" in tpl.cond_keys:
        ck_mask |= 1
    if "is_behind_in" in tpl.cond_keys:
        ck_mask |= 2
    if "lastspurt_full" in tpl.cond_keys:
        ck_mask |= 4
    if "other_advantage" in tpl.cond_keys:
        ck_mask |= 8
    if "start_flags" in tpl.cond_keys:
        ck_mask |= 16
    if "order_rate_continue" in tpl.cond_keys:
        ck_mask |= 32
    if "counters" in tpl.cond_keys:
        ck_mask |= 64
    if "spatial_keys" in tpl.cond_keys:
        ck_mask |= 128
    if "slope_keys" in tpl.cond_keys:
        ck_mask |= 256
    if "course_meta" in tpl.cond_keys:
        ck_mask |= 512
    nu = tpl.used_ids.shape[0]
    used_any = np.zeros((n, nu), dtype=np.bool_)
    used_b1 = np.zeros((n, nu), dtype=np.bool_)
    wiz_count = np.zeros(n, dtype=np.int64)
    wiz_total = np.zeros(n, dtype=np.float64)
    ev_n, overflow = _kernel(
        np.int64(seed), tpl.params_arr, tpl.G, F, I, B, tpl.D.copy(), tpl.S,
        bounds, iv_corner, iv_straight, iv_corner_no, slopes,
        tpl.cand, tpl.cand_off, tpl.plan_off,
        ba[0], ba[1], ba[2], ba[3], ba[4],
        b_zone_lo, b_zone_hi, ba[5], ba[6], ba[7], ba[8],
        ba[9], ba[10], b_active,
        tpl.group_arrays[0], tpl.group_arrays[1],
        tpl.term_arrays[0], tpl.term_arrays[1], tpl.term_arrays[2],
        tpl.term_arrays[3], tpl.term_arrays[4], tpl.term_arrays[5],
        tpl.term_arrays[6], tpl.term_arrays[7], tpl.term_arrays[8],
        tpl.term_arrays[9],
        z_a, z_b,
        tpl.effect_arrays[0], tpl.effect_arrays[1],
        tpl.effect_arrays[2], tpl.effect_arrays[3],
        skill_mask, np.zeros(tpl.nb, dtype=np.bool_),
        np.zeros(tpl.nb, dtype=np.float64), unknown_flags, fired_by_phase,
        eff_kind, eff_value, eff_until, eff_count,
        ev_type, ev_horse, ev_skill, ev_branch, ev_time, ev_pos, ev_boost,
        ev_f, ev_i, tpl.sl_base, tpl.mech_coef, tpl.stamina_table[0],
        tpl.stamina_table[1], tpl.stamina_table[2], tpl.stamina_table[3],
        tpl.b_boost, tpl.e_boostable, wiz_count, wiz_total,
        _PURPOSE_BYTES, _PURPOSE_LEN,
        bool(enable_compete_fight), bool(enable_extra), bool(enable_slope),
        "extra_power" in tpl.green_fixes,
        "wiz_aptitude_order" in tpl.green_fixes,
        bool(enable_stamina_keep), float(stamina_keep_coef),
        bool(enable_compete_before_spurt),
        compete_before_spurt_formula == "new",
        bool(enable_secure_lead), secure_lead_formula == "new",
        tpl.used_ids, used_any, used_b1, np.int64(ck_mask),
        bool(enable_pm_speedup), bool(enable_pm_overtake),
        pm_latch_down == "continue",
        bool(enable_conserve_power), bool(enable_stamina_limit),
        0 if stamina_limit_trigger == "max_spurt_speed" else 1)
    if overflow:
        from .experimental_conserve_solver import simulate as _simulate_exp
        return _simulate_exp(
            params, course, specs, seed=seed, skill_table=skill_table,
            ground_condition=ground_condition, season=season,
            track_id=track_id, weather=weather,
            enable_compete_fight=enable_compete_fight,
            enable_extra=enable_extra, enable_slope=enable_slope,
            enable_wiz_limit_break=tpl.wiz_enabled,
            wiz_limit_break_mode=tpl.wiz_mode,
            wiz_limit_break_alignment=tpl.wiz_alignment,
            green_fixes=tpl.green_fixes,
            enable_stamina_keep=enable_stamina_keep,
            stamina_keep_coef=stamina_keep_coef,
            enable_compete_before_spurt=enable_compete_before_spurt,
            compete_before_spurt_formula=compete_before_spurt_formula,
            enable_secure_lead=enable_secure_lead,
            secure_lead_formula=secure_lead_formula,
            enable_conserve_power=enable_conserve_power,
            enable_stamina_limit=enable_stamina_limit,
            stamina_limit_trigger=stamina_limit_trigger,
            condition_keys=condition_keys, race_grade=race_grade,
            is_dirtgrade=is_dirtgrade,
            enable_pm_speedup=enable_pm_speedup,
            enable_pm_overtake=enable_pm_overtake,
            pm_latch_down=pm_latch_down)
    events = []
    for i in range(ev_n):
        t, h = int(ev_type[i]), int(ev_horse[i])
        if t == 0:
            event = {"type": "skill", "horse": specs[h].name,
                     "skill_id": int(ev_skill[i]),
                     "branch": int(ev_branch[i]),
                     "time_s": float(ev_time[i]),
                     "pos_m": float(ev_pos[i])}
            if tpl.wiz_enabled:
                event["wiz_boost_pct"] = float(ev_boost[i])
            events.append(event)
        elif t == 3:
            events.append({"type": "compete_fight", "horse": h,
                           "time_s": float(ev_time[i]),
                           "pos_m": float(ev_pos[i])})
        elif t == 4:
            events.append({
                "type": "stamina_keep", "horse": h,
                "time_s": float(ev_time[i]), "pos_m": float(ev_pos[i]),
                "section": int(ev_i[i, 0]),
                "need_ratio": float(ev_f[i, 0]),
                "coef": float(ev_f[i, 1]),
                "notice_probability": float(ev_f[i, 2]),
                "formula_status": "candidate_unverified_server_formula"})
        elif t == 5:
            events.append({
                "type": "stamina_keep_end", "horse": h,
                "time_s": float(ev_time[i]), "pos_m": float(ev_pos[i]),
                "reason": "heal",
                "formula_status": "candidate_unverified_server_formula"})
        elif t == 6:
            branch = {0: "old", 1: "far", 2: "near"}[int(ev_i[i, 3])]
            event = {
                "type": "compete_before_spurt", "horse": h,
                "time_s": float(ev_time[i]), "pos_m": float(ev_pos[i]),
                "section": int(ev_i[i, 0]),
                "bonus": float(ev_f[i, 0]), "hp_cost": float(ev_f[i, 1]),
                "probability": float(ev_f[i, 2]), "branch": branch,
                "near_count": int(ev_i[i, 1]),
                "same_style_near_count": int(ev_i[i, 2]),
                "gap_to_top_m": float(ev_f[i, 3]),
                "hp_ratio": float(ev_f[i, 4]),
                "stamina_keep_active": False,
                "formula": compete_before_spurt_formula,
                "formula_status": "candidate_empirical_20261227"
                if compete_before_spurt_formula == "new"
                else "falsified_old_candidate_ablation_only"}
            if trace_type8:
                tick = int(round(float(ev_time[i]) / TICK_SECONDS))
                event["tick"] = tick
                event["check_index"] = 1 + int(round(
                    (tick - int(I[h, 40])) / COMPETE_LEAD_CHECK_TICKS))
            events.append(event)
        elif t == 7:
            events.append({
                "type": "secure_lead", "horse": h,
                "time_s": float(ev_time[i]), "pos_m": float(ev_pos[i]),
                "section": int(ev_i[i, 0]),
                "bonus": float(ev_f[i, 0]), "hp_cost": float(ev_f[i, 1]),
                "probability": float(ev_f[i, 2]),
                "gap_to_top_m": float(ev_f[i, 3]),
                "trigger_gap_m": float(ev_f[i, 4]),
                "distance_ratio": float(ev_f[i, 5])
                if ev_f[i, 5] >= 0 else None,
                "opponent_ahead": bool(ev_i[i, 2])
                if (secure_lead_formula == "new" and ev_i[i, 3] == 1)
                else None,
                "trigger_base_m": float(ev_f[i, 6])
                if (secure_lead_formula == "new" and ev_i[i, 3] == 1)
                else None,
                "stamina_keep_active": bool(ev_i[i, 1]),
                "formula": secure_lead_formula,
                "formula_status": "candidate_empirical_20261228"
                if secure_lead_formula == "new"
                else "falsified_old_candidate_ablation_only"})
        elif t == 8:
            events.append({"type": "release_conserve_power", "horse": h,
                           "time_s": float(ev_time[i]),
                           "pos_m": float(ev_pos[i]),
                           "duration_s": float(ev_f[i, 0]),
                           "gauge": float(ev_f[i, 1]),
                           "accel": float(ev_f[i, 2])})
        elif t == 9:
            events.append({
                "type": "stamina_limit_break", "horse": h,
                "time_s": float(ev_time[i]),
                "pos_m": float(ev_pos[i]),
                "target_speed_add": float(ev_f[i, 0]),
                "stamina_input": float(ev_f[i, 1]),
                "distance_coef": float(ev_f[i, 2]),
                "random_coef": float(ev_f[i, 3]),
                "table_type": int(I[h, 33]),
                "trigger": stamina_limit_trigger,
                "formula_status": "candidate_unverified_server_formula",
                "power_table_rule": "unmodelled_static_probabilities"})
        else:
            events.append({"type": "temptation_start" if t == 1
                           else "temptation_end",
                           "horse": specs[h].name,
                           "time_s": float(ev_time[i]),
                           "pos_m": float(ev_pos[i])})
    unknown_keys = set(tpl.unknown_static)
    for name, flag in zip(tpl.unknown_names, unknown_flags):
        if flag:
            unknown_keys.add(name)
    fired = [set() for _ in range(n)]
    for idx, (h, sid) in enumerate(tpl.plan_skill_ids):
        if skill_mask[idx]:
            fired[h].add(sid)
    order_idx = sorted(range(n), key=lambda h: (
        0, F[h, 23]) if B[h, 0] else (1, -F[h, 0], F[h, 7], I[h, 0]))
    return {
        "course_id": tpl.course_id, "distance_m": tpl.distance_m,
        "seed": seed, "params_version": tpl.params_version,
        "enable_compete_fight": enable_compete_fight,
        "enable_extra": enable_extra, "enable_slope": enable_slope,
        "enable_wiz_limit_break": tpl.wiz_enabled,
        "wiz_limit_break_mode": tpl.wiz_mode,
        "wiz_limit_break_alignment": tpl.wiz_alignment,
        "green_fixes": sorted(tpl.green_fixes),
        "condition_keys": sorted(tpl.cond_keys),
        "enable_compete_before_spurt": enable_compete_before_spurt,
        "compete_before_spurt_formula": compete_before_spurt_formula,
        "enable_secure_lead": enable_secure_lead,
        "secure_lead_formula": secure_lead_formula,
        "enable_stamina_keep": enable_stamina_keep,
        "stamina_keep_coef": stamina_keep_coef,
        "enable_conserve_power": enable_conserve_power,
        "enable_stamina_limit": enable_stamina_limit,
        "stamina_limit_trigger": stamina_limit_trigger,
        "results": [{"order": rank, "name": specs[h].name,
                     "finish_time_s": float(F[h, 23]),
                     "hp_left": float(F[h, 4]),
                     "max_velocity": float(F[h, 3]),
                     "spurt_start_m": float(F[h, 9]),
                     "extra_active": bool(B[h, 3]),
                     "compete_fight_count": int(I[h, 10]),
                     "compete_bs_count": int(I[h, 21]),
                     "compete_bs_sk_suppressed_checks": int(I[h, 25]),
                     "secure_lead_count": int(I[h, 26]),
                     "stamina_keep_count": int(I[h, 17]),
                     "stamina_limit_count": int(I[h, 32]),
                     "stamina_limit_add": float(F[h, 39]),
                     "stamina_limit_input": float(F[h, 40]),
                     "stamina_limit_random_coef": float(F[h, 41]),
                     "conserve_release_count": int(I[h, 31]),
                     "conserve_duration_s": float(F[h, 36]),
                     "conserve_gauge": float(F[h, 31]),
                     "wiz_limit_break_count": int(wiz_count[h]),
                     "wiz_limit_break_boost_total": float(wiz_total[h]),
                     "wiz_limit_break_input": float(tpl.wiz_input[h])
                     if wiz_count[h] else 0.0,
                     "skills_fired": sorted(fired[h]),
                     "passive_skills": list(tpl.passive[h])}
                    for rank, h in enumerate(order_idx, start=1)],
        "events": events, "samples": [],
        "unknown_condition_keys": sorted(unknown_keys),
    }


def simulate_fast(params, course, specs, seed=0, skill_table=None,
                  sample=False, ground_condition=1, season=1, track_id=None,
                  weather=1, enable_compete_fight=True, enable_extra=True,
                  enable_slope=True,  # lens 适配：坡度候选默认开
                  # 贤さ突破+绿候选子集候选默认开【候选未定版】，
                  # 与实验求解器默认口径一致
                  enable_wiz_limit_break=True,
                  wiz_limit_break_mode="raw",
                  wiz_limit_break_alignment="floor",
                  green_fixes=skill_layer.GREEN_FIXES_CANDIDATE,
                  # SK+type8 新候选默认开、type10 新候选默认开【候选未定版】，
                  # 与实验求解器同名同默认
                  enable_stamina_keep=True,
                  stamina_keep_coef=STAMINA_KEEP_COEF_CANDIDATE,
                  enable_compete_before_spurt=True,
                  compete_before_spurt_formula="new",
                  enable_secure_lead=True,
                  secure_lead_formula="new",
                  # 积蓄 type6/耐力 type7 候选未定版：lens 适配默认开
                  # （与本仓实验求解器默认一致；jp-sim 默认关）；
                  # 变道未接入 fast（净退化默认关）
                  enable_conserve_power=True, enable_stamina_limit=True,
                  stamina_limit_trigger="max_spurt_speed",
                  condition_keys=skill_layer.CONDITION_KEYS_DEFAULT,
                  enable_pm_speedup=True, enable_pm_overtake=True,
                  pm_latch_down="continue",
                  race_grade=0, is_dirtgrade=0, trace_type8=False):
    if enable_stamina_limit and stamina_limit_trigger not in (
            "max_spurt_speed", "spurt_start"):
        raise ValueError(
            f"unknown stamina-limit trigger: {stamina_limit_trigger}")
    if sample or not isinstance(seed, int):
        from .experimental_conserve_solver import simulate as _simulate_exp
        return _simulate_exp(
            params, course, specs, seed=seed, skill_table=skill_table,
            sample=sample, ground_condition=ground_condition, season=season,
            track_id=track_id, weather=weather,
            enable_compete_fight=enable_compete_fight,
            enable_extra=enable_extra, enable_slope=enable_slope,
            enable_wiz_limit_break=enable_wiz_limit_break,
            wiz_limit_break_mode=wiz_limit_break_mode,
            wiz_limit_break_alignment=wiz_limit_break_alignment,
            green_fixes=green_fixes,
            enable_stamina_keep=enable_stamina_keep,
            stamina_keep_coef=stamina_keep_coef,
            enable_compete_before_spurt=enable_compete_before_spurt,
            compete_before_spurt_formula=compete_before_spurt_formula,
            enable_secure_lead=enable_secure_lead,
            secure_lead_formula=secure_lead_formula,
            enable_conserve_power=enable_conserve_power,
            enable_stamina_limit=enable_stamina_limit,
            stamina_limit_trigger=stamina_limit_trigger,
            condition_keys=condition_keys, race_grade=race_grade,
            is_dirtgrade=is_dirtgrade,
            enable_pm_speedup=enable_pm_speedup,
            enable_pm_overtake=enable_pm_overtake,
            pm_latch_down=pm_latch_down)
    key = _template_key(params, course, specs, skill_table,
                        ground_condition, season, track_id, weather,
                        green_fixes, enable_wiz_limit_break,
                        wiz_limit_break_mode, wiz_limit_break_alignment,
                        condition_keys=condition_keys, race_grade=race_grade,
                        is_dirtgrade=is_dirtgrade)
    tpl = _TEMPLATE_CACHE.get(key)
    if tpl is None:
        _TEMPLATE_STATS["miss"] += 1
        tpl = _build_template(params, course, specs, skill_table,
                              ground_condition, season, track_id, weather,
                              green_fixes, enable_wiz_limit_break,
                              wiz_limit_break_mode,
                              wiz_limit_break_alignment,
                              condition_keys=condition_keys,
                              race_grade=race_grade,
                              is_dirtgrade=is_dirtgrade)
        _TEMPLATE_CACHE[key] = tpl
        while len(_TEMPLATE_CACHE) > _TEMPLATE_CACHE_MAX:
            _TEMPLATE_CACHE.popitem(last=False)
    else:
        _TEMPLATE_STATS["hit"] += 1
        _TEMPLATE_CACHE.move_to_end(key)
    return _run_template(
        tpl, params, course, specs, seed, skill_table,
        ground_condition, season, track_id, weather,
        enable_compete_fight, enable_extra, enable_slope,
        enable_stamina_keep=enable_stamina_keep,
        stamina_keep_coef=stamina_keep_coef,
        enable_compete_before_spurt=enable_compete_before_spurt,
        compete_before_spurt_formula=compete_before_spurt_formula,
        enable_secure_lead=enable_secure_lead,
        secure_lead_formula=secure_lead_formula,
        enable_conserve_power=enable_conserve_power,
        enable_stamina_limit=enable_stamina_limit,
        stamina_limit_trigger=stamina_limit_trigger,
        condition_keys=condition_keys, race_grade=race_grade,
        is_dirtgrade=is_dirtgrade,
        enable_pm_speedup=enable_pm_speedup,
        enable_pm_overtake=enable_pm_overtake,
        pm_latch_down=pm_latch_down, trace_type8=trace_type8)
