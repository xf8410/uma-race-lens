"""马匹状态。对照 GlobalSim horse_types + race_field 的状态划分。

属性口径（722/旧引擎实读 + 日服1000包 HP 初值分层验证）：
最终属性 = 折半(面板) × 干劲系数 + 绿技能增量（绿不折半）；
智力再乘跑法适性。机制属性（全开阈值等）= 面板 × 干劲 + 绿增量。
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
    oonige: bool = False            # 大逃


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
    # 结果
    _spatial: dict = field(default_factory=dict)
    _stats: dict = field(default_factory=dict)
    _base_stats: dict = field(default_factory=dict)
    _mech_stats: dict = field(default_factory=dict)
    _blocker: object = None
    _blocker_gap: object = None
    _derived: object = None
    _ctx_static: object = None
    _blocker_candidates: object = None
    finished: bool = False
    finish_time_s: float = 0.0
    blocked_by: int = -1

    def _motivation_rate(self):
        return MOTIVATION_RATE.get(self.spec.motivation, 1.0)

    def stat(self, name):
        cache = self._stats
        value = cache.get(name)
        if value is None:
            value = effective_stat(getattr(self.spec, name)) \
                * self._motivation_rate() + self.stat_bonus.get(name, 0.0)
            if name == "wisdom":
                value *= APTITUDE_STYLE_WIZ[self.spec.style_aptitude]
            cache[name] = value
        return value

    def freeze_stats(self):
        """开赛结算后冻结属性缓存 (stat_bonus 此后不再变)。"""
        self._stats.clear(); self._mech_stats.clear()
        for name in STAT_NAMES:
            self.stat(name); self.mech_stat(name); self.base_stat(name)

    def base_stat(self, name):
        cache = self._base_stats
        value = cache.get(name)
        if value is None:
            value = effective_stat(getattr(self.spec, name)) \
                * self._motivation_rate()
            cache[name] = value
        return value

    def mech_stat(self, name):
        cache = self._mech_stats
        value = cache.get(name)
        if value is None:
            value = getattr(self.spec, name) * self._motivation_rate() \
                + self.stat_bonus.get(name, 0.0)
            cache[name] = value
        return value
