"""马匹状态。对照 GlobalSim horse_types + race_field 的状态划分。

属性口径（722/旧引擎实读 + 日服1000包 HP 初值分层验证）：
最终属性 = 折半(面板)(+队伍加成) × 干劲系数 + 赛道类型加成 + 绿技能增量
（绿不折半）+ 地面修正；智力为 Base×跑法适性后再加其余（绿不乘适性，
遗漏1修复开关 wiz_aptitude_order，关时旧口径）。机制属性（全开阈值等）
= 面板 × 干劲 + 绿增量（地面/队伍/赛道加成不进，候选标注）。
"""
from dataclasses import dataclass, field

from .constants import (APTITUDE_STYLE_WIZ, MOTIVATION_DEFAULT,
                        MOTIVATION_RATE, STATUS_OVERFLOW_RATE,
                        STATUS_THRESHOLD)

STAT_NAMES = ("speed", "stamina", "power", "guts", "wisdom")


def effective_stat(raw):
    """[实物] 超过 1200 的部分折半，五维全适用。"""
    if raw <= STATUS_THRESHOLD:
        return float(raw)
    return STATUS_THRESHOLD + (raw - STATUS_THRESHOLD) * STATUS_OVERFLOW_RATE


@dataclass(slots=True)
class HorseSpec:
    name: str
    style: int                      # 1逃 2先 3差 4追
    speed: float
    stamina: float
    power: float
    guts: float
    wisdom: float
    distance_aptitude: str = "A"
    surface_aptitude: str = "A"
    style_aptitude: str = "A"
    motivation: int = MOTIVATION_DEFAULT   # 干劲 1..5
    popularity: int = 0                    # 人气 1..9，0=未知
    skill_ids: tuple = ()
    # 队伍加成 singleModeTeamRank [722 Base 层]：half 后、干劲前加入；
    # 数值来源（队伍等级表）未入仓，由调用方传入，默认 0（1000局 team 全0）
    team_bonus: dict = field(default_factory=dict)
    oonige: bool = False            # 大逃
    # 条件键补全输入（默认未知不猜）：角色 id（is_exist_chara_id）、
    # 粉丝数（fan_count）、队伍 id（activate_count_all_team，
    # None/0=无队伍信息，计数恒 0）
    chara_id: int = 0
    fan_count: int = 0
    team_id: object = None
    is_player: bool = False  # 玩家马标记（viewer 键候选）


@dataclass(slots=True)
class HorseState:
    spec: HorseSpec
    index: int
    gate: int
    pos_m: float = 0.0
    lane: float = 0.0               # 归一化道宽
    velocity: float = 0.0
    max_velocity: float = 0.0
    hp: float = 0.0
    hp_max: float = 0.0
    hp_sub_mult: float = 1.0
    order: int = 0
    prev_order: int = 0
    start_delay_s: float = 0.0
    section: int = 0
    section_random_ms: float = 0.0
    # 绿技能属性增量（开赛结算）
    stat_bonus: dict = field(default_factory=dict)
    # 地面状况修正（与绿分开记账，遗漏6）；赛道类型加成 addX（遗漏8，
    # _baseAdjusted 层，智力在适性后加）；绿修复开关集（实验分支）
    ground_bonus: dict = field(default_factory=dict)
    course_bonus: dict = field(default_factory=dict)
    green_fixes: frozenset = frozenset()
    random_lot_values: dict = field(default_factory=dict)
    # 位置保持
    pk_mode: str = "none"           # none/speed_up/overtake/pace_up/pace_down
    pk_until_s: float = 0.0
    pk_next_check_s: float = 0.0
    # 焦躁
    temptation: bool = False
    temptation_section: int = -1
    temptation_next_check_s: float = 0.0
    temptation_deadline_s: float = 0.0
    temptation_style: int = 0
    temptation_count: int = 0
    temptation_rate_add: float = 0.0
    # 冲刺/全开
    spurt_planned: bool = False
    spurt_start_m: float = 0.0
    spurt_speed_ms: float = 0.0
    extra_active: bool = False
    extra_target_add: float = 0.0
    # 耐力胜负（实验）：达到规划最高冲刺速度后追加目标速度
    stamina_limit_active: bool = False
    stamina_limit_count: int = 0
    stamina_limit_add: float = 0.0
    stamina_limit_input: float = 0.0
    stamina_limit_random_coef: float = 0.0
    # 积蓄脚力（实验）：区间台账、冷却、冲刺释放
    conserve_gauge: float = 0.0
    conserve_gain_elapsed: float = 0.0
    conserve_gain_threshold: object = None
    conserve_initial_power: object = None
    conserve_previous_rate: float = 0.0
    conserve_was_blocked: bool = False
    conserve_was_rushing: bool = False
    conserve_rushing_seen: bool = False
    conserve_cutoff_observed: bool = False
    conserve_unsupported: bool = False
    conserve_released: bool = False
    conserve_release_count: int = 0
    conserve_duration_s: float = 0.0
    conserve_release_until_s: float = 0.0
    conserve_accel: float = 0.0
    # 坡度（实验开关）
    down_slope_mode: bool = False
    down_slope_count: int = 0
    down_slope_check_count: int = 0
    down_slope_next_check_s: float = 0.0
    slope_per: float = 0.0
    # 技能
    active_effects: list = field(default_factory=list)   # dict(kind,value,until_s)
    fired_skill_ids: set = field(default_factory=set)
    # 分支级冷却/发动史（lens 范式）：(skill_id, branch) -> 冷却结束时刻
    branch_cooldown_until: dict = field(default_factory=dict)
    fired_branches: dict = field(default_factory=dict)  # skill_id -> set(branch)
    passive_skill_ids: set = field(default_factory=set)
    skill_plan: list = field(default_factory=list)
    skill_prepared: bool = False
    succession_count: int = 0
    lot_ok: dict = field(default_factory=dict)           # skill_id -> bool（开赛预抽）
    random_zones: dict = field(default_factory=dict)     # (skill,branch,var,value)->[(a,b)]
    pre_latched: set = field(default_factory=set)        # (skill,branch)
    fired_by_phase: list = field(default_factory=lambda: [0, 0, 0, 0])
    fired_heal_count: int = 0
    # 贤さ突破（候选默认开、未定版）
    wiz_limit_break_count: int = 0
    wiz_limit_break_boost_total: float = 0.0
    wiz_limit_break_input: float = 0.0
    # 变道（实验）
    lane_move_speed: float = 0.0
    blocked_ticks: int = 0
    # 取位 CompeteBeforeSpurt（type8，实验）/ 持久力温存 StaminaKeep
    # （type9，实验）：SK active 时 type8 不启动
    compete_bs_active: bool = False
    compete_bs_until_s: float = 0.0
    compete_bs_next_check_s: float = 0.0
    compete_bs_next_check_tick: int = -1
    compete_bs_active_until_tick: int = 0
    compete_bs_cooldown_until_tick: int = 0
    compete_bs_count: int = 0
    compete_bs_bonus: float = 0.0
    compete_bs_sk_suppressed_checks: int = 0
    # 领先确保 SecureLead（type10，实验开关默认关、候选未定版）
    secure_lead_active: bool = False
    secure_lead_until_s: float = 0.0
    secure_lead_next_check_s: float = 0.0
    secure_lead_next_check_tick: int = -1
    secure_lead_active_until_tick: int = 0
    secure_lead_cooldown_until_tick: int = 0
    secure_lead_count: int = 0
    secure_lead_bonus: float = 0.0
    stamina_keep_active: bool = False
    stamina_keep_count: int = 0
    stamina_keep_check_count: int = 0
    stamina_keep_next_check_tick: object = None
    stamina_keep_heal_seen: int = 0
    # 追比（CompeteFight）
    compete_active: bool = False
    compete_timer_s: float = 0.0
    compete_fight_count: int = 0
    compete_group_seen: bool = False
    # 空间条件计时器
    blocked_front_time: float = 0.0
    blocked_side_time: float = 0.0
    infront_near_time: float = 0.0
    behind_near_time: float = 0.0
    behind_near_set1_time: float = 0.0
    overtake_time: float = 0.0
    change_order_onetime: int = 0
    # 条件键补全状态（2026-12-27 审计 50 键接入，开关集见 skills）
    condition_keys: frozenset = frozenset()
    order_up_middle: int = 0        # 中盘累计超越次数（名次前进计数）
    order_up_end_after: int = 0     # 终盘后累计超越
    order_up_finalcorner_after: int = 0  # 最终弯后累计超越
    order_rate_continue: dict = field(default_factory=dict)  # 键->已锁存
    order_rate_continue_timer: dict = field(default_factory=dict)
    last_straight_seen: bool = False
    last_straight_onetime: bool = False
    prev_lane: float = 0.0
    move_lane_dir: int = 0          # 0 不变道 1/2 变道方向[候选]
    overtake_no_order_up_time: float = 0.0  # 追前马未超越持续秒[候选]
    other_advantage_type: int = 0   # 他马最近发动优势技能效果类型
    other_advantage_time_s: float = -1.0
    popularity_top_advantage: bool = False  # 人气1已发动优势技能
    popularity_top_time_s: float = -1.0
    finalcorner_seen: bool = False
    param_skill_count: int = 0  # 持有属性类技能数[候选口径]
    # 结果
    _spatial: dict = field(default_factory=dict)
    _stats: dict = field(default_factory=dict)
    _base_stats: dict = field(default_factory=dict)
    _mech_stats: dict = field(default_factory=dict)
    _blocker: object = None
    _blocker_gap: object = None
    _derived: object = None
    _ctx_static: object = None
    _style_counts: object = None
    _blocker_candidates: object = None
    finished: bool = False
    finish_time_s: float = 0.0
    blocked_by: int = -1

    def _motivation_rate(self):
        return MOTIVATION_RATE.get(self.spec.motivation, 1.0)

    def freeze_stats(self):
        """开赛结算后冻结属性缓存（绿/地面/队伍/赛道结算后恒定；
        动态属性效果发动时 skills._apply 清 _stats/_mech_stats）。"""
        self._stats.clear(); self._base_stats.clear()
        self._mech_stats.clear()
        for name in STAT_NAMES:
            self.stat(name); self.mech_stat(name); self.base_stat(name)

    def stat(self, name):
        """最终属性。遗漏1修复（wiz_aptitude_order）：722 顺序为
        BaseWiz×跑法适性+addWiz 后再加技能修正，绿智力不乘适性；
        旧口径 (Base+绿)×适性 在适性≠A 时把绿打折/放大。
        遗漏6/8：地面修正、赛道类型加成分开记账后在此汇总
        （开关关时 ground/course 恒 0、地面混入 stat_bonus 旧口径）。"""
        cache = self._stats
        value = cache.get(name)
        if value is None:
            green = self.stat_bonus.get(name, 0.0)
            ground = self.ground_bonus.get(name, 0.0) \
                if "ground_separate" in self.green_fixes else 0.0
            course = self.course_bonus.get(name, 0.0) \
                if "team_course_bonus" in self.green_fixes else 0.0
            if name == "wisdom" \
                    and "wiz_aptitude_order" in self.green_fixes:
                value = self.base_stat(name) \
                    * APTITUDE_STYLE_WIZ[self.spec.style_aptitude] \
                    + course + green + ground
            else:
                value = self.base_stat(name) + course + green + ground
                if name == "wisdom":
                    value *= APTITUDE_STYLE_WIZ[self.spec.style_aptitude]
            cache[name] = value
        return value

    def base_stat(self, name):
        """base_* 条件/发动率口径：折半(+队伍加成)×干劲，不含绿/适性。
        遗漏7：队伍加成在 Base 层（half 后、干劲前，722 RaceParameter）。"""
        cache = self._base_stats
        value = cache.get(name)
        if value is None:
            value = effective_stat(getattr(self.spec, name))
            if "team_course_bonus" in self.green_fixes:
                value += self.spec.team_bonus.get(name, 0.0)
            value *= self._motivation_rate()
            cache[name] = value
        return value

    def mech_stat(self, name):
        """机制属性：面板×干劲+绿增量（全开 2000 阈值/贤さ突破入参
        口径，原始侧候选）。遗漏6：ground_separate 开时地面修正不进
        mech（旧口径混在 stat_bonus 里默认含，722 地面/赛道加成在
        _baseAdjusted 层、原始侧是否含未知，现标注为不含）；
        队伍/赛道加成同理不进。"""
        cache = self._mech_stats
        value = cache.get(name)
        if value is None:
            value = getattr(self.spec, name) * self._motivation_rate() \
                + self.stat_bonus.get(name, 0.0)
            cache[name] = value
        return value
