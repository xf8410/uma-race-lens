"""逐帧赛道模拟器核心。15 tick/秒固定步长；机制来源：race-paramdefine.json 数值 +
《大赛理论 5.1》公式 + POSITION-KEEP-OFFICIAL.md。未知/简化机制见 STUBS.md。
接口：simulate(race_config, horses, seed) -> dict（JSON 可序列化）。"""
import math
from .params import load_params
from .course import load_course
from .rng import SubstreamRng
from . import skills as sk
from . import wizbuff

DT = 1.0 / 15.0
STYLES = {1: "逃", 2: "先", 3: "差", 4: "追"}          # running_style 编码同 masterdb
STYLE_ALIAS = {"逃": 1, "先": 2, "差": 3, "追": 4, "大逃": 1,
               "nige": 1, "senko": 2, "sashi": 3, "oikomi": 4, "oonige": 1}
PHASE_KEYS = ["Start", "Middle", "End", "Last"]
# 距离适性系数（理论5.1）：终盘速度项 / 加速度项
# 适性系数表 master 实物（race_proper_*_rate，id 8=S..1=G，万分比）；
# 距离适性 speed/power 两列与原理论表逐格一致（S-17 来源升级）
DIST_APT_SPEED = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8, "D": 0.6, "E": 0.4, "F": 0.2, "G": 0.1}
DIST_APT_ACCEL = {"S": 1.0, "A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0, "E": 0.6, "F": 0.5, "G": 0.4}
GROUND_APT_ACCEL = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8, "D": 0.7,
                    "E": 0.5, "F": 0.3, "G": 0.1}  # race_proper_ground_rate
STYLE_APT_WIZ = {"S": 1.1, "A": 1.0, "B": 0.85, "C": 0.75, "D": 0.6,
                 "E": 0.4, "F": 0.2, "G": 0.1}  # race_proper_runningstyle_rate
MOTIVATION_RATE = {1: 0.96, 2: 0.98, 3: 1.0, 4: 1.02, 5: 1.04}  # race_motivation_rate
BASHIN_M = 2.5        # STUB S-11: 1马身≈2.5m
SLOPE_GRADE = 1.5     # S-05 回退坡度%（无官方坡度数值的赛道/内联赛道）

def adjust_raw_status(x):
    """原始属性 >1200 部分折半（RaceParameter STATUS_THRESHOLD=1200；
    真实包 HP 初值 9/9 精确复现，见 validation/ENGINE-CALIB-SECOND.md）。"""
    return 1200.0 + (x - 1200.0) * 0.5 if x > 1200.0 else float(x)

def _style_of(h):
    s = h.get("style", h.get("running_style", 2))
    if isinstance(s, str):
        return STYLE_ALIAS.get(s, 2), (s in ("大逃", "oonige") or bool(h.get("oonige")))
    return int(s), bool(h.get("oonige"))

class Horse:
    pass

def _rank_key(h):
    """名次排序键：已冲线的按冲线时刻（冲线后 pos 都停在终点）；其余位置优先，
    位置相同（开闸瞬间全员 0m）时按出闸延迟、闸位定先后，不依赖 horses 列表顺序。"""
    if h.finished:
        return (0, h.finish_time, h.start_delay, h.gate, h.idx)
    return (1, -h.pos, h.start_delay, h.gate, h.idx)

PHASE_BOUNDS = [(0.0, 1/6), (1/6, 2/3), (2/3, 5/6), (5/6, 1.0)]  # 距离分数

def _phase_of(frac):
    return 0 if frac < 1/6 else 1 if frac < 2/3 else 2 if frac < 5/6 else 3

def _phase_part(frac, part):
    """phase_firsthalf/laterhalf/firstquarter 的游戏值[推断·强，CONDITION-KEYS §4.4]：
    处于某阶段的前半/后半/前1/4 时返回该阶段号，否则哨兵 -1（区外返回值待代码确认）。
    旧版 phase_firsthalf 给布尔：==1 被放宽到任意阶段前半、==3 永假。"""
    phase = _phase_of(frac)
    a, b = PHASE_BOUNDS[phase]
    if part == "firsthalf":
        return phase if frac < (a + b) / 2 else -1
    if part == "laterhalf":
        return phase if frac >= (a + b) / 2 else -1
    return phase if frac < a + (b - a) / 4 else -1  # firstquarter

# paramdefine 横向距离为归一化值，换算到引擎 lane(m) 的系数[推断]：
# Near.LaneDistanceThreshold=0.1667*11.25=1.875m 与理论 near_count「横向<3马宽」
# 及引擎既有阈值吻合；Skill.InfrontHorseNearLaneDistance=0.0556*11.25=0.625m=1马宽
# 与字典 infront_near_lane_time「横向<1马宽」吻合。见 STUBS S-21。
LANE_SCALE = 11.25
# 变道速度上限/下限：IL2CPP RaceUtil.LANE_MOVE_SPEED_MAX=0.6 / MIN=0
# （il2cpp/slices/umamusume.standalone_simulator.t48.cs:11071-11073），
# 单位为归一化道宽/s（1道宽=11.25m），clamp 作用于「当前变道速度+技能补正」，
# 方向补正在 clamp 之外。定案见 engine/LANE-SPEED-RECONCILE.md。
LANE_MOVE_SPEED_MAX = 0.6
LANE_MOVE_SPEED_MIN = 0.0
LANE_MAX_M = 18.0  # 引擎 lane(m) 上限（STUB S-06，非赛道实物最大道宽）

def calc_initial_lane_norm(horse_index, lane_type=2, is_half_gate=False,
                           max_lane_distance=1.6, horse_num=9,
                           is_outer_place=False):
    """初始跑道归一化道宽（Gallop CalcInitialLane #788 实读，
    il2cpp/gallop-slice/FORMULAS-STANDALONE.md §4）：每闸 1/18 道宽，
    ExtraSpaceAfter9/14/8 附加 1/30、0.103333、1/30，外侧赛场镜像。
    比较等号归属为反编译伪影，阈值与常数实读。"""
    if is_outer_place:
        base = max_lane_distance - (horse_num - horse_index) / 18.0
    else:
        base = horse_index / 18.0
    extra = 0.0
    if lane_type == 1:      # ExtraSpaceAfter9
        if not is_outer_place and horse_index > 8:
            extra = 1.0 / 30.0
        elif is_outer_place and horse_index < horse_num - 9:
            extra = -1.0 / 30.0
    elif lane_type == 3:    # ExtraSpaceAfter14
        if horse_index > 13:
            extra = 0.103333
    elif lane_type == 4:    # ExtraSpaceAfter8
        if not is_half_gate and horse_index > 7:
            extra = 1.0 / 30.0
    return base + extra

def calc_block_cap_rate(gap, P):
    """封堵上限系数（Gallop CalcMaxSpeedBlock 实读）：gap 线性插值。"""
    blk = P["Block"]
    t = min(1.0, max(0.0, gap / blk["FrontBlockDistanceGap"]))
    return (blk["FrontBlockMaxSpeedRateMin"]
            + (blk["FrontBlockMaxSpeedRateMax"]
               - blk["FrontBlockMaxSpeedRateMin"]) * t)

# 前方封堵梯形收窄常数：HorseRaceAIBase._CheckFrontBlock 硬编码 0.6
# （722 反编译 :934-956 实读，719 切片一致；paramdefine 无此字段）。
# 见 COLLISION-BLOCK.md §2 / COLLISION-TRAPEZOID-FIX.md。
FRONT_BLOCK_LANE_SHRINK = 0.6

def front_block_half_width_m(gap, P):
    """前方封堵梯形横向半宽（引擎 lane 米制）：
    (1 - 0.6*gap/FrontBlockDistanceGap) * FrontBlockLaneGap * LANE_SCALE。
    gap=0 时 0.469m（0.75 马宽），gap=1m 时 0.328m，gap=2m 时 0.188m
    （米数带 LANE_SCALE=11.25 换算推断，道宽/马宽口径为准）。"""
    blk = P["Block"]
    return ((1.0 - FRONT_BLOCK_LANE_SHRINK * gap / blk["FrontBlockDistanceGap"])
            * blk["FrontBlockLaneGap"] * LANE_SCALE)

def is_front_blocked(gap, lane_gap_m, P):
    """前方封堵判定（_CheckFrontBlock 实读）：0<gap<2m 且
    |laneGap| <= 梯形半宽（等号成立，722 原式 !(half-laneGapAbs<0)）。
    旧版矩形半宽 FrontBlockLaneGap*11.25+0.5=0.969m（+0.5 自创宽容）
    横向宽 2~5 倍、系统性高估堵车，2026-12-23 修正为梯形。"""
    return (0.0 < gap < P["Block"]["FrontBlockDistanceGap"]
            and abs(lane_gap_m) <= front_block_half_width_m(gap, P))

def calc_decl_rate(phase, hp, is_pasedown, P):
    """减速度率（Gallop CalcDeclPerSec 实读）：phase->PaseDown覆盖->hp地板。"""
    dec = [P["declRateStart"], P["declRateMiddle"],
           P["declRateEnd"], P["declRateEnd"]][phase]
    if is_pasedown:
        dec = P["DeclRatePositionKeepPaseDown"]
    if hp <= 0:
        dec = max(dec, P["declRateHpZero"])
    return dec

def lane_move_target_speed_norm(power, phase, order, lane_m, P):
    """目标变道速度（道宽/s）：laneMoveSpeedBase*(laneMoveSpeedAdd
    +laneMoveSpeedPowCoef*最终力量)*补正。常数 paramdefine 实物，
    公式结构理论5.1 §11。补正：序/中盘起步补正 1+laneMoveSpeedOutCoef
    *(当前道宽/最大道宽)（理论限首个变道检查点前，引擎无检查点数据，
    以 phase<2 近似、最大道宽以 LANE_MAX_M 代理，STUB S-06）；
    终/最终盘名次补正 1+名次*0.01（0.01 无 paramdefine 对应字段，C级）。"""
    v = P["laneMoveSpeedBase"] * (P["laneMoveSpeedAdd"]
                                  + P["laneMoveSpeedPowCoef"] * power)
    if phase < 2:
        v *= 1.0 + P["laneMoveSpeedOutCoef"] * min(1.0, lane_m / LANE_MAX_M)
    else:
        v *= 1.0 + order * 0.01
    return v

def lane_move_actual_speed_ms(current_norm, skill_corr_norm, inward, lane_m):
    """实际变道速度（m/s）：clamp(当前+技能补正, MIN, MAX)*方向补正*11.25。
    方向补正：向外=1；向内=1+当前道宽位置（理论5.1 §11，符号已分离）。"""
    v = max(LANE_MOVE_SPEED_MIN,
            min(LANE_MOVE_SPEED_MAX, current_norm + skill_corr_norm))
    if inward:
        v *= 1.0 + lane_m / LANE_SCALE
    return v * LANE_SCALE
ORDER_RATE_CONTINUE_GRACE_SEC = 5.0  # 理论5.1: order_rate_inxx_continue 前5秒不计[推断]

def rank_threshold(value_pct, field_size):
    """百分比阈值四舍五入转名次（.5 向上），与 skills.OrderRate 同口径。"""
    return int(value_pct / 100.0 * max(1, field_size) + 0.5)

def _order_in_rate(order, field_size, value_pct, mode="rank_round"):
    """名次是否在前 value_pct% 内（order_rate<=V / inXX_continue 共用）。"""
    if mode == "continuous":
        return order / max(1, field_size) * 100 <= value_pct
    return order <= rank_threshold(value_pct, field_size)

class _OrderHistory:
    """名次历史计数[推断，STUBS S-21]：
    - change_order_up_{middle,end_after,finalcorner_after}：进入该区段时的名次
      减去区段内最佳名次（净提升位数，单调不减，抗逐帧抖动；逐次事件计数
      还是净提升待代码复核）；
    - order_rate_{in,out}XX_continue：开赛 5 秒宽限后是否始终在前 XX% 内/外
      （in 类理论5.1，out 类对称推断；中断即永久为 0）。"""
    IN_THRESHOLDS = (20, 40, 50, 80)
    OUT_THRESHOLDS = (20, 40, 50, 70)
    def __init__(self):
        self.entry, self.best = {}, {}
        self.in_continue = {v: True for v in self.IN_THRESHOLDS}
        self.out_continue = {v: True for v in self.OUT_THRESHOLDS}
    def update(self, order, field_size, t, phase, is_finalcorner, mode="rank_round"):
        for key, active in (("middle", phase >= 1), ("end_after", phase >= 2),
                            ("finalcorner_after", is_finalcorner)):
            if active:
                if key not in self.entry:
                    self.entry[key] = self.best[key] = order
                else:
                    self.best[key] = min(self.best[key], order)
        if t >= ORDER_RATE_CONTINUE_GRACE_SEC:
            for v in self.IN_THRESHOLDS:
                if not _order_in_rate(order, field_size, v, mode):
                    self.in_continue[v] = False
            for v in self.OUT_THRESHOLDS:
                if _order_in_rate(order, field_size, v, mode):
                    self.out_continue[v] = False
    def change_order_up(self, key):
        return self.entry[key] - self.best[key] if key in self.entry else 0
    def ctx_values(self):
        out = {f"change_order_up_{k}": self.change_order_up(k)
               for k in ("middle", "end_after", "finalcorner_after")}
        out.update({f"order_rate_in{v}_continue": 1 if f else 0
                    for v, f in self.in_continue.items()})
        out.update({f"order_rate_out{v}_continue": 1 if f else 0
                    for v, f in self.out_continue.items()})
        return out

_RACE_MAP = None
def _race_row(race_id):
    """race.json 行（grade/is_dirtgrade 条件值的实物来源），缓存。"""
    global _RACE_MAP
    if _RACE_MAP is None:
        _RACE_MAP = {}
        import json as _json, os as _os
        for rel in ("data/master-cdn/race.json", "data/master/race.json"):
            path = _os.path.join(_os.path.dirname(__file__), "..", rel)
            if _os.path.isfile(path):
                try:
                    _RACE_MAP = {int(r["id"]): r for r in _json.load(open(path, encoding="utf-8"))}
                    break
                except Exception:
                    _RACE_MAP = {}
    return _RACE_MAP.get(int(race_id)) if race_id is not None else None

def simulate(race_config=None, horses=None, seed=0):
    cfg = dict(race_config or {})
    # 时间一致 CRN：全部随机量按 (seed, slot, stream, counter) 哈希派生，
    # 加技能不扰动他人随机流（OPTIMIZATION-LOOP §3.1，见 engine/rng.py）
    rng = SubstreamRng(seed)
    P, param_src = load_params(cfg.get("paramdefine_path"))
    course = load_course(cfg)
    dist = course.distance
    base_speed = (P["raceBaseSpeedBaseSpeed"]
                  - (dist - P["raceBaseSpeedBaseDistance"]) / P["raceBaseSpeedDistanceRate"])
    ground = cfg.get("ground_type", 1 if course.raw.get("surface") != "ダート" else 2)
    ground_condition = min(4, max(1, int(cfg.get("ground_condition", 1))))  # 1良2稍重3重4不良
    _garr = P["_groundModifierParamDirt" if ground == 2 else "_groundModifierParamTurf"]["Array"]
    gmod = _garr[ground_condition - 1]
    _dc = course.raw.get("distance_class", "")
    distance_type = ({"短距離": 1, "マイル": 2, "中距離": 3, "長距離": 4}.get(_dc)
                     or (1 if dist <= 1400 else 2 if dist <= 1800 else 3 if dist <= 2400 else 4))
    stub_hits, events = set(), []
    if course.stub:
        stub_hits.add("course:STUB-builtin-tokyo1600")

    # ---------- 初始化马娘 ----------
    hs = []
    for i, spec in enumerate(horses or []):
        h = Horse()
        h.idx, h.name = i, spec.get("name", f"H{i+1}")
        h.style, h.oonige = _style_of(spec)
        st = spec.get("stats", spec)
        h.speed = float(st.get("speed", 1000)); h.stamina = float(st.get("stamina", 800))
        h.power = float(st.get("power", 900)); h.guts = float(st.get("guts", 500))
        h.wiz = float(st.get("wiz", 800))
        h.raw_stats = {"speed": h.speed, "stamina": h.stamina,
                       "power": h.power, "guts": h.guts, "wiz": h.wiz}
        # 原始属性 >1200 部分折半后转基础属性（cfg stat_half_over1200，
        # 2026-12-23 第二轮校准：722/Gallop RaceParameter STATUS_THRESHOLD
        # =1200 + AdjustRawStatus 0.5 结构、理论 5.1 §属性，且第一份真实包
        # 9/9 匹 HP 初值被 0.8*(half(面板耐力)*干劲+绿耐力)*跑法系数+距离
        # 精确复现，误差 ≤0.6。绿技能在折半+干劲之后加，不折半。
        # 2026-12-24 第三轮翻默认开（显式 False 可关），基线/矩阵整批重录，
        # 见 MODEL-ITERATION-THIRD.md。）
        if cfg.get("stat_half_over1200", True):
            for _k in ("speed", "stamina", "power", "guts", "wiz"):
                setattr(h, _k, adjust_raw_status(getattr(h, _k)))
        # 干劲修正（S-14）：基础属性 = 面板 × 干劲系数（master
        # race_motivation_rate；IL2CPP RaceParameter.AdjustByMotivation
        # 对五属性逐项乘算实证）。motivation 默认 3 = 1.0 不改变旧输入口径。
        _mot = MOTIVATION_RATE.get(int(spec.get("motivation", 3)), 1.0)
        h.speed *= _mot; h.stamina *= _mot; h.power *= _mot
        h.guts *= _mot; h.wiz *= _mot
        h.base_wiz = float(spec.get("base_wiz", h.wiz))
        _raw_stats = {"speed": h.speed, "stamina": h.stamina,
                      "power": h.power, "guts": h.guts, "wiz": h.wiz}
        h.speed = max(1.0, h.speed + gmod.get("addSpeed", 0))    # 地面修正(paramdefine)
        h.power = max(1.0, h.power + gmod.get("addPower", 0))
        h.hp_sub_mult = gmod.get("multiHpSub", 1.0)
        _apt = spec.get("distance_aptitude", spec.get("distance_apt", "A"))
        if isinstance(_apt, dict):
            _apt = _apt.get(distance_type, _apt.get(str(distance_type),
                   _apt.get({1: "短", 2: "英里", 3: "中", 4: "长"}[distance_type], "A")))
        h.distance_aptitude = str(_apt).upper()[:1] if str(_apt)[:1].upper() in DIST_APT_SPEED else "A"
        # 场地适性（加速度乘算）/ 跑法适性（智力乘算），默认 A=1.0（S-14/S-17）
        _gapt = spec.get("ground_aptitude", spec.get("surface_aptitude", "A"))
        if isinstance(_gapt, dict):
            _gapt = _gapt.get(ground, _gapt.get(str(ground),
                              _gapt.get("turf" if ground == 1 else "dirt", "A")))
        h.ground_aptitude = str(_gapt).upper()[:1] \
            if str(_gapt)[:1].upper() in GROUND_APT_ACCEL else "A"
        _sapt = spec.get("running_style_aptitude",
                         spec.get("style_aptitude", "A"))
        if isinstance(_sapt, dict):
            _sapt = _sapt.get(h.style, _sapt.get(str(h.style), "A"))
        h.style_aptitude = str(_sapt).upper()[:1] \
            if str(_sapt)[:1].upper() in STYLE_APT_WIZ else "A"
        h.wiz *= STYLE_APT_WIZ[h.style_aptitude]  # 补正后智力（发动率用基础智力）
        h.popularity = int(spec.get("popularity", i + 1))
        h.motivation = int(spec.get("motivation", 3))
        h.gate = int(spec.get("gate", i + 1))
        h.pos = 0.0; h.vel = P["StartSpeed"]
        # 初始跑道（Gallop CalcInitialLane 实读，FORMULAS-STANDALONE §4）：
        # 归一化每闸 1/18 道宽（旧版 1.0m/闸≈0.0889 道宽，错约1.6倍）；
        # ×LANE_SCALE(11.25,推断换算) 得 m。赛场类型 extra/外侧镜像经 cfg
        # 接入（initial_lane_type: 1=ExtraSpaceAfter9,2=Equidistant默认,
        # 3=ExtraSpaceAfter14,4=ExtraSpaceAfter8；initial_lane_outer/
        # initial_lane_max_norm/initial_lane_half_gate），赛道实物未接入前默认等距。
        h.lane = calc_initial_lane_norm(
            h.gate - 1, int(cfg.get("initial_lane_type", 2)),
            bool(cfg.get("initial_lane_half_gate", False)),
            float(cfg.get("initial_lane_max_norm", 1.6)),
            int(cfg.get("initial_lane_horse_num", len(horses))),
            bool(cfg.get("initial_lane_outer", False))) * LANE_SCALE
        h.target_lane = h.lane; h.lane_speed_norm = 0.0  # 当前变道速度(道宽/s)
        h.order = i + 1; h.prev_order = h.order
        h.finished = False; h.finish_time = None; h.blocked = False
        h.mode = "normal"; h.mode_until_pos = -1; h.mode_exit_thresh = None
        h.pk_next_check = 0.0; h.temptation = False; h.temptation_count = 0
        h.temptation_start = None; h.temptation_style = h.style
        h.start_delay = (rng.uniform(i, "start_delay", 0, 0, P["startDelayMax"])
                         if cfg.get("start_delay", True) else 0.0)
        h.section_random = 0.0; h.cur_section = 0
        h.downslope = False; h.spurt = None; h.spurt_planned = False; h.max_spurt = False
        h.spurt_plan_count = 0
        h.active_effects = []   # {kind, value, until}
        h.skill_states = []
        h.change_order_onetime = 0
        # 条件键求值状态（2026-12-22 补齐，见 engine/CONDITION-KEYS-UPDATE.md）
        h.chara_id = spec.get("chara_id")
        h.post_number = int(spec.get("post_number", h.gate))
        h.team = spec.get("team")
        h.fan_count = spec.get("fan_count")
        h.order_hist = _OrderHistory()
        h.activated_skill_ids = set()      # is_used_skill_id
        # is_used_skill_id_with_detail_one: 已发动分支 detail==1 的技能 id
        # 集合（S-24: 3 项全 ==204452，其分支1=速度上升/分支2=速度下降，
        # 描述「『聖女の試練』で速度を上げている」指向分支1 已发动）
        h.activated_detail_one_ids = set()
        h.behind_near_set1_time = 0.0  # behind_near_lane_time_set1 计时
        # 缺失技能假设判别（opt-in，cfg hypothesis_missing_keys，默认关；
        # 见 MISSING-SYNTHETIC.md）：刚被本马超越的马 idx 集合，仅假设开启时维护
        h.just_overtaken_ids = set(); h._hyp_prev_ahead = None
        # 并道加成（S-14 forceInMove）: 随机量开赛只抽 1 次（理论5.1 §并道
        # 明言，纠正 STUB-CLEARANCE「刷新时机未证实」），CRN 独立子流
        h.force_in_random = rng.uniform(
            i, "force_in_move", 0, 0.0,
            P.get("forceInMoveTargetSpeedAddRandomRange", 0.1))
        h.force_in_add = 0.0
        h.fixed_lane_m = None; h.fixed_lane_until = -1.0  # type35 固定跑道
        # 全开冲刺/积蓄脚力（S-14 opt-in，默认关）
        h.extra_active = False; h.extra_entered = False
        h.extra_target_add = 0.0; h.extra_random_zone = None
        h.conserve_amount = 0.0; h.conserve_activity = 1.0
        h.conserve_next_check = 0.0; h.conserve_released = False
        h.conserve_add_accel = 0.0; h.conserve_release_until = -1.0
        h.activated_ability_types = set()  # is_other_character_activate_advantage_skill（他人视角）
        h.activation_log = []  # {phase, distance_rate, types, succession} activate_count_* 分桶
        h.blocked_front_time = h.blocked_side_time = 0.0
        h.infront_near_time = h.behind_near_time = 0.0
        h.overtake_time = h.overtake_no_up_time = 0.0
        h.overtake_start_order = None
        h.compete_fight_count = 0; h.compete_timer = 0.0; h.compete_active = False
        h.temptation_rate_add = 0.0   # type29 焦躁率百分点（S-07）
        h.temptation_extra_time = 0.0  # type13 焦躁持续延长秒
        h.debuff_immune = False       # type38
        h.compete_top_until = -1.0; h.compete_top_active = False
        h.secure_lead_until = -1.0; h.secure_lead_next_check = 0.0
        h.secure_lead_add = 0.0
        h.compete_before_until = -1.0; h.compete_before_next_check = 0.0
        h.compete_before_add = 0.0; h.stamina_keep = False
        h.stamina_keep_next_check = 0.0; h.stamina_keep_coef = None
        h.stamina_limit_add = None
        h.base_stats = _raw_stats  # 绿技能 base_* 条件口径（未含地面/绿补正）
        h.near_order = h.order
        # 技能规范化 + 被动属性结算 + 发动率判定（理论: 100-9000/基础智力, 保底20%）
        for spec_sk in spec.get("skills", []):
            skill = sk.normalize_skill(spec_sk, dist, stub_hits)
            # CRN 键控身份：按 skill_id（内联无 id 用 name），不按列表下标
            skill_key = skill["id"] if skill["id"] is not None else f"name:{skill['name']}"
            # 分支级历史（detail -> 状态）：冷却/precondition 锁存/发动次数均每分支一份。
            # 旧版每技能共享：多分支不同 precondition 串扰，且分支1的长冷却
            # （float_cooldown_time_1 多为 500s）会封死依赖分支1发动的分支2。
            state = {"skill": skill, "skill_key": skill_key,
                     "branch_state": {br["detail"]: {"cooldown_until": 0.0,
                                                     "pre_latched": False,
                                                     "activations": 0}
                                      for br in skill["branches"]},
                     "random_points": {}, "activations": 0, "effective_count": 0,
                     "benefit_m_total": 0.0, "reasons": set()}
            # random_lot（每分支独立）/ random_lot_shared（全分支共享）概率门
            # 抽选[推断 S-23]：CRN 子流按 skill_key(+detail) 键控，开赛预抽。
            _lot_exprs = [e for br in skill["branches"]
                          for e in (br["condition"], br["precondition"])]
            if sk.lot_terms("random_lot_shared", *_lot_exprs):
                state["lot_shared_roll"] = rng.unit(i, f"skill_random_lot_shared:{skill_key}", 0) * 100
            state["lot_rolls"] = {
                br["detail"]: rng.unit(i, f"skill_random_lot:{skill_key}:{br['detail']}", 0) * 100
                for br in skill["branches"]
                if sk.lot_terms("random_lot", br["condition"], br["precondition"])}
            if sk.is_passive(skill):
                # S-16：绿技能按静态条件结算，只取首个成立分支（多分支
                # 绿技能分支条件互斥，master-cdn 全量核对）；条件含动态键
                # 时不猜、记 stub_hits 跳过该分支。
                state["passive"] = True
                # inert 消融：被动效果不结算（发动史本就不记被动，见报告口径）
                state["passive_applied"] = False if skill.get("inert") else \
                    _settle_passive(h, state, course, dist, ground,
                                    distance_type, cfg, horses or [], stub_hits)
            else:
                # type10 出闸延迟倍率须在开赛前结算（混合分支亦然）；
                # 条件静态成立时乘入 start_delay，动态条件记 stub 跳过
                for br in skill["branches"]:
                    for e in br["effects"]:
                        if e["type"] == 10 and not skill.get("inert") and \
                                _static_condition_ok(
                                h, state, br, course, dist, ground,
                                distance_type, cfg, horses or [], stub_hits):
                            h.start_delay *= e["value"] / 10000.0
                lot_p = max(P["Skill"]["ActivatePerMin"], P["Skill"]["LotActivatePerVal1"]
                            - P["Skill"]["LotActivatePerVal2"] / max(1.0, h.base_wiz)) / 100.0
                # activate_lot=0 的技能免智力判定（master 实物字段；
                # 绿/固有类多为 0，见 STUB-CLEARANCE S-16）
                state["lot_ok"] = True if (skill["force"] or skill["no_lot"]
                                           or skill.get("activate_lot") == 0) else \
                    rng.random(i, f"skill_lot:{skill_key}", 0) < lot_p
            h.skill_states.append(state)
        # 性能短路标记：无可发动技能时跳过技能 ctx/名次历史（结果等价，见 _check_skills 头注）
        h.has_activatable = any(not st.get("passive") and st.get("lot_ok", True)
                                for st in h.skill_states)
        # 机制属性（原始面板×干劲+绿技能增量，不含地面状况修正；
        # 积蓄脚力力量近 1:1 转换、全开冲刺速度>2000 阈值均按原始
        # 属性口径，折半后的最终属性达不到 2000，真实包全员速度面板
        # 2200+ 且 type12 全发可证。cfg 关时与旧口径一致。）
        _mot2 = MOTIVATION_RATE.get(h.motivation, 1.0)
        h.power_mech = (h.raw_stats["power"] * _mot2
                        + (h.power - gmod.get("addPower", 0)
                           - _raw_stats["power"]))
        h.speed_mech = (h.raw_stats["speed"] * _mot2
                        + (h.speed - gmod.get("addSpeed", 0)
                           - _raw_stats["speed"]))
        # 智力突破 Buff 入参候选（原始智力×干劲+绿智力，不含跑法适性；
        # 理论 5.1 明言不受跑法适性，是否折半未定，cfg wiz_buff_raw_wiz
        # 做敏感性对照，见 ENGINE-CALIB-SECOND.md）
        h.wiz_mech = (h.raw_stats["wiz"] * _mot2
                      + (h.wiz - _raw_stats["wiz"]
                         * STYLE_APT_WIZ[h.style_aptitude]))
        hp_coef = P["Hp"]["HpMaxCoefOoNige" if h.oonige else
                          {1: "HpMaxCoefNige", 2: "HpMaxCoefSenko",
                           3: "HpMaxCoefSashi", 4: "HpMaxCoefOikomi"}[h.style]]
        h.hp_max = P["Hp"]["HpInitialVal1"] * h.stamina * hp_coef + dist
        h.hp = h.hp_max
        # 焦躁判定（理论: (6.5/log10(0.1*智力+1))^2 %，第2~9赛段随机开始）
        wiz = max(1.0, h.wiz)
        tempt_p = ((P["Temptation"]["TemptationStartPerVal1"] / 2)
                   / math.log10(0.1 * wiz + 1)) ** 2 / 100.0  # 公式结构理论5.1，常数代码实物
        tempt_p = max(0.0, tempt_p + h.temptation_rate_add / 100.0)  # type29
        if cfg.get("temptation", True) and rng.random(i, "temptation_lot", 0) < tempt_p:
            h.temptation_section = rng.randint(
                i, "temptation_section", 0,
                P["Temptation"]["TemptationLotSectionMin"],
                P["Temptation"]["TemptationLotSectionMax"])
        else:
            h.temptation_section = None
        hs.append(h)
    n = len(hs)
    if n == 0:
        return {"error": "no horses", "rankings": [], "samples": [], "skill_events": []}
    n_nige = sum(1 for h in hs if h.style == 1)
    # same_skill_horse_count 预计算（静态；每马每技能 id/name 只计 1）
    _same_counts = {}
    for o in hs:
        _keys = {("id", st["skill"]["id"]) if st["skill"]["id"] is not None
                 else ("name", st["skill"]["name"]) for st in o.skill_states}
        for _k in _keys:
            _same_counts[_k] = _same_counts.get(_k, 0) + 1
    for o in hs:
        o.same_skill_counts = _same_counts

    # 随机位置类技能条件预抽 10m 发动区（S-10，理论5.1 §技能5）：
    # 按 (分支detail, 变量, 条件值) 各抽区（all_corner 至多 4 区），
    # 条件值选范围、区内暴露实际值。CRN 流按 skill_id+detail+var=value
    # 键控，增删其他技能不扰动。
    for h in hs:
        for state in h.skill_states:
            for br in state["skill"]["branches"]:
                for var, value in sk.random_terms(br["condition"], br["precondition"]):
                    key = (br["detail"], var, value)
                    if key not in state["random_points"]:
                        stream = (f"skill_random_point:{state['skill_key']}"
                                  f":{br['detail']}:{var}={value}")
                        state["random_points"][key] = _draw_random_zones(
                            var, value, course, stub_hits,
                            lambda c, s=stream, slot=h.idx: rng.unit(slot, s, c))

    pk = P["PositionKeep"]
    dist_coef = 1.0 + pk["PositionKeepPaseBaseDistanceCoef"] * (dist - pk["PositionKeepPaseBaseDistance"])
    pace_range = {2: (pk["PositionKeepPaseUpDownDistanceDiffMinSenko"],
                      pk["PositionKeepPaseUpDownDistanceDiffMaxSenko"] * dist_coef),
                  3: (pk["PositionKeepPaseUpDownDistanceDiffMinSashi"] * dist_coef,
                      pk["PositionKeepPaseUpDownDistanceDiffMaxSashi"] * dist_coef),
                  4: (pk["PositionKeepPaseUpDownDistanceDiffMinOikomi"] * dist_coef,
                      pk["PositionKeepPaseUpDownDistanceDiffMaxOikomi"] * dist_coef)}
    sample_every = int(cfg.get("sample_every_ticks", 15))
    samples, t, tick = [], 0.0, 0
    max_time = cfg.get("max_time", dist / 8.0 + 60)

    def style_coef(h, phase):
        arr = (P["BasetTargetSpeed"]["PhaseBaseTargetSpeedPerExArray"]["Array"][0] if h.oonige
               else P["BasetTargetSpeed"]["PhaseBaseTargetSpeedPerArray"]["Array"][h.style - 1])
        return arr[PHASE_KEYS[phase]] / 100.0

    def accel_coef(h, phase):
        arr = (P["Speed"]["PhaseAccelCoefExArray"]["Array"][0] if h.oonige
               else P["Speed"]["PhaseAccelCoefArray"]["Array"][h.style - 1])
        return arr[PHASE_KEYS[phase]]

    def end_base_target(h):
        return (base_speed * style_coef(h, 2)
                + math.sqrt(500 * h.speed) * DIST_APT_SPEED[h.distance_aptitude]
                * P["addSpeedParamCoef"])

    def hp_per_sec(h, v, phase, transient=True):
        """每秒体力消耗。transient=False 不计焦躁/取位争夺/放缓/下坡模式等
        临时状态，供冲刺规划估算整段路程（临时状态不会持续到终点）。"""
        rate = P["Hp"]["HpDecBase"] * (v - base_speed + P["Hp"]["SpeedGapParam1"]) ** 2 \
            / P["Hp"]["SpeedGapParam1Pow"]
        if transient and getattr(h, "compete_top_active", False):
            # 取位争夺体力倍率（paramdefine 独立字段，非与焦躁叠乘）
            _hp = P["Hp"]
            rate *= (_hp["HpDecRateBaseTemptationAndCompeteTopOonige"]
                     if h.oonige and h.temptation else
                     _hp["HpDecRateBaseCompeteTopOonige"] if h.oonige else
                     _hp["HpDecRateBaseTemptationAndCompeteTopNige"]
                     if h.temptation else _hp["HpDecRateBaseCompeteTopNige"])
        elif transient and h.temptation:
            rate *= P["Hp"]["HpDecRateBaseTemptation"]
        if transient and h.mode == "pasedown":
            rate *= P["Hp"]["HpDecRateBasePositionKeepPaseDown"]  # 语义待确认 STUB S-03
        if transient and getattr(h, "downslope", False):
            rate *= P["Hp"]["HpDecRateMultiplyDownSlopeAccelMode"]  # 代码实物 0.4
        rate *= getattr(h, "hp_sub_mult", 1.0)
        if phase >= 2:
            rate *= 1.0 + P["Hp"]["HpGutsCoef"] / math.sqrt(P["Hp"]["HpGutsCoefSqrt"] * max(1.0, h.guts))
        return rate

    def plan_spurt(h, phase):
        """终盘入口冲刺判定（理论5.1 §终盘2，S-15）：候选速度每档-0.1，
        按估计用时排序，每档 15+0.05*智力 % 选中（几何等价抽取）；
        体力按「终点前 60m 恰好耗尽」估算、忽略加速过程（游戏自身
        口径，非引擎近似）。
        候选构造（自洽口径，纠正旧版 60m 错位）: budget=remain-60 为
        体力预算距离，Lsp 为 budget 内冲刺距离，满足
        c_pre*(budget-Lsp)+c_spurt*Lsp=hp；冲刺起点=pos+(budget-Lsp)，
        冲刺总长 L=Lsp+60（最后 60m 为耗尽后滑行段，估计用时按冲刺
        速度计）。hp 足够以 vmax 跑完 budget 时 Lsp=budget、起点=pos，
        即立刻最大冲刺（理论明言；旧版 L 上限 budget 且起点=dist-L，
        使最大冲刺被人为延迟 60m 且体力方程与起点不一致）。"""
        remain = dist - h.pos
        end_base = end_base_target(h)
        v_max = ((end_base + 0.01 * base_speed) * P["baseTargetSpeedCoef"]
                 + math.sqrt(500 * h.speed) * DIST_APT_SPEED[h.distance_aptitude]
                 * P["addSpeedParamCoef"]
                 + (P["LastSpurtTargetSpeedGutsCoef1"] * h.guts) ** P["LastSpurtTargetSpeedGutsPow"]
                 * P["LastSpurtTargetSpeedGutsCoef2"])
        v_max = max(v_max, end_base)
        buffer = P["LastSpurtDistanceGoalBuffer"]
        budget = max(0.0, remain - buffer)
        c_pre = hp_per_sec(h, end_base, 2, transient=False) / end_base
        cands = []
        v = v_max
        while v >= end_base - 1e-9:
            c_spurt = hp_per_sec(h, v, 2, transient=False) / v
            if c_spurt > c_pre:
                lsp = (h.hp - c_pre * budget) / (c_spurt - c_pre)
            else:
                lsp = budget
            lsp = min(max(lsp, 0.0), budget)
            length = lsp + buffer if lsp > 0 else 0.0
            if budget == 0.0:
                length = remain
            est = (budget - lsp) / end_base + length / v if v > 0 else 1e9
            cands.append((est, v, lsp, length))
            v -= P["lastSpurtSpeedDelta"]
        cands.sort()
        pick_p = (P["lastSpurtStep2PerVal1"] + P["lastSpurtStep2PerVal2"] * h.wiz) / 100.0
        u = rng.unit(h.idx, "spurt_pick", h.spurt_plan_count)
        h.spurt_plan_count += 1
        if pick_p >= 1.0:
            pick_idx = 0
        elif pick_p <= 0.0:
            pick_idx = len(cands) - 1
        else:
            pick_idx = min(len(cands) - 1,
                           int(math.log1p(-u) / math.log1p(-pick_p)))
        _, v_spurt, lsp, length = cands[pick_idx]
        h.spurt = {"speed": v_spurt,
                   "start_pos": h.pos + (budget - lsp) if length > 0 else dist,
                   "length": length}
        h.max_spurt = lsp >= budget - 1e-6 and abs(v_spurt - v_max) < 1e-6
        h.spurt_planned = True

    # ---------- 主循环 ----------
    while t < max_time and not all(h.finished for h in hs):
        tick += 1; t = tick * DT
        ranked = sorted(hs, key=_rank_key)
        for i, h in enumerate(ranked):
            h.prev_order, h.order = h.order, i + 1
            h.change_order_onetime = h.prev_order - h.order
            if cfg.get("hypothesis_missing_keys"):
                # 假设判别用：上一 tick 在前方、本 tick 已在后方的马 = 刚超越对象
                _ahead_now = {o.idx for o in ranked[:i]}
                h.just_overtaken_ids = ((h._hyp_prev_ahead or set())
                                        - _ahead_now - {h.idx})
                h._hyp_prev_ahead = _ahead_now
            if not h.finished and h.has_activatable:
                h.order_hist.update(h.order, n, t, _phase_of(h.pos / dist),
                                    course.is_finalcorner(h.pos),
                                    cfg.get("order_rate_mode", "rank_round"))
        leader = ranked[0]

        for h in hs:
            if h.finished:
                continue
            frac = h.pos / dist
            phase = _phase_of(frac)
            section = min(24, int(frac * 24) + 1)
            # 赛段随机值刷新（序/中盘，理论3.2）
            if section != h.cur_section:
                h.cur_section = section
                wiz = max(1.0, h.wiz)
                hi = wiz / abs(P["BasetTargetSpeed"]["BaseTargetSpeedRandomMinusVal2"]) \
                    * math.log10(0.1 * wiz) / 100.0
                lo = hi + P["BasetTargetSpeed"]["BaseTargetSpeedRandomMinusVal1"] / 100.0
                # counter=赛段号：同赛段随机值与到达时刻/进程分支无关
                h.section_random = base_speed * rng.uniform(
                    h.idx, "section_random", section, lo, hi)
            # 焦躁开始/退出
            if h.temptation_section == section and not h.temptation and h.temptation_count == 0:
                h.temptation = True; h.temptation_count += 1; h.temptation_start = t
                h.temptation_next_check = t + P["Temptation"]["TemptationEndCheckTime"]
                r = rng.random(h.idx, "temptation_style", 0) * 100
                _tp = P["Temptation"]
                h.temptation_style = {
                    1: 1, 2: 1,
                    3: 1 if r < _tp["SashiToNigePer"] else 2,
                    4: (1 if r < _tp["OikomiToNigePer"] else
                        2 if r < _tp["OikomiToNigePer"] + _tp["OikomiToSenkoPer"] else 3)}[h.style]
                events.append({"type": "temptation_start", "horse": h.name, "time": round(t, 3),
                               "pos": round(h.pos, 2), "order": h.order})
            if h.temptation:
                elapsed = t - h.temptation_start
                # 每满 TemptationEndCheckTime 秒恰好判定一次（容差为浮点累计误差）
                end_check = t >= h.temptation_next_check - 1e-6
                if end_check:
                    h.temptation_next_check += P["Temptation"]["TemptationEndCheckTime"]
                if elapsed >= (P["Temptation"]["TemptationForceEndTime"]
                               + h.temptation_extra_time) - 1e-6 or (
                        end_check
                        and rng.random(h.idx, "temptation_end", tick) * 100
                        < P["Temptation"]["TemptationEndPer"]):
                    h.temptation = False
                    events.append({"type": "temptation_end", "horse": h.name, "time": round(t, 3),
                                   "pos": round(h.pos, 2), "order": h.order})
            # 下坡模式判定（每秒：进入率=0.04×智力%，退出率20%，常数均为 paramdefine Slope 组）
            if tick % 15 == 0:
                if course.slope_at(h.pos) < 0 and not h.downslope:
                    if rng.random(h.idx, "downslope_enter", tick) * 100 \
                            < P["Slope"]["DownSlopeAddSpeedStartWizRate"] * h.wiz:
                        h.downslope = True
                elif h.downslope and (course.slope_at(h.pos) >= 0
                                      or rng.random(h.idx, "downslope_exit", tick) * 100
                                      < P["Slope"]["DownSlopeAddSpeedEndPer"]):
                    h.downslope = False
            # 冲刺规划（进入终盘时）
            if phase >= 2 and not h.spurt_planned:
                plan_spurt(h, phase)
            # 位置意识
            _position_keep(h, hs, leader, n_nige, section, phase, t, tick, dist,
                           pk, pace_range, rng, cfg)
            _update_mechanisms(h, hs, leader, section, phase, t, dist, P,
                               cfg, rng, course, distance_type)
            if not h.has_activatable:
                # 同位竞争计时不依赖技能条件，无可发动技能时亦须更新
                _spatial_state(h, hs, ranked, P,
                               cfg.get("order_rate_mode", "rank_round"), t,
                               course, cfg)
            # 并道加成（S-14 forceInMove，理论5.1 §并道+paramdefine 实物）：
            # 仅序盘、距内栏 >0.12 道宽且内侧开放时目标速度 +=
            # Random(0.1，开赛抽1次)+跑法加成（逃0.02/先0.01/差0.01/追0.03）。
            # 「内侧开放」操作化[推断]: 前后 3m 内无马位于内侧 1马宽以外
            # （near_count 距离口径）；判定细节待代码复核。
            if phase == 0 and h.lane / LANE_SCALE > \
                    P.get("forceInMoveLaneThreshold", 0.12) and not any(
                        o is not h and abs(o.pos - h.pos) < 3.0
                        and o.lane < h.lane - LANE_SCALE / 18.0 for o in hs):
                h.force_in_add = h.force_in_random + P.get(
                    {1: "forceInMoveTargetSpeedAddRunningOut",
                     2: "forceInMoveTargetSpeedAddProceding",
                     3: "forceInMoveTargetSpeedAddInsertion",
                     4: "forceInMoveTargetSpeedAddChasing"}[h.style], 0.0)
            else:
                h.force_in_add = 0.0
            # 技能判定
            h.target_pre = _target_speed(h, base_speed, phase, course, t, P,
                                         style_coef, end_base_target)
            _ev_before = len(events)
            _check_skills(h, hs, course, dist, base_speed, ground, distance_type,
                          t, tick, stub_hits, events,
                          lambda hh: plan_spurt(hh, phase), P, cfg, rng)
            # 目标速度：本 tick 无技能发动时状态未变，复用 target_pre（等价短路）
            target = h.target_pre if len(events) == _ev_before else \
                _target_speed(h, base_speed, phase, course, t, P, style_coef, end_base_target)
            # 封堵（前方2m 梯形判定 is_front_blocked，_CheckFrontBlock 实读；
            # 变道逻辑简化 STUB S-06）
            blocker = None
            for o in hs:
                if o is h or o.finished:
                    continue
                gap = o.pos - h.pos
                if is_front_blocked(gap, o.lane - h.lane, P):
                    if blocker is None or gap < blocker[0]:
                        blocker = (gap, o)
            h.blocked = blocker is not None
            if blocker:
                # 封堵上限式（Gallop RaceUtil.CalcMaxSpeedBlock 实读，
                # FORMULAS-STANDALONE §1.1）：rate 随 gap 线性
                # Min(0.988,gap=0)->Max(1.0,gap>=FrontBlockDistanceGap=2m)，
                # cap=rate×前马当前速度。旧版常数中点×0.994 无依据已弃。
                # 官方 cap 作用于当前速度上限、引擎压 target（架构残余 S-06）。
                target = min(target, blocker[1].vel
                             * calc_block_cap_rate(blocker[0], P))
                h.target_lane = h.lane + (1.0 if h.lane >= blocker[1].lane else -1.0)
            else:
                h.target_lane = max(0.0, h.target_lane - 0.02)  # 缓慢回内道 STUB
            if t < getattr(h, "fixed_lane_until", -1.0):
                # type35 固定模式（危険回避）: 目标跑道固定至指定道宽位置
                # （理论5.1 §10 固定模式；侧面阻挡时是否放弃待代码复核）
                h.target_lane = h.fixed_lane_m
            # 横向移动：目标/当前/实际三段（理论5.1 §11 + paramdefine 常数
            # + IL2CPP clamp 0.6；定案 engine/LANE-SPEED-RECONCILE.md）。
            # 旧版恒定 0.35m/s 无出处，已弃用（约等于力量1250 的公式值）。
            _lane_gap = h.target_lane - h.lane
            if abs(_lane_gap) > 1e-6:
                _tgt = lane_move_target_speed_norm(h.power, phase, h.order,
                                                   h.lane, P)
                _acc = (P["laneMoveSpeedBase"]
                        * P["laneMoveAccelMoveSpeedBaseCoef"])  # 道宽/s^2
                if h.lane_speed_norm < _tgt:
                    h.lane_speed_norm = min(_tgt, h.lane_speed_norm + _acc * DT)
                else:
                    h.lane_speed_norm = max(_tgt, h.lane_speed_norm - _acc * DT)
                _skill_corr = sum(e["value"] for e in h.active_effects
                                  if e["kind"] == "lane_speed"
                                  and e["until"] > t)
                _step = lane_move_actual_speed_ms(
                    h.lane_speed_norm, _skill_corr, _lane_gap < 0, h.lane) * DT
                _move = max(-_step, min(_step, _lane_gap))
                h.lane = max(0.0, min(LANE_MAX_M, h.lane + _move))
                h.moved_lane = abs(_move) > 1e-9
                if abs(h.target_lane - h.lane) <= 1e-6:
                    h.lane_speed_norm = 0.0  # 到达目标跑道后重置（理论5.1 §11）
            else:
                h.lane_speed_norm = 0.0
                h.moved_lane = False
            # 当前速度(自然减速) type22（Gallop 枚举+one-time 消费实读）：
            # 正值持续结束后把补正并入当前速度，再由减速度自然衰减到
            # 目标速度；负值结束即消失。type21 当前速度到期直接消失不并入。
            for e in h.active_effects:
                if e["kind"] == "current_speed_natural" and e["until"] <= t \
                        and not e.get("settled"):
                    e["settled"] = True
                    if e["value"] > 0:
                        h.vel = min(30.0, h.vel + e["value"])
            # 加减速
            # 出闸延迟小于一帧的部分也计入：加减速按整帧，位移只计延迟结束后的
            # 时长（国服真实回放首帧 pos=(帧时刻-延迟)*速度，误差约0.1%）
            if t <= h.start_delay:
                continue
            move_dt = min(DT, t - h.start_delay)
            slope = course.slope_at(h.pos)
            if h.vel < target:
                coef = P["accelPowCoefUpSlope"] if slope > 0 else P["accelPowCoef"]
                acc = (coef * math.sqrt(P["AccelPowCoefSqrt"] * h.power)
                       * accel_coef(h, phase) * DIST_APT_ACCEL[h.distance_aptitude]
                       * GROUND_APT_ACCEL[getattr(h, "ground_aptitude", "A")])
                _acc_base = acc
                if getattr(h, "compete_active", False):
                    _cf = P["CompeteFight"]
                    acc += (_cf["AddParam2Coef3"]
                            * (_cf["AddParam2Coef1"] * max(1.0, h.guts))
                            ** _cf["AddParam2Coef2"])
                acc += sum(e["value"] for e in h.active_effects
                           if e["kind"] == "accel" and e["until"] > t)
                if t < getattr(h, "conserve_release_until", -1.0):
                    acc += h.conserve_add_accel  # 积蓄脚力释放（opt-in）
                if getattr(h, "extra_active", False) and h.spurt and \
                        h.vel >= h.spurt["speed"] - 0.01:
                    # 全开加速抑制（理论5.1 §终盘7）：普通加速/积蓄脚力
                    # 不影响全开过程，仅力量来源抑制加速度 + type48 伸见
                    # （实际约为纸面10-15%，2000m约15%/2400m约12.5%
                    # 拟合比 0.15*(2000/dist)^0.85，cfg 可覆盖）
                    _ex = P.get("ExtraTargetSpeed", {})
                    _ratio = cfg.get("extra_skill_accel_ratio",
                                     0.15 * (2000.0 / dist) ** 0.85)
                    acc = (_ex.get("ExtraAccelSuppressCoef", 0.068) * _acc_base
                           / (dist / 1000.0) ** _ex.get("ExtraAccelExponent", 1.5)
                           + _ratio * sum(e["value"] for e in h.active_effects
                                          if e["kind"] == "extra_accel"
                                          and e["until"] > t))
                if h.vel < P["Speed"]["MinSpeedRate"] * base_speed:
                    acc += P["StartAccelAdd"]  # 起跑冲刺补正
                h.vel = min(target, h.vel + acc * DT)
            else:
                # 减速度优先级（Gallop RaceUtil.CalcDeclPerSec 实读，
                # FORMULAS-STANDALONE §1.2）：phase 基础率，PaseDown 覆盖，
                # hp<=0 地板最后 max 施加（放缓中体力耗尽: max(0.5,1.2)=1.2，
                # 旧 elif 链误为 0.5）。
                dec = calc_decl_rate(phase, h.hp, h.mode == "pasedown", P)
                h.vel = max(target, h.vel - dec * P["declBase"] * DT)
            # 最小速度地板（起跑冲刺结束后）
            min_speed = (P["Speed"]["MinSpeedRate"] * base_speed
                         + P["Speed"]["MinSpeedGutsCoef"]
                         * math.sqrt(P["Speed"]["MinSpeedGutsCoefSqrt"] * h.guts))
            if h.vel >= P["Speed"]["MinSpeedRate"] * base_speed or t > 2.0:
                h.vel = max(h.vel, min(min_speed, target) if h.hp > 0 else min_speed)
            h.vel = min(h.vel, 30.0)
            # 体力消耗（每秒结算，逐帧按 dt 摊）
            h.hp = max(0.0, h.hp - hp_per_sec(h, h.vel, phase) * DT)
            # 推进（弯道外道距离损失简化 STUB S-06）；实际速度 =
            # 当前速度 + 即时速度补正（S-08，补正在加减速之后应用，
            # 不改变当前速度状态本身；HP 消耗仍按当前速度）
            eff = h.vel + sum(e["value"] for e in h.active_effects
                              if e["kind"] in ("current_speed",
                                               "current_speed_natural")
                              and e["until"] > t)
            eff = max(0.0, eff)
            if course.corner_at(h.pos):
                eff *= 1.0 - 0.0015 * h.lane
            prev = h.pos
            h.pos += eff * move_dt
            if h.pos >= dist and not h.finished:
                h.finished = True
                over = (h.pos - dist) / max(eff, 0.1)
                h.finish_time = t - over
                h.pos = dist
            h.prev_pos = prev

        if tick % sample_every == 0 or all(h.finished for h in hs):
            # 名次按本帧移动后的位置重排，与同一采样的 pos 一致
            order_now = {h.idx: i + 1 for i, h in enumerate(sorted(hs, key=_rank_key))}
            samples.append({"time": round(t, 3), "horses": [
                {"name": h.name, "pos": round(h.pos, 2), "speed": round(h.vel, 3),
                 "order": order_now[h.idx], "hp": round(h.hp, 1), "mode": h.mode,
                 "lane": round(h.lane, 2), "blocked": h.blocked,
                 "temptation": h.temptation} for h in hs]})

    ranked = sorted(hs, key=lambda h: (h.finish_time is None, h.finish_time or 1e9, -h.pos))
    win_time = ranked[0].finish_time
    rankings = []
    for i, h in enumerate(ranked):
        rankings.append({
            "rank": i + 1, "name": h.name, "style": h.style, "oonige": h.oonige,
            "time": round(h.finish_time, 3) if h.finish_time else None,
            "gap_sec": round(h.finish_time - win_time, 3) if h.finish_time and win_time else None,
            "gap_bashin": round((h.finish_time - win_time) * h.vel / BASHIN_M, 2)
                          if h.finish_time and win_time else None,
            "hp_left": round(h.hp, 1), "hp_max": round(h.hp_max, 1),
            "spurt": ({"speed": round(h.spurt["speed"], 3),
                       "start_pos": round(h.spurt["start_pos"], 1),
                       "max_spurt": h.max_spurt} if h.spurt else None),
            "distance_aptitude": h.distance_aptitude, "temptation": h.temptation_count > 0,
            "extra_spurt": bool(getattr(h, "extra_entered", False)),
            "conserve_released": bool(getattr(h, "conserve_released", False)),
            "skills_fired": sum(s["activations"] for s in h.skill_states)})
    skill_report = []
    for h in hs:
        for state in h.skill_states:
            skill = state["skill"]
            never = None
            if state["activations"] == 0 and not state.get("passive"):
                conds = "&".join(br["condition"] for br in skill["branches"])
                import re as _re
                gm = _re.search(r"ground_type==(\d)", conds)
                rm = _re.search(r"running_style==(\d)", conds)
                if not state.get("lot_ok", True):
                    never = "智力判定未通过(发动率)"
                elif gm and int(gm.group(1)) != ground:
                    never = f"地面不满足:需ground_type={gm.group(1)}实际{ground}"
                elif (dm := _re.search(r"distance_type==(\d)", conds)) and int(dm.group(1)) != distance_type:
                    never = f"距离不满足:需distance_type={dm.group(1)}实际{distance_type}"
                elif rm and int(rm.group(1)) != h.style:
                    never = f"跑法不满足:需running_style={rm.group(1)}实际{h.style}"
                else:
                    never = "条件全程未满足"
            skill_report.append({
                "horse": h.name, "skill_id": skill["id"], "skill": skill["name"],
                "passive": bool(state.get("passive")),
                "inert": bool(skill.get("inert")),
                "passive_applied": state.get("passive_applied"),
                "lot_ok": state.get("lot_ok", True),
                "triggered": state["activations"] > 0,
                "activations": state["activations"],
                "effective_activations": state["effective_count"],
                "benefit_m_total": round(state["benefit_m_total"], 3),
                "ineffective_reasons": sorted(state["reasons"]),
                "never_triggered_reason": never})
    result = {
        "meta": {"seed": seed, "distance": dist, "course_id": course.course_id,
                 "race_track_id": course.race_track_id,
                 "course_title": course.title, "course_source": course.source,
                 "course_stub": course.stub, "param_source": param_src,
                 "skill_db_source": sk.load_skill_db()[1],
                 "base_speed": round(base_speed, 4), "tick_rate": 15,
                 "distance_type": distance_type, "ground_type": ground, "ground_condition": ground_condition,
                 "order_rate_mode": cfg.get("order_rate_mode", "rank_round"),
                 "stat_half_over1200": bool(cfg.get("stat_half_over1200", True)),
                 "benefit_mode": cfg.get("benefit_mode", "estimate"),
                 "hypothesis_missing_keys": cfg.get("hypothesis_missing_keys"),
                 "ground_modifier": gmod,
                 "stub_hits": sorted(stub_hits)},
        "rankings": rankings, "samples": samples, "skill_events": events,
        "skill_report": skill_report,
    }
    if cfg.get("benefit_mode") in ("counterfactual", "counterfactual_inert") \
            and not cfg.get("_cf_inner"):
        _counterfactual_benefit(result, cfg, horses, seed,
                                inert=cfg.get("benefit_mode") == "counterfactual_inert")
    return result

def _counterfactual_benefit(result, cfg, horses, seed, inert=False):
    """S-13 反事实收益（opt-in，cfg benefit_mode="counterfactual"）：
    对每匹马每个技能做去技能重跑（同 seed/同配置，CRN 子流使其他
    随机量不变），benefit = 无技能用时 - 有技能用时（秒，正=有收益），
    并附名次差。替代自创 benefit_m 估算的模型内真值口径；仍非真实
    比赛校准（引擎机制本身含 STUB）。成本 = 1 + Σ技能数 次全场重跑，
    默认关闭、不改变默认结果。结果写入 skill_report 每项的
    counterfactual_benefit_sec / counterfactual_rank_gain。
    inert=True（benefit_mode="counterfactual_inert"，借 mioX 消融口径
    思想）：不整技删除，只把该技能置 inert（只去效果、保留发动与
    发动史），避免前提类技能把依赖者收益重复记到被消融技能头上；
    结果写入 counterfactual_inert_benefit_sec / _rank_gain。整技删除
    口径保留作对照，两口径差值即发动史/前提耦合量。"""
    import copy as _copy
    base_time = {r["name"]: r["time"] for r in result["rankings"]}
    base_rank = {r["name"]: r["rank"] for r in result["rankings"]}
    report_iter = iter(result["skill_report"])
    for hi, spec in enumerate(horses or []):
        for si in range(len(spec.get("skills", []))):
            entry = next(report_iter, None)
            if entry is None:
                return
            horses2 = _copy.deepcopy(horses)
            if inert:
                spec2 = horses2[hi]["skills"][si]
                if isinstance(spec2, (int, str)):
                    spec2 = {"id": int(spec2)}
                    horses2[hi]["skills"][si] = spec2
                spec2["inert"] = True
            else:
                del horses2[hi]["skills"][si]
            cfg2 = dict(cfg); cfg2["_cf_inner"] = True
            cfg2.pop("benefit_mode", None)
            r2 = simulate(cfg2, horses2, seed=seed)
            name = spec.get("name", f"H{hi+1}")
            t2 = next((r["time"] for r in r2["rankings"]
                       if r["name"] == name), None)
            rank2 = next((r["rank"] for r in r2["rankings"]
                          if r["name"] == name), None)
            prefix = "counterfactual_inert" if inert else "counterfactual"
            entry[f"{prefix}_benefit_sec"] = (
                round(t2 - base_time[name], 4)
                if t2 is not None and base_time.get(name) is not None else None)
            entry[f"{prefix}_rank_gain"] = (
                rank2 - base_rank[name]
                if rank2 is not None and name in base_rank else None)

RANDOM_ZONE_M = 10.0  # 随机发动区长度（理论5.1 §技能5）

def _draw_random_zones(var, value, course, stub_hits, unit):
    """按条件值 value 选抽区范围，返回 [(区始, 区终), ...]（区长 10m，
    区内暴露实际值）。unit(counter)->[0,1) 为该 (技能,分支,变量,值) 的
    CRN 子流：counter 0 选段、1 区始、2 兜底、10+ all_corner 逐区。
    规则（理论5.1 §技能5，C级；旧版单点跨帧为简化，S-10）：
    - 要求范围内选一段 10m 区间为发动区，区须落在所选段内
      （段长<10m 时区=全段）；
    - straight/corner/slope_random: 先等概率选一条直线/弯道/坡段
      （与长度无关，坡段等概率理论称已验证），再在段内选区；
    - corner_random 值=弯道号，多圈时只在最后一圈的该弯道发动
      （取同号弯道最后一段）；
    - all_corner_random: 至多 4 区，逐区等概率选候选弯道→段内选区→
      该弯道剩余段（区终至弯道终 >=10m 时）保留为候选、其之前弯道
      全部排除，重复至 4 区或无候选；
    - phase_corner_random: 中盘弯道视为整体，选段概率与段长成正比
      （与 all_corner 的等概率选弯道不同，理论明言）；
    - phase_*_random 值=阶段号、distance_rate_after_random 值=距离率
      下限[推断]、其余 ==1 为布尔标记。
    范围缺失（赛道几何无对应段）时全程均匀选区并记 stub_hits。"""
    dist = course.distance
    def zone(a, b, counter=1):
        if b - a <= RANDOM_ZONE_M:
            return (a, b)
        s = a + unit(counter) * (b - a - RANDOM_ZONE_M)
        return (s, s + RANDOM_ZONE_M)
    def pick(segs):
        a, b = segs[min(len(segs) - 1, int(unit(0) * len(segs)))]
        return [zone(a, b)]
    def pick_weighted(segs):
        total = sum(b - a for a, b in segs)
        x = unit(0) * total
        for a, b in segs:
            if x < b - a:
                return [zone(a, b)]
            x -= b - a
        return [zone(*segs[-1])]
    def fallback():
        stub_hits.add(f"random-point-fallback:{var}=={value}")
        return [zone(0.0, dist, counter=2)]
    if var in ("phase_random", "phase_firsthalf_random", "phase_laterhalf_random",
               "phase_firstquarter_random", "phase_corner_random",
               "phase_straight_random"):
        phase = value if value is not None and 0 <= value <= 3 else int(unit(2) * 4)
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        if "firsthalf" in var: b = (a + b) / 2
        if "laterhalf" in var: a = (a + b) / 2
        if "firstquarter" in var: b = a + (b - a) / 4
        if "corner" in var:
            segs = [(max(x, a), min(y, b)) for x, y, _ in course.corners
                    if y > a and x < b]
            return pick_weighted(segs) if segs else fallback()
        if "straight" in var:
            segs = [(max(x, a), min(y, b)) for x, y in course.straights
                    if y > a and x < b]
            return pick(segs) if segs else fallback()
        return [zone(a, b)]
    if var == "corner_random":
        segs = [(x, y) for x, y, n in course.corners if n == value]
        return [zone(*segs[-1])] if segs else fallback()
    if var == "all_corner_random":
        cands = [(x, y) for x, y, _ in course.corners]
        zones, counter = [], 10
        while len(zones) < 4 and cands:
            idx = min(len(cands) - 1, int(unit(counter) * len(cands)))
            counter += 1
            x, y = cands[idx]
            z = zone(x, y, counter=counter); counter += 1
            zones.append(z)
            rest = [(z[1], y)] if y - z[1] >= RANDOM_ZONE_M else []
            cands = rest + cands[idx + 1:]
        return sorted(zones) if zones else fallback()
    if var == "straight_random":
        return pick(course.straights) if course.straights else fallback()
    if var == "is_finalcorner_random":
        if course.final_corner:
            x, y, _ = course.final_corner
            return [zone(x, y)]
        return fallback()
    if var == "down_slope_random":
        segs = [(a, b) for a, b, s, *_ in course.slopes if s < 0]
        return pick(segs) if segs else fallback()
    if var in ("up_slope_random", "up_slope_random_later_half"):
        lo = dist / 2 if var.endswith("later_half") else 0.0
        segs = [(max(a, lo), b) for a, b, sign, *_ in course.slopes if sign > 0 and b > lo]
        return pick(segs) if segs else fallback()
    if var == "last_straight_random":
        a = course.last_straight_from
        return [zone(a, dist)] if a < dist else fallback()
    if var in ("phase_first_half_straight_random", "phase_latter_half_straight_random"):
        phase = value if value is not None and 0 <= value <= 3 else int(unit(2) * 4)
        a, b = (x * dist for x in PHASE_BOUNDS[phase])
        if "first_half" in var: b = (a + b) / 2
        else: a = (a + b) / 2
        segs = [(max(x, a), min(y, b)) for x, y in course.straights
                if y > a and x < b]
        return pick(segs) if segs else fallback()
    if var == "run_at_full_speed_random":
        return []  # 区在进入全开冲刺时抽取，见 _update_mechanisms
    if var == "distance_rate_after_random":
        a = min(max((value or 0) / 100.0, 0.0), 1.0) * dist
        return [zone(a, dist)]
    return fallback()

def _position_keep(h, hs, leader, n_nige, section, phase, t, tick, dist, pk,
                   pace_range, rng, cfg=None):
    """6 模式：normal/speedup/overtake(逃)/paceup/pasedown(非逃)/paceup_ex。
    生效赛段 1-10；判定间隔2s；模式持续至退出条件或1赛段(大逃3)；退出后冷却。
    标杆=当前领头（1.5周年后动态标杆的简化，STUB S-02）；领头自身
    不判定 paceup/pasedown（标杆豁免，含无逃幸运先；cfg
    leader_pasedown_exempt=False 可恢复旧口径做敏感性对照）。"""
    exempt = (cfg or {}).get("leader_pasedown_exempt", True)
    if section > pk["PositionKeepEndSection"]:
        h.mode = "normal"; return
    style = h.temptation_style if h.temptation else h.style
    section_len = dist / 24.0
    # 退出判定
    if h.mode != "normal":
        exit_now = h.pos >= h.mode_until_pos
        gap_top = leader.pos - h.pos
        if exempt and leader is h and h.mode in ("pasedown", "paceup"):
            exit_now = True  # 成为领头即标杆，退出放缓/加快（S-02 部分）
        if h.mode == "pasedown" and h.mode_exit_thresh is not None \
                and gap_top > h.mode_exit_thresh:
            exit_now = True
        if h.mode == "paceup" and h.mode_exit_thresh is not None \
                and gap_top < h.mode_exit_thresh:
            exit_now = True
        if h.mode == "speedup":
            behind = max([o.pos for o in hs if o is not h] or [0])
            thresh = (pk["PositionKeepSpeedUpEndDistanceDiffOonige"] if h.oonige else
                      pk["PositionKeepSpeedUpEndDistanceDiffOne"] if n_nige == 1 else
                      pk["PositionKeepSpeedUpEndDistanceDiff"])
            if h.pos - behind > thresh:
                exit_now = True
        if h.mode == "overtake":
            same = [o.pos for o in hs if o.style == h.style and o is not h]
            thresh = (pk["PositionKeepOvertakeEndDistanceDiffOonige"] if h.oonige
                      else pk["PositionKeepOvertakeEndDistanceDiff"])
            if same and max(same) - h.pos > thresh:
                exit_now = True
        if h.mode == "paceup_ex":
            if not any(o.style > h.style and o.pos > h.pos for o in hs):
                exit_now = True
        if exit_now:
            h.mode = "normal"
            h.pk_next_check = t + pk["PositionKeepCoolDownSec"]  # +判定冷却见下
            return
        return
    if t < h.pk_next_check:
        return
    # Ex 加快：最高优先级、必定成功
    if any(o.style > h.style and o.pos > h.pos + 0.01 for o in hs if o is not h):
        _enter_mode(h, "paceup_ex", section_len, dist)
        h.pk_next_check = t + pk["PositionKeepCheckIntervalSec"]
        return
    wiz = max(1.0, h.wiz)
    def lot(per, mode):  # 成功率 = per*log10(智力*0.1) %；CRN 按模式分流、tick 键控
        return h.temptation or rng.random(h.idx, f"position_keep_lot:{mode}", tick) * 100 \
            < per * math.log10(wiz * 0.1)
    entered = None
    if style == 1:  # 逃（含焦躁按逃行动）
        same = [o for o in hs if (o.temptation_style if o.temptation else o.style) == 1
                 and o is not h]
        if same and max(o.pos for o in same) > h.pos + 0.01:
            if lot(pk["PositionKeepOvertakeStartPerVal1"], "overtake"): entered = "overtake"
        elif h.order == 1:
            behind = max([o.pos for o in hs if o is not h] or [0])
            thresh = (pk["PositionKeepSpeedUpEndDistanceDiffOonige"] if h.oonige else
                      pk["PositionKeepSpeedUpEndDistanceDiffOne"] if n_nige == 1 else
                      pk["PositionKeepSpeedUpEndDistanceDiff"])
            if h.pos - behind < thresh and lot(pk["PositionKeepSpeedUpStartPerVal1"], "speedup"):
                entered = "speedup"
    else:
        lo, hi = pace_range[style]
        gap_top = leader.pos - h.pos
        if exempt and leader is h:
            pass  # 标杆自身不判定 paceup/pasedown（S-02）
        elif gap_top < lo:
            entered = "pasedown"  # 必定成功；目标速度技能免疫在技能发动时处理
            upper = hi if phase == 0 else lo + (hi - lo) * 0.5  # 中盘随机上限减半
            h.mode_exit_thresh = rng.uniform(
                h.idx, "position_keep_exit_thresh:pasedown", tick, lo, max(lo, upper))
        elif gap_top > hi and lot(pk["PositionKeepPaseUpStartPerVal1"], "paceup"):
            entered = "paceup"
            h.mode_exit_thresh = rng.uniform(
                h.idx, "position_keep_exit_thresh:paceup", tick, lo, hi)
    if entered:
        _enter_mode(h, entered, section_len, dist)
    h.pk_next_check = t + pk["PositionKeepCheckIntervalSec"]

def _enter_mode(h, mode, section_len, dist):
    h.mode = mode
    cont = 3 if h.oonige else 1
    h.mode_until_pos = h.pos + section_len * cont

def _target_speed(h, base_speed, phase, course, t, P, style_coef, end_base_target):
    pk = P["PositionKeep"]
    if h.hp <= 0:
        return (P["Speed"]["MinSpeedRate"] * base_speed
                + P["Speed"]["MinSpeedGutsCoef"]
                * math.sqrt(P["Speed"]["MinSpeedGutsCoefSqrt"] * h.guts))
    if phase <= 1:
        target = base_speed * style_coef(h, phase)
        mult = {"normal": 1.0,
                "speedup": pk["PositionKeepSpeedUpBaseTargetSpeedMultiply"],
                "overtake": pk["PositionKeepOvertakeBaseTargetSpeedMultiply"],
                "paceup": pk["PositionKeepPaseUpBaseTargetSpeedMultiply"],
                "paceup_ex": pk["PositionKeepPaseUpExBaseTargetSpeedMultiply"],
                "pasedown": (pk["PositionKeepPaseDownBaseTargetSpeedMultiply"] if phase == 0
                             else pk["PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle"])}
        target *= mult.get(h.mode, 1.0)
        if phase == 0:
            target += getattr(h, "force_in_add", 0.0)  # 并道加成（S-14）
        target += h.section_random
    else:
        target = end_base_target(h)
        if h.spurt and h.pos >= h.spurt["start_pos"]:
            target = max(target, h.spurt["speed"])
            if getattr(h, "extra_active", False):
                # 全开冲刺解放上限（opt-in，S-14）
                target = max(target, h.spurt["speed"] + h.extra_target_add)
    slope = course.slope_at(h.pos)
    if slope != 0:
        # 坡度数值取官方 slope-table（slope_raw/10000 候选，S-05）；
        # 公式结构 IL2CPP HorseSlopeCalculator.CalcUp/DownSlopeAddSpeed
        # 与 paramdefine Slope 组常数吻合。无数值时回退恒定 1.5%。
        _grade = course.slope_grade_at(h.pos)
        grade = abs(_grade) if _grade is not None else SLOPE_GRADE
        if slope > 0:
            target -= grade * P["Slope"]["UpSlopeAddSpeedVal1"] / max(1.0, h.power)
        elif getattr(h, "downslope", False):
            target += (P["Slope"]["DownSlopeAddSpeedVal1"]
                       + grade / P["Slope"]["DownSlopeAddSpeedVal2"])
    target += sum(e["value"] for e in h.active_effects
                  if e["kind"] == "target_speed" and e["until"] > t)
    # S-14 机制目标速度加成（公式结构理论5.1、常数 paramdefine 实物）
    if getattr(h, "compete_top_active", False):
        _ct = P["CompeteTop"]
        target += (_ct["AddParam1Coef3"]
                   * (_ct["AddParam1Coef1"] * max(1.0, h.guts))
                   ** _ct["AddParam1Coef2"])
    if getattr(h, "compete_active", False):
        _cf = P["CompeteFight"]
        target += (_cf["AddParam1Coef3"]
                   * (_cf["AddParam1Coef1"] * max(1.0, h.guts))
                   ** _cf["AddParam1Coef2"])
    if t < getattr(h, "secure_lead_until", -1.0):
        target += h.secure_lead_add
    if t < getattr(h, "compete_before_until", -1.0):
        target += h.compete_before_add
    if getattr(h, "stamina_limit_add", None):
        target += h.stamina_limit_add
    if getattr(h, "moved_lane", False) and any(
            e["kind"] == "lane_speed" and e["until"] > t for e in h.active_effects):
        target += (P["Skill"]["LaneMoveAddParam1"] * h.power) ** P["Skill"]["LaneMoveAddParam2"]
    return max(P["Speed"]["TargetSpeedMin"], min(30.0, target))

def _in_vision(h, o, vision_dist):
    """视野判定（理论5.1 §视野）: 前后距离<=视野距离 且
    abs(横向距离) <= ((前后距离/视野距离)*11.5+2)/2 马宽
    （1马宽=11.25/18 m；默认视野距离20m=paramdefine visibleDistance，
    type8 技能增减）。"""
    d = abs(o.pos - h.pos)
    if d > vision_dist:
        return False
    width_m = ((d / max(vision_dist, 1e-9)) * 11.5 + 2.0) / 2.0 \
        * (LANE_SCALE / 18.0)
    return abs(o.lane - h.lane) <= width_m

def _spatial_state(h, hs, ranked, P, order_rate_mode="rank_round", t=0.0,
                   course=None, cfg=None):
    """空间类条件状态 + 计时器真实现（旧版 blocked_side/infront/behind/overtake
    计时恒 0 桩，2026-12-22 补齐）。阈值优先 paramdefine 实物（Block/Near/
    Surrounded/CompeteFight/Skill 组，横向归一化值×LANE_SCALE 换算[推断]）；
    每 tick 调用一次，计时器按 DT 累计、条件不成立即清零。返回 ctx 片段。
    compete_fight_count 只计数不施加速度/体力效果（效果仍 STUB S-14）。"""
    ahead = ranked[h.order - 2] if h.order >= 2 else None
    behind = ranked[h.order] if h.order < len(hs) else None
    others = [o for o in hs if o is not h]
    blk, near, sur = P["Block"], P["Near"], P["Surrounded"]
    front_blocked = any(is_front_blocked(o.pos - h.pos, o.lane - h.lane, P)
                        for o in others)  # 与物理封堵判定同口径（梯形）
    side_blocked = any(abs(o.pos - h.pos) < blk["SideBlockDistanceGap"]
                       and 0 < abs(o.lane - h.lane) <= blk["SideBlockLaneGap"] * LANE_SCALE
                       for o in others)
    if h.order != h.near_order:  # 名次变更重置近邻计时（字典/理论5.1）
        h.infront_near_time = h.behind_near_time = 0.0
        h.behind_near_set1_time = 0.0
        h.near_order = h.order
    skp = P["Skill"]
    infront_near = bool(ahead and 0 < ahead.pos - h.pos <= skp["InfrontHorseNearDistance"]
                        and abs(ahead.lane - h.lane)
                        < skp["InfrontHorseNearLaneDistance"] * LANE_SCALE)
    behind_near = bool(behind and 0 < h.pos - behind.pos <= skp["BehindHorseNearDistance"]
                       and abs(behind.lane - h.lane)
                       < skp["BehindHorseNearLaneDistance"] * LANE_SCALE)
    is_overtake = bool(ahead and 1 <= ahead.pos - h.pos <= 20 and ahead.vel < h.vel)
    h.blocked_front_time = h.blocked_front_time + DT if front_blocked else 0.0
    h.blocked_side_time = h.blocked_side_time + DT if side_blocked else 0.0
    h.infront_near_time = h.infront_near_time + DT if infront_near else 0.0
    h.behind_near_time = h.behind_near_time + DT if behind_near else 0.0
    # behind_near_lane_time_set1[S-24]: BehindNearParamArray 首项参数组
    # (Distance=5m, LaneDistance=0.15道宽，paramdefine 实物) 的同构计时；
    # 对象取名前后 1 名（与 behind_near_lane_time 理论口径一致[推断]），
    # 名次变更重置同上。2 项全在 precondition（终盘先团抜け出し判定）
    _bnp = (skp.get("BehindNearParamArray", {}).get("Array") or
            [{"Distance": 5.0, "LaneDistance": 0.15}])[0]
    # 假设判别覆盖（opt-in，默认关，MISSING-SYNTHETIC.md）：阈值区间敏感性
    # 扫描用，覆盖值是合成假设、不是实测阈值，不得据此改默认参数。
    _hyp_bnp = ((cfg or {}).get("hypothesis_missing_keys") or {}).get(
        "behind_near_lane_time_set1") or {}
    _bnp_dist = float(_hyp_bnp.get("distance", _bnp["Distance"]))
    _bnp_lane = float(_hyp_bnp.get("lane_distance", _bnp["LaneDistance"]))
    if _hyp_bnp.get("object") == "any_behind":
        behind_set1 = any(0 < h.pos - o.pos <= _bnp_dist
                          and abs(o.lane - h.lane) < _bnp_lane * LANE_SCALE
                          for o in others)
    else:
        behind_set1 = bool(behind and 0 < h.pos - behind.pos <= _bnp_dist
                           and abs(behind.lane - h.lane)
                           < _bnp_lane * LANE_SCALE)
    h.behind_near_set1_time = (getattr(h, "behind_near_set1_time", 0.0) + DT
                               if behind_set1 else 0.0)
    h.overtake_time = h.overtake_time + DT if is_overtake else 0.0
    if is_overtake:
        if h.overtake_start_order is None or h.order < h.overtake_start_order:
            h.overtake_start_order, h.overtake_no_up_time = h.order, 0.0
        else:
            h.overtake_no_up_time += DT
    else:
        h.overtake_start_order, h.overtake_no_up_time = None, 0.0
    # 同位竞争计数（CompeteFight 参数组 + 理论对账：持续2s/前50%/速度差<0.6/
    # 体力<15%不触发、<5%结束；横向 LaneGap 归一化换算[推断]）
    cf = P["CompeteFight"]
    hp_per = h.hp / h.hp_max * 100 if h.hp_max else 0.0
    # 同位竞争仅最终直线（理论5.1 §终盘6）；course=None 时不限制（单测直调）
    compete_cand = ((course is None or course.is_last_straight(h.pos)) and
                    any(abs(o.pos - h.pos) < cf["DistanceGap"]
                        and abs(o.lane - h.lane) < cf["LaneGap"] * LANE_SCALE
                        and abs(o.vel - h.vel) < cf["SpeedGap"] for o in others)
                    and _order_in_rate(h.order, len(hs), cf["TargetOrderPer"], order_rate_mode))
    if h.compete_active:
        if not compete_cand or hp_per < cf["HpPer"]:
            h.compete_active, h.compete_timer = False, 0.0
    elif compete_cand and hp_per >= cf["HpPer2"]:
        h.compete_timer += DT
        if h.compete_timer >= cf["TargetContinueTime"] - 1e-6:  # 浮点累计容差
            h.compete_fight_count += 1
            h.compete_active, h.compete_timer = True, 0.0
    else:
        h.compete_timer = 0.0
    # 被包围[推断]：前方/后方/侧方三方向均有马（Surrounded 参数映射待代码复核）
    sur_front = any(0 < o.pos - h.pos < sur["DistanceGap2"]
                    and abs(o.lane - h.lane) < sur["LaneGapAbs2"] * LANE_SCALE for o in others)
    sur_behind = any(0 < h.pos - o.pos < sur["DistanceGap2"]
                     and abs(o.lane - h.lane) < sur["LaneGapAbs2"] * LANE_SCALE for o in others)
    sur_side = any(abs(o.pos - h.pos) < sur["DistanceGapAbs1"]
                   and 0 < o.lane - h.lane < sur["LaneGap1"] * LANE_SCALE for o in others)
    near_lane = near["LaneDistanceThreshold"] * LANE_SCALE
    return {
        "blocked_front": 1 if front_blocked else 0,
        "blocked_front_continuetime": h.blocked_front_time,
        "blocked_side_continuetime": h.blocked_side_time,
        "infront_near_lane_time": h.infront_near_time,
        "behind_near_lane_time": h.behind_near_time,
        "behind_near_lane_time_set1": h.behind_near_set1_time,
        "is_overtake": 1 if is_overtake else 0,
        "overtake_target_time": h.overtake_time,
        "overtake_target_no_order_up_time": h.overtake_no_up_time,
        "compete_fight_count": h.compete_fight_count,
        "is_surrounded": 1 if (sur_front and sur_behind and sur_side) else 0,
        "near_count": sum(1 for o in others if abs(o.pos - h.pos) < near["DistanceThreshold"]
                          and abs(o.lane - h.lane) < near_lane),
        "near_infront_count": sum(1 for o in others
                                  if 0 < o.pos - h.pos < near["DistanceThreshold"]
                                  and abs(o.lane - h.lane) < near_lane),
        # visiblehorse：视野锥内马数（理论5.1 §视野公式，前后双向）；
        # 视野距离 = visibleDistance(20m，paramdefine 实物) + type8 补正
        "visiblehorse": sum(1 for o in others if _in_vision(
            h, o, P["visibleDistance"] + sum(
                e["value"] for e in getattr(h, "active_effects", [])
                if e["kind"] == "vision" and e["until"] > t))),
    }

def _check_skills(h, hs, course, dist, base_speed, ground, distance_type,
                  t, tick, stub_hits, events, replan_spurt, P=None, cfg=None,
                  rng=None):
    # 性能短路（2026-12-22 矩阵穷举）：无可发动技能（无技能/仅常驻/发动率抽签已失败）
    # 时 ctx 与 _spatial_state 计时器不被任何物理逻辑使用（仅供本马技能条件求值），
    # 跳过与逐 tick 构建结果逐位等价（等价性哈希验证见 exhaustive/matrix/MATRIX-REPORT.md）。
    if not getattr(h, "has_activatable", True):
        return
    cfg = cfg or {}
    ranked = sorted(hs, key=_rank_key)
    leader = ranked[0]
    ahead = ranked[h.order - 2] if h.order >= 2 else None
    behind = ranked[h.order] if h.order < len(hs) else None
    frac = h.pos / dist
    phase = _phase_of(frac)
    mode = cfg.get("order_rate_mode", "rank_round")
    others = [o for o in hs if o is not h]
    log = h.activation_log
    pop_top = min(hs, key=lambda o: o.popularity)
    # 缺失技能假设判别（opt-in，cfg hypothesis_missing_keys，默认关；
    # MISSING-SYNTHETIC.md）：合成阈值/对象/计数口径只供敏感性扫描，
    # 不是真实阈值；未开启时 is_behind_in/activate_count_param_skill
    # 仍不进 ctx（恒 False + stub_hits），默认口径逐位不变。
    _hyp = cfg.get("hypothesis_missing_keys") or {}
    _hyp_full = _hyp.get("is_run_at_full_speed") or {}
    if _hyp_full.get("mode") == "vel_ratio":
        _ref = h.spurt["speed"] if h.spurt else base_speed
        _full_speed = 1 if h.vel >= float(_hyp_full.get("ratio", 0.99)) * _ref else 0
    elif _hyp_full.get("mode") == "lastspurt":
        _full_speed = 1 if h.spurt and h.pos >= h.spurt["start_pos"] else 0
    else:  # 默认/extra：全开冲刺状态（S-24 opt-in extra_spurt）
        _full_speed = 1 if getattr(h, "extra_active", False) else 0
    ctx = {
        "phase": phase,
        # 阶段号编码[推断·强]，区外哨兵 -1（CONDITION-KEYS §4.4）
        "phase_firsthalf": _phase_part(frac, "firsthalf"),
        "phase_laterhalf": _phase_part(frac, "laterhalf"),
        "phase_firstquarter": _phase_part(frac, "firstquarter"),
        "distance_rate": frac * 100, "remain_distance": dist - h.pos,
        "course_distance": dist, "order": h.order,
        # order_rate 名次取整[理论5.1，STUBS S-20]；continuous 为旧连续口径
        "order_rate": (h.order / len(hs) * 100 if mode == "continuous"
                       else sk.OrderRate(h.order, len(hs))),
        "running_style": h.style,
        "distance_type": distance_type, "ground_type": ground,
        "corner": course.corner_at(h.pos),
        "is_finalcorner": 1 if course.is_finalcorner(h.pos) else 0,
        "is_finalcorner_laterhalf": 1 if course.final_corner and
            h.pos >= (course.final_corner[0] + course.final_corner[1]) / 2 else 0,
        "is_last_straight": 1 if course.is_last_straight(h.pos) else 0,
        "is_last_straight_onetime": 1 if course.is_last_straight(h.pos) else 0,
        "is_lastspurt": 1 if h.spurt and h.pos >= h.spurt["start_pos"] else 0,
        # is_run_at_full_speed[S-24]: 全开冲刺状态（opt-in extra_spurt；
        # 未启用时恒0，与旧 stub 求值 False 等价但不再记 stub_hits；
        # 假设模式 vel_ratio/lastspurt 见上方 _hyp_full，默认 extra）
        "is_run_at_full_speed": _full_speed,
        "lastspurt": 2 if h.max_spurt and h.spurt and h.pos >= h.spurt["start_pos"]
                     else 1 if h.spurt and h.pos >= h.spurt["start_pos"] else 0,
        "accumulatetime": t,
        "bashin_diff_infront": (ahead.pos - h.pos) / BASHIN_M if ahead else 99,
        "bashin_diff_behind": (h.pos - behind.pos) / BASHIN_M if behind else 99,
        "distance_diff_top": leader.pos - h.pos,
        # distance_diff_top_float[S-24]: 与领头距离×10（0.1m 单位）。
        # 5 项全 <=25 且描述全为「先頭か先頭から1バ身以内」，1马身=2.5m
        # (S-11) => 25 单位=2.5m，单位定案（描述+数值交叉，A/B级）
        "distance_diff_top_float": (leader.pos - h.pos) * 10.0,
        "straight_front_type": course.straight_type_at(h.pos),
        # lane_type[A级 NEXT-CUT §2.1]: RaceDefine.LaneType Uti0/Naka1/Soto2/Oosoto3,
        # CalcLane 阈值 laneDistance<=0.2/0.4/0.6; lane为米, LANE_SCALE换算[推断]
        "lane_type": (0 if h.lane / LANE_SCALE <= 0.2 else
                      1 if h.lane / LANE_SCALE <= 0.4 else
                      2 if h.lane / LANE_SCALE <= 0.6 else 3),
        "distance_diff_rate": (leader.pos - h.pos) / dist * 100,
        "hp_per": h.hp / h.hp_max * 100, "popularity": h.popularity,
        # slope 游戏编码 0平/1上/2下（内部物理仍用 slope_at 的 sign）
        "motivation": h.motivation, "slope": {0: 0, 1: 1, -1: 2}[course.slope_at(h.pos)],
        "base_speed": h.speed, "base_stamina": h.stamina, "base_power": h.power,
        "base_guts": h.guts, "base_wiz": h.wiz,
        "change_order_onetime": h.change_order_onetime,
        "temptation_count": h.temptation_count,
        "is_temptation": 1 if h.temptation else 0,
        "activate_count_all": sum(s["activations"] for s in h.skill_states),
        "is_badstart": 1 if h.start_delay > 0.08 else 0,
        # GoodStartTime=0.05 为 paramdefine Skill 组实物[阈值方向推断]
        "is_goodstart": 1 if h.start_delay <= P["Skill"]["GoodStartTime"] else 0,
        "always": 1, "ground_condition": int(cfg.get("ground_condition", 1)),
        # is_move_lane[推断]：1向内/2向外/0不变道（旧版恒0桩）；阈值0.1m
        # 排除逐帧回内道漂移（target 每 tick -0.02m 的物理桩，S-06）
        "is_move_lane": (1 if h.target_lane < h.lane - 0.1 else
                         2 if h.target_lane > h.lane + 0.1 else 0),
        "post_number": h.post_number,
        # furlong[推断]：已跑浪数段（1浪=200m，段号1起）。依据技能链
        # 203061(furlong==1)->203071(==2)->101201(==3 且两技已发动)：
        # 若为剩余浪数则 101201 分支1 不可能成立。段号偏移待代码复核（S-22）。
        "furlong": int(h.pos // 200) + 1,
        "corner_count": cfg.get("corner_count", len(course.corners)),
        # is_basis_distance[推断]：距离为400m倍数（定义待代码复核，S-22）
        "is_basis_distance": int(cfg.get("is_basis_distance",
                                         1 if dist % 400 == 0 else 0)),
        # 技能历史（activate_count_* 分桶口径[推断]：start=phase0、middle=phase1、
        # end_after=phase>=2、later_half=distance_rate>=50、heal=含type9效果）
        "is_activate_any_skill": 1 if log else 0,
        "is_activate_heal_skill": 1 if any(9 in e["types"] for e in log) else 0,
        "activate_count_start": sum(1 for e in log if e["phase"] == 0),
        "activate_count_middle": sum(1 for e in log if e["phase"] == 1),
        "activate_count_end_after": sum(1 for e in log if e["phase"] >= 2),
        "activate_count_later_half": sum(1 for e in log if e["distance_rate"] >= 50),
        "activate_count_heal": sum(1 for e in log if 9 in e["types"]),
        "succession_skill_count": sum(1 for e in log if e["succession"]),
        "is_used_skill_id": frozenset(h.activated_skill_ids),
        "is_used_skill_id_with_detail_one":
            frozenset(h.activated_detail_one_ids),
        # 其他马已发动效果类型集合（值域{9,22,27,31}与 ability_type 重合[推断·强]）
        "is_other_character_activate_advantage_skill": frozenset(
            ty for o in others for ty in o.activated_ability_types),
        "is_exist_skill_id": frozenset(
            st["skill"]["id"] for o in hs for st in o.skill_states
            if st["skill"]["id"] is not None),
        # 构成计数（same 含自身、otherself 除自身、same_rate=含自身占比%[推断]）
        "running_style_count_same": sum(1 for o in hs if o.style == h.style),
        "running_style_count_same_rate":
            sum(1 for o in hs if o.style == h.style) / len(hs) * 100,
        "running_style_count_nige_otherself": sum(1 for o in others if o.style == 1),
        "running_style_count_senko_otherself": sum(1 for o in others if o.style == 2),
        "running_style_count_sashi_otherself": sum(1 for o in others if o.style == 3),
        "running_style_count_oikomi_otherself": sum(1 for o in others if o.style == 4),
        "running_style_equal_popularity_one": 1 if pop_top.style == h.style else 0,
        "temptation_opponent_count_behind":
            sum(1 for o in others if o.temptation and o.pos < h.pos),
        "temptation_opponent_count_infront":
            sum(1 for o in others if o.temptation and o.pos > h.pos),
        "running_style_temptation_opponent_count_nige":
            sum(1 for o in others if o.temptation and o.style == 1),
        "running_style_temptation_opponent_count_senko":
            sum(1 for o in others if o.temptation and o.style == 2),
        "running_style_temptation_opponent_count_sashi":
            sum(1 for o in others if o.temptation and o.style == 3),
        "running_style_temptation_opponent_count_oikomi":
            sum(1 for o in others if o.temptation and o.style == 4),
    }
    ctx.update(_spatial_state(h, hs, ranked, P, mode, t, course, cfg))
    if "is_behind_in" in _hyp:
        _hb = _hyp["is_behind_in"] or {}
        _delta = float(_hb.get("lane_delta", 0.0)) * LANE_SCALE  # 道宽->m
        _win = _hb.get("window_m")
        _win = float("inf") if _win is None else float(_win)
        _obj = _hb.get("object", "behind1")
        if _obj == "any_behind":
            _cands = [o for o in others if o.pos < h.pos]
        elif _obj == "overtaken":
            _cands = [o for o in others
                      if o.idx in getattr(h, "just_overtaken_ids", set())]
        else:  # behind1：名次后一名
            _cands = [behind] if behind else []
        ctx["is_behind_in"] = 1 if any(
            0 <= h.pos - o.pos <= _win and o.lane < h.lane - _delta
            for o in _cands) else 0
    if "activate_count_param_skill" in _hyp:
        _mode = (_hyp["activate_count_param_skill"] or {}).get(
            "mode", "owned_green")
        if _mode == "activated_green_log":
            ctx["activate_count_param_skill"] = sum(
                1 for e in log if e["types"] & {1, 2, 3, 4, 5})
        elif _mode == "owned_passive":
            ctx["activate_count_param_skill"] = sum(
                1 for st in h.skill_states
                if any(e["type"] in sk.PASSIVE_TYPES
                       for br in st["skill"]["branches"]
                       for e in br["effects"]))
        else:  # owned_green：持有技能中含属性类效果(type1-5)者计数
            ctx["activate_count_param_skill"] = sum(
                1 for st in h.skill_states
                if any(e["type"] in (1, 2, 3, 4, 5)
                       for br in st["skill"]["branches"]
                       for e in br["effects"]))
    ctx.update(h.order_hist.ctx_values())
    if course.race_track_id is not None:
        # track_id 游戏值 = race_track_id（10001..10203），非 course_id//100
        ctx["track_id"] = course.race_track_id
        # is_abroad[推断]：国内10场 10001-10010、海外 10101 起（race_track 实物值域）
        ctx["is_abroad"] = int(cfg["is_abroad"]) if "is_abroad" in cfg else \
            (1 if course.race_track_id >= 10101 else 0)
    elif "is_abroad" in cfg:
        ctx["is_abroad"] = int(cfg["is_abroad"])
    if course.turn is not None or "rotation" in cfg:
        ctx["rotation"] = int(cfg["rotation"]) if "rotation" in cfg else course.turn
    if course.tight_track is not None or "is_tight_track" in cfg:
        ctx["is_tight_track"] = int(cfg["is_tight_track"]) if "is_tight_track" in cfg else course.tight_track
    # 比赛配置类：无输入则不提供该键（求值 False + stub_hits 显式暴露，不猜默认值；
    # season 旧版恒1桩已移除）。grade/is_dirtgrade 可由 cfg.race_id 查 race.json 实物。
    _race = _race_row(cfg.get("race_id"))
    for _key in ("weather", "season", "time"):
        if _key in cfg:
            ctx[_key] = int(cfg[_key])
    if "grade" in cfg or (_race and _race.get("grade") is not None):
        ctx["grade"] = int(cfg["grade"]) if "grade" in cfg else int(_race["grade"])
    if "is_dirtgrade" in cfg or (_race and _race.get("is_dirtgrade") is not None):
        ctx["is_dirtgrade"] = int(cfg["is_dirtgrade"]) if "is_dirtgrade" in cfg else int(_race["is_dirtgrade"])
    elif ground == 1:
        ctx["is_dirtgrade"] = 0  # 草地不可能是泥地重赏
    if h.fan_count is not None:
        ctx["fan_count"] = h.fan_count
    if any(o.chara_id is not None for o in hs):
        ctx["is_exist_chara_id"] = frozenset(o.chara_id for o in hs
                                             if o.chara_id is not None)
    if h.team is not None:
        ctx["activate_count_all_team"] = sum(
            st["activations"] for o in hs if o.team == h.team
            for st in o.skill_states)
    for state in h.skill_states:
        if state.get("passive") or not state.get("lot_ok", True):
            continue
        for br in state["skill"]["branches"]:
            bs = state["branch_state"][br["detail"]]
            if t < bs["cooldown_until"]:
                continue
            local = dict(ctx)
            # is_activate_other_skill_detail[推断·强，CONDITION-KEYS §5#1]：
            # 本技能已发动分支号集合（condition_2 中 ==1、condition_3 中 ==2
            # 与分支号-1 完美对应）；集合求值见 skills._cmp。须代码复核。
            local["is_activate_other_skill_detail"] = frozenset(
                d for d, s in state["branch_state"].items() if s["activations"] > 0)
            # same_skill_horse_count[推断]：场上带同技能马数（含自身，==1 即只有自己）
            # 静态量，simulate 开赛预计算 h.same_skill_counts（等价优化：
            # 旧版每分支每 tick 全场扫描，占同构成复跑 ~85% CPU）
            _sid = state["skill"]["id"]
            _counts = getattr(h, "same_skill_counts", None)
            if _counts is not None:
                local["same_skill_horse_count"] = _counts.get(
                    ("id", _sid) if _sid is not None
                    else ("name", state["skill"]["name"]), 1)
            else:
                local["same_skill_horse_count"] = sum(
                    1 for o in hs if any(
                        (st["skill"]["id"] == _sid if _sid is not None
                         else st["skill"]["name"] == state["skill"]["name"])
                        for st in o.skill_states))
            # random_lot / random_lot_shared 概率门[推断 S-23]：暴露 roll 通过的阈值集合
            if "lot_shared_roll" in state:
                local["random_lot_shared"] = frozenset(
                    v for v in sk.lot_terms("random_lot_shared",
                                            br["condition"], br["precondition"])
                    if state["lot_shared_roll"] < v)
            if br["detail"] in state.get("lot_rolls", {}):
                local["random_lot"] = frozenset(
                    v for v in sk.lot_terms("random_lot",
                                            br["condition"], br["precondition"])
                    if state["lot_rolls"][br["detail"]] < v)
            # 随机发动区（S-10）：本分支任一 10m 区内暴露条件实际值，
            # 区外哨兵 -1（==0 不再恒真、>=2 不再永假；复合条件可在
            # 区内任一 tick 同时满足，理论5.1 §技能5）
            crossed = {}
            for (detail, var, value), zones in state["random_points"].items():
                if detail != br["detail"]:
                    continue
                crossed.setdefault(var, set())
                if var == "run_at_full_speed_random":
                    # 区在进入全开时抽取（opt-in）；未进入全开永不暴露
                    z = getattr(h, "extra_random_zone", None)
                    if getattr(h, "extra_active", False) and z and \
                            z[0] <= h.pos < z[1]:
                        crossed[var].add(1 if value is None else value)
                elif any(a <= h.pos < b for a, b in zones):
                    crossed[var].add(1 if value is None else value)
            for var, values in crossed.items():
                local[var] = frozenset(values) if values else -1
            if br["precondition"] and not bs["pre_latched"]:
                if sk.eval_condition(br["precondition"], local, stub_hits):
                    bs["pre_latched"] = True
                else:
                    continue
            if not sk.eval_condition(br["condition"], local, stub_hits):
                continue
            # 发动：三层记录 triggered(能发动)/effective(效果生效)/benefit(产生收益估算)
            state["activations"] += 1
            bs["activations"] += 1
            bs["cooldown_until"] = t + br["cooldown"]
            if state["skill"]["id"] is not None:
                h.activated_skill_ids.add(state["skill"]["id"])
                if br["detail"] == 1:
                    h.activated_detail_one_ids.add(state["skill"]["id"])
            _types = {e["type"] for e in br["effects"]}
            h.activated_ability_types.update(_types)
            h.activation_log.append({"phase": phase, "distance_rate": frac * 100,
                                     "types": _types,
                                     "succession": state["skill"].get("succession", False)})
            applied, reasons, benefit_total, any_effective = [], [], 0.0, False
            _inert = bool(state["skill"].get("inert"))
            if _inert:
                # 消融只去效果：发动/冷却/发动史/事件已照常记录（上方），
                # 效果不评估不施加；effective=False、benefit=0 并标注原因，
                # 使三层判定不把消融误读为技能本身无效。
                reasons.append("消融inert:只去效果保留发动")
                applied = [{"type": e["type"], "kind": "inert-ablated",
                            "effective": False, "benefit_m": 0.0}
                           for e in br["effects"]]
            wiz_types = cfg.get("wiz_buff_types", wizbuff.DEFAULT_TARGET_TYPES)
            # type42：同分支其余效果持续时间倍率（描述文本确认，S-07）
            _dur_mult = 1.0
            for e in br["effects"]:
                if e["type"] == 42:
                    _dur_mult *= e["value"] / 10000.0
            eff_duration = br["duration"] * _dur_mult
            for e in ([] if _inert else br["effects"]):
                kind = sk.EFFECT_MAP.get(e["type"])
                if kind is None:
                    stub_hits.add(f"effect-type:{e['type']}")
                    applied.append({"type": e["type"], "kind": "STUB-noop"})
                    reasons.append(f"效果类型{e['type']}未映射(STUB)")
                    continue
                base_value = e["value"] / 10000.0 * sk.level_coef(
                    e["type"], state["skill"].get("level", 1),
                    e.get("level_usage", 1))
                boost = (wizbuff.wiz_boost_pct(
                    getattr(h, "wiz_mech", h.wiz)
                    if cfg.get("wiz_buff_raw_wiz") else h.wiz,
                    h.style, phase, P)
                         if cfg.get("wiz_buff", True) and e["type"] in wiz_types
                         and base_value > 0 else 0.0)
                value = base_value * (1.0 + boost)
                eff_ok, benefit, why = _assess_effect(h, kind, value, eff_duration, dist)
                any_effective = any_effective or eff_ok
                reasons += why
                if benefit:
                    benefit_total += benefit
                targets = _select_targets(h, hs, e, value, stub_hits, rng,
                                          state["skill_key"],
                                          state["activations"], t)
                for tg in targets:
                    _apply_effect(tg, kind, value, eff_duration, t,
                                  replan_spurt, phase)
                applied.append({"type": e["type"], "kind": kind, "base_value": base_value,
                                "wiz_boost_pct": round(boost * 100, 2), "value": round(value, 4),
                                "effective": eff_ok,
                                "benefit_m": round(benefit, 3) if benefit is not None else None})
            if any_effective:
                state["effective_count"] += 1
            state["benefit_m_total"] += benefit_total
            state["reasons"].update(reasons)
            events.append({"type": "skill", "horse": h.name,
                           "skill_id": state["skill"]["id"], "skill": state["skill"]["name"],
                           "branch": br["detail"],
                           "time": round(t, 3), "pos": round(h.pos, 2),
                           "order": h.order, "phase": phase, "mode": h.mode,
                           "triggered": True, "effective": any_effective,
                           "inert": _inert,
                           "benefit_m": round(benefit_total, 3),
                           "ineffective_reasons": sorted(set(reasons)),
                           "effects": applied})
            break  # 一技能每 tick 至多发动一个分支


def _assess_effect(h, kind, value, duration, dist):
    """有效性三层之二/三：效果是否生效、估算收益(m)。估算模型为 STUB S-13，
    目的在区分"能发动≠有效≠有收益"，非精确收益公式。"""
    reasons, remain_t = [], (dist - h.pos) / max(h.vel, 1.0)
    eff_duration = min(duration, remain_t)
    if duration > remain_t + 0.5 and kind in ("target_speed", "accel"):
        reasons.append("持续期错位:冲线截断")
    if kind == "target_speed" and value > 0:
        if getattr(h, "target_pre", 0) >= 30.0:
            return False, 0.0, reasons + ["目标速度已达上限30"]
        if h.mode == "pasedown":
            reasons.append("解除放缓(额外收益未计入估算)")
            util = 1.0
        elif h.vel < getattr(h, "target_pre", h.vel) - 0.1:
            util = 0.3 if h.mode != "normal" else 0.6
            reasons.append("位置意识稀释:当前速度未达目标速度" if h.mode != "normal"
                           else "加速未完成:目标速度收益打折")
        else:
            util = 1.0
        benefit = value * eff_duration * util
        if h.blocked:
            reasons.append("封堵:收益受限"); benefit *= 0.5
        return benefit > 0.01, benefit, reasons
    if kind == "accel" and value > 0:
        headroom = getattr(h, "target_pre", h.vel) - h.vel
        if headroom <= 0.05:
            return False, 0.0, reasons + ["持续期错位:匀速段加速度无效"]
        benefit = min(0.5 * value * eff_duration ** 2, headroom * eff_duration)
        if h.blocked:
            reasons.append("封堵:收益受限"); benefit *= 0.5
        return benefit > 0.01, benefit, reasons
    if kind == "heal" and value > 0:
        if h.hp >= h.hp_max - 1:
            return False, 0.0, reasons + ["体力已满:回复溢出"]
        if h.hp + value * h.hp_max > h.hp_max:
            reasons.append("回复部分溢出")
        return True, None, reasons  # 收益以体力计，不折算米数
    if kind in ("current_speed", "current_speed_natural") and value > 0:
        benefit = value * eff_duration * (0.5 if h.blocked else 1.0)
        if h.blocked:
            reasons.append("封堵:收益受限")
        return True, benefit, reasons
    return True, None, reasons

def _apply_effect(h, kind, value, duration, t, replan_spurt, phase):
    if value < 0 and getattr(h, "debuff_immune", False) and kind in (
            "target_speed", "current_speed", "current_speed_natural",
            "accel", "heal", "vision", "temptation_time"):
        return  # type38 妨害免疫（S-07）
    if kind == "target_speed":
        h.active_effects.append({"kind": kind, "value": value, "until": t + duration})
        if value > 0 and h.mode == "pasedown":
            h.mode = "normal"  # 目标速度技能强制解除放缓（官方未修复，见 POSITION-KEEP 文档）
            h.pk_next_check = t + duration  # 持续期间免疫放缓判定（简化）
    elif kind == "accel":
        h.active_effects.append({"kind": kind, "value": value, "until": t + duration})
    elif kind in ("current_speed", "current_speed_natural"):
        # type21 当前速度 / type22 当前速度(自然减速)（Gallop 枚举实读）：
        # 持续期内实际速度 = 当前速度 + value，不改变当前速度状态；
        # type22 正值结束后并入当前速度自然衰减（主循环 settled），
        # type21 到期直接消失。type31 为加速度（上方 accel 分支）。
        h.active_effects.append({"kind": kind, "value": value,
                                 "until": t + duration, "settled": False})
    elif kind == "vision":
        h.active_effects.append({"kind": kind, "value": value,
                                 "until": t + duration})
    elif kind == "temptation_time":
        h.temptation_extra_time += value
    elif kind == "stat_all":
        for key in ("speed", "stamina", "power", "guts", "wiz"):
            setattr(h, key, getattr(h, key) + value)
    elif kind in ("oonige", "start_delay_mult", "temptation_rate",
                  "debuff_immune", "duration_mult", "known_noop"):
        pass  # 开赛结算类/已知 no-op，主动分支中出现时不重复施加
    elif kind == "heal":
        h.hp = min(h.hp_max, h.hp + value * h.hp_max)
        if phase >= 2 and h.spurt_planned:
            replan_spurt(h)  # 终盘回复重算冲刺（理论4.2）
    elif kind == "extra_accel":
        # type48 伸见：全开专用加速，抑制比在主循环施加（opt-in）
        h.active_effects.append({"kind": kind, "value": value,
                                 "until": t + duration})
    elif kind == "fixed_lane":
        # type35: value 为道宽单位（0.5），目标跑道固定至该位置（S-07）
        h.fixed_lane_m = value * LANE_SCALE
        h.fixed_lane_until = t + duration
    elif kind == "lane_speed":
        # type28 变道速度补正（道宽/s）：进入实际变道速度 clamp 求和
        # （理论5.1 §11）；旧版误作目标跑道平移 value*10 m，已修正。
        # 变道加成（目标速度）另由 _target_speed 查本 effect 实现。
        h.active_effects.append({"kind": kind, "value": value,
                                 "until": t + duration})
    elif kind.startswith("stat_"):
        key = sk.STAT_KEYS[kind]
        setattr(h, key, getattr(h, key) + value)


def _static_ctx(h, state, course, dist, ground, distance_type, cfg, specs):
    """绿技能静态条件 ctx（S-16）：只含开赛前可确定的键；动态键缺席，
    求值时由调用方记 stub_hits 跳过，不猜值。"""
    styles = [_style_of(sp)[0] for sp in specs] or [h.style]
    ctx = {"always": 1, "ground_type": ground, "distance_type": distance_type,
           "course_distance": dist, "running_style": h.style,
           "post_number": h.post_number, "popularity": h.popularity,
           "motivation": h.motivation,
           "ground_condition": int(cfg.get("ground_condition", 1)),
           "base_speed": h.base_stats["speed"],
           "base_stamina": h.base_stats["stamina"],
           "base_power": h.base_stats["power"],
           "base_guts": h.base_stats["guts"],
           "base_wiz": h.base_stats["wiz"],
           "is_basis_distance": int(cfg.get("is_basis_distance",
                                            1 if dist % 400 == 0 else 0)),
           "corner_count": cfg.get("corner_count", len(course.corners)),
           "running_style_count_same": sum(1 for x in styles if x == h.style),
           "running_style_count_same_rate":
               sum(1 for x in styles if x == h.style) / max(1, len(styles)) * 100,
           "running_style_equal_popularity_one":
               1 if styles and min(range(len(specs)),
                                   key=lambda j: specs[j].get("popularity", j + 1)
                                   ) is not None and
               styles[min(range(len(specs)),
                          key=lambda j: specs[j].get("popularity", j + 1))] == h.style
               else 0}
    if course.race_track_id is not None:
        ctx["track_id"] = course.race_track_id
        ctx["is_abroad"] = int(cfg["is_abroad"]) if "is_abroad" in cfg else \
            (1 if course.race_track_id >= 10101 else 0)
    if course.turn is not None or "rotation" in cfg:
        ctx["rotation"] = int(cfg["rotation"]) if "rotation" in cfg else course.turn
    if course.tight_track is not None or "is_tight_track" in cfg:
        ctx["is_tight_track"] = int(cfg["is_tight_track"]) \
            if "is_tight_track" in cfg else course.tight_track
    _race = _race_row(cfg.get("race_id"))
    for _key in ("weather", "season", "time"):
        if _key in cfg:
            ctx[_key] = int(cfg[_key])
    if "grade" in cfg or (_race and _race.get("grade") is not None):
        ctx["grade"] = int(cfg["grade"]) if "grade" in cfg else int(_race["grade"])
    if "is_dirtgrade" in cfg or (_race and _race.get("is_dirtgrade") is not None):
        ctx["is_dirtgrade"] = int(cfg["is_dirtgrade"]) \
            if "is_dirtgrade" in cfg else int(_race["is_dirtgrade"])
    elif ground == 1:
        ctx["is_dirtgrade"] = 0
    _charas = [sp.get("chara_id") for sp in specs if sp.get("chara_id") is not None]
    if _charas:
        ctx["is_exist_chara_id"] = frozenset(_charas)
    _sid = state["skill"]["id"]
    def _has(sp):
        for x in sp.get("skills", []):
            if isinstance(x, (int, str)) and _sid is not None and int(x) == _sid:
                return True
            if isinstance(x, dict) and x.get("id") == _sid and _sid is not None:
                return True
        return False
    ctx["same_skill_horse_count"] = sum(1 for sp in specs if _has(sp)) or 1
    return ctx

def _static_condition_ok(h, state, br, course, dist, ground, distance_type,
                         cfg, specs, stub_hits):
    """分支 precondition+condition 是否静态成立；含动态/未知键返回 False
    并记 stub_hits（S-16 不猜实现）。random_lot(_shared) 用开赛预抽值。"""
    ctx = _static_ctx(h, state, course, dist, ground, distance_type, cfg, specs)
    for var, roll_key in (("random_lot_shared", "lot_shared_roll"),):
        if roll_key in state:
            ctx[var] = frozenset(
                v for v in sk.lot_terms(var, br["condition"], br["precondition"])
                if state[roll_key] < v)
    if br["detail"] in state.get("lot_rolls", {}):
        ctx["random_lot"] = frozenset(
            v for v in sk.lot_terms("random_lot", br["condition"],
                                    br["precondition"])
            if state["lot_rolls"][br["detail"]] < v)
    for expr in (br["precondition"], br["condition"]):
        unknown = sk.condition_vars(expr) - set(ctx)
        if unknown:
            for var in sorted(unknown):
                stub_hits.add(f"passive-condition-dynamic:{var}")
            return False
        if expr and not sk.eval_condition(expr, ctx, stub_hits):
            return False
    return True

def _settle_passive(h, state, course, dist, ground, distance_type, cfg,
                    specs, stub_hits):
    """绿技能开赛结算（S-16）：首个静态条件成立的分支生效。"""
    for br in state["skill"]["branches"]:
        if not _static_condition_ok(h, state, br, course, dist, ground,
                                    distance_type, cfg, specs, stub_hits):
            continue
        for e in br["effects"]:
            kind = sk.EFFECT_MAP.get(e["type"])
            value = e["value"] / 10000.0 * sk.level_coef(
                e["type"], state["skill"].get("level", 1),
                e.get("level_usage", 1))
            if kind is None or e["type"] in (14, 41, 50):
                stub_hits.add(f"effect-type:{e['type']}")
            elif kind.startswith("stat_") and kind != "stat_all":
                key = sk.STAT_KEYS[kind]
                setattr(h, key, getattr(h, key) + value)
            elif kind == "stat_all":
                for key in ("speed", "stamina", "power", "guts", "wiz"):
                    setattr(h, key, getattr(h, key) + value)
            elif kind == "oonige":
                h.oonige = True
            elif kind == "start_delay_mult":
                h.start_delay *= value
            elif kind == "temptation_rate":
                h.temptation_rate_add += value
            elif kind == "debuff_immune":
                h.debuff_immune = True
            # known_noop（嘉年华）不施加、不记 stub
        return True
    return False

def _select_targets(h, hs, e, value, stub_hits, rng, skill_key, counter,
                    t=None):
    """技能目标选择（S-09）：target_type/target_value 语义由 master-cdn
    技能描述文本 + target_value 分布交叉确认（STUB-CLEARANCE S-09 表）。
    妨害（value<0）不作用于队友，但队友计入人数上限（理论5.1 技能目标）。"""
    tt, tv = e["target_type"], int(e.get("target_value", 0))
    others = [o for o in hs if o is not h]
    if tt == 1:
        targets = [h]
    elif tt == 2:
        targets = list(hs)  # 全场（含自身；type41 场景）
    elif tt == 4:
        # 「目を付けた」对象 = 视野锥内马（上限 tv=18）：八方にらみ射程
        # 随视野绿技能提升（理论5.1 §视野/妨害），与独占力 target9
        # （前方最近18人）区别即在于此（S-09，B/C级）
        vision = 20.0 + sum(eff["value"] for eff in h.active_effects
                            if eff["kind"] == "vision"
                            and (t is None or eff["until"] > t))
        targets = sorted([o for o in others if _in_vision(h, o, vision)],
                         key=lambda o: abs(o.pos - h.pos))[:tv or None]
    elif tt == 7:
        targets = [o for o in others if o.order < tv]  # 先头 tv-1 人内
    elif tt == 9:
        targets = sorted([o for o in others if o.pos > h.pos],
                         key=lambda o: o.pos)[:tv or None]  # 前方最近 tv 人
    elif tt == 10:
        targets = sorted([o for o in others if o.pos < h.pos],
                         key=lambda o: -o.pos)[:tv or None]  # 后方最近 tv 人
    elif tt == 11:
        # 团队成员（含/除自身描述两种并存、字段无区分，S-09 残余）
        targets = [o for o in hs if h.team is not None and o.team == h.team] \
            or [h]
        stub_hits.add("target-type:11(team-self-inclusion-unresolved)")
    elif tt == 18:
        targets = [o for o in others if o.style == tv]  # 指定跑法
    elif tt == 19:
        targets = sorted([o for o in others if o.pos > h.pos and o.temptation],
                         key=lambda o: o.pos)[:tv or None]
    elif tt == 20:
        targets = sorted([o for o in others if o.pos < h.pos and o.temptation],
                         key=lambda o: -o.pos)[:tv or None]
    elif tt == 21:
        targets = [o for o in others if o.style == tv and o.temptation]
    elif tt == 22:
        targets = [o for o in hs if o.chara_id == tv]  # 指定角色
    elif tt == 23:
        cands = [o for o in others
                 if any(9 in log["types"] for log in o.activation_log)]
        targets = sorted(cands, key=lambda o: abs(o.pos - h.pos))[:tv or 1]
        stub_hits.add("target-type:23(selection-rule-approx=nearest)")
    elif tt == 24:
        team = [o for o in hs if h.team is not None and o.team == h.team] or [h]
        idx = rng.randint(h.idx, f"target24:{skill_key}", counter,
                          0, len(team) - 1) if rng is not None else 0
        targets = [team[idx]]
        stub_hits.add("target-type:24(team-random-one)")
    else:
        # 未知枚举：保持全体对手近似并显式暴露
        stub_hits.add(f"target-type:{tt}(approx=all-others)")
        targets = others
    if value < 0 and h.team is not None:
        targets = [o for o in targets if o is h or o.team != h.team]
    return targets


def _style_coef_from_array(arr, style, oonige, default=1.0):
    """paramdefine 跑法系数数组 [{RunningStyleEx,RunningStyle,Coef}] 查询。"""
    for row in (arr or {}).get("Array", []):
        if int(row.get("RunningStyle", -1)) == style and \
                int(row.get("RunningStyleEx", 0)) == (1 if oonige else 0):
            return float(row["Coef"])
    return default

def _distance_coef_from_array(arr, dist, default=1.0):
    """阈值数组 [{Threshold,Coef}]：取首个 dist<Threshold 的 Coef。"""
    for row in (arr or {}).get("Array", []):
        if dist < float(row["Threshold"]):
            return float(row["Coef"])
    return default

def _update_mechanisms(h, hs, leader, section, phase, t, dist, P, cfg, rng,
                       course, distance_type=None):
    """S-14 机制更新：取位争夺 / 领先确保 / 持久力温存+取位调整（门控）/
    耐力比拼。公式结构《大赛理论5.1》(C级)，常数 paramdefine 实物(A/B)；
    取位调整触发概率公式未证实，默认关闭（cfg compete_before_spurt=True
    时用确定性条件近似，见 STUB-CLEARANCE S-14）。"""
    others = [o for o in hs if o is not h]
    # ---- 取位争夺 CompeteTop：150m 后至第6赛段触发，第9赛段强制结束；
    # 逃/大逃互不触发（同类判定）；持续 0.012*(700*根性)^0.5 秒
    ct = P.get("CompeteTop", {})
    if h.style == 1 and ct:
        gap_lim = ct["DistanceGap2"] if h.oonige else ct["DistanceGap1"]
        lane_lim = (ct["LaneGap2"] if h.oonige else ct["LaneGap1"]) * LANE_SCALE
        near_same = [o for o in others if o.style == 1
                     and o.oonige == h.oonige
                     and abs(o.pos - h.pos) < gap_lim
                     and abs(o.lane - h.lane) < lane_lim]
        if h.compete_top_active:
            far = not any(o.style == 1 and o.oonige == h.oonige
                          and abs(o.pos - h.pos) <= ct["DistanceGap2"]
                          and abs(o.lane - h.lane)
                          <= ct["LaneGap2"] * LANE_SCALE for o in others)
            if far or section >= ct["EndSection"] or t >= h.compete_top_until:
                h.compete_top_active = False
        elif (h.pos >= ct["CheckStartDistance"]
              and section <= ct["CheckEndSection"] and near_same):
            h.compete_top_active = True
            h.compete_top_until = t + (ct["TimeCoef3"]
                                       * (ct["TimeCoef1"] * max(1.0, h.guts))
                                       ** ct["TimeCoef2"])
    # ---- 领先确保 SecureLead / 取位调整 CompeteBeforeSpurt：11-15 赛段
    if 11 <= section <= 15:
        sl = P.get("SecureLead", {})
        if sl and h.style < 4 and t >= h.secure_lead_next_check \
                and t >= h.secure_lead_until:
            h.secure_lead_next_check = t + sl["SecureLeadCheckIntervalSec"]
            # 期望距离 = 跑法系数表 + 0.0003*(赛道长+1000)
            expect = None
            for row in sl["SecureLeadSafetyLeadRunningStyleDistanceArray"]["Array"]:
                if int(row["RunningStyle"]) == h.style and \
                        int(row["RunningStyleEx"]) == (1 if h.oonige else 0):
                    for sub in row["OpponentRunningStyleDistanceThresholdArray"]["Array"]:
                        if int(sub["RunningStyle"]) > h.style:
                            cand = float(sub["Threshold"]) + \
                                sl["SecureLeadSafetyLeadCoef"] * \
                                (dist + sl["SecureLeadSafetyLeadAddend"])
                            expect = cand if expect is None else max(expect, cand)
            behind = [o for o in others if o.style > h.style and o.pos < h.pos]
            if expect is not None and behind and \
                    min(h.pos - o.pos for o in behind) < expect and \
                    rng.random(h.idx, "secure_lead_lot", int(t * 2)) * 100 \
                    < sl["SecureLeadPerCoef"]:
                coef = _style_coef_from_array(
                    sl["SecureLeadSpeedUpRunningStyleCoefArray"],
                    h.style, h.oonige)
                if h.style == 1 and not any(
                        o.style == 1 and abs(o.pos - h.pos)
                        < sl["SecureLeadMinorBonusNearDistance"]
                        for o in others):
                    coef *= _style_coef_from_array(
                        sl["SecureLeadMinorBonusRunningStyleCoefArray"],
                        h.style, h.oonige)
                h.secure_lead_add = ((max(1.0, h.guts)
                                      / sl["SecureLeadSpeedUpGutsDivisor"])
                                     ** sl["SecureLeadSpeedUpGutsExponent"]
                                     * sl["SecureLeadSpeedUpCoef"] * coef)
                h.secure_lead_until = t + sl["SecureLeadActiveSec"]
                h.secure_lead_next_check = (h.secure_lead_until
                                            + sl["SecureLeadCoolDownSec"])
                h.hp = max(0.0, h.hp - sl["SecureLeadConsumeStaminaValue"]
                           * _style_coef_from_array(
                               sl["SecureLeadConsumeStaminaRunningStyleCoefArray"],
                               h.style, h.oonige)
                           * _distance_coef_from_array(
                               sl["SecureLeadConsumeStaminaCourseDistanceCoefArray"],
                               dist))
        # 持久力温存检查（每2s）：剩余体力 < 完赛所需估算×1.035-1.04
        cb = P.get("CompeteBeforeSpurt", {})
        if cb and t >= h.stamina_keep_next_check:
            h.stamina_keep_next_check = \
                t + cb["CompeteBeforeSpurtStaminaKeepCheckIntervalSec"]
            if h.stamina_keep_coef is None:
                h.stamina_keep_coef = rng.uniform(
                    h.idx, "stamina_keep_coef", 0,
                    cb["CompeteBeforeSpurtStaminaKeepRandomRangeMin"],
                    cb["CompeteBeforeSpurtStaminaKeepRandomRangeMax"])
            # 完赛所需粗估：剩余距离 × 当前每米消耗（无逐帧校准，C级）
            need = max(0.0, dist - h.pos) * 1.2
            if h.hp < need * h.stamina_keep_coef:
                per = (cb["CompeteBeforeSpurtStaminaKeepCheckNoticePerCoef"]
                       * (max(1.0, h.wiz)
                          / cb["CompeteBeforeSpurtStaminaKeepWizDivisor"])
                       ** cb["CompeteBeforeSpurtStaminaKeepWizExponent"])
                if rng.random(h.idx, "stamina_keep_lot", int(t * 2)) * 100 < per:
                    h.stamina_keep = True
            else:
                h.stamina_keep = False
        if cfg.get("compete_before_spurt") and cb and not h.stamina_keep \
                and t >= h.compete_before_next_check \
                and t >= h.compete_before_until:
            h.compete_before_next_check = \
                t + cb["CompeteBeforeSpurtCheckIntervalSec"]
            thresh = _style_coef_from_array(
                {"Array": [{"RunningStyleEx": r["RunningStyleEx"],
                            "RunningStyle": r["RunningStyle"],
                            "Coef": r["Threshold"]}
                           for r in cb["CompeteBeforeSpurtDistanceFarFromTopThresholdArray"]["Array"]]},
                h.style, h.oonige, 0.0)
            far = leader.pos - h.pos > thresh + 5.0  # 近似门槛（未证实）
            near = any(abs(o.pos - h.pos)
                       < cb["CompeteBeforeSpurtNearDistanceForward"]
                       for o in others)
            if far or near:
                coef = _style_coef_from_array(
                    cb["CompeteBeforeSpurtSpeedUpRunningStyleCoefArray"],
                    h.style, h.oonige)
                if h.style == 1 and not any(
                        o.style == 1 and abs(o.pos - h.pos)
                        < cb["CompeteBeforeSpurtMinorBonusNearDistance"]
                        for o in others):
                    coef *= _style_coef_from_array(
                        cb["CompeteBeforeSpurtMinorBonusRunningStyleCoefArray"],
                        h.style, h.oonige)
                h.compete_before_add = (
                    ((max(1.0, h.power)
                      / cb["CompeteBeforeSpurtSpeedUpPowDivisor"])
                     ** cb["CompeteBeforeSpurtSpeedUpPowExponent"]
                     * cb["CompeteBeforeSpurtSpeedUpPowCoef"]
                     + (max(1.0, h.guts)
                        / cb["CompeteBeforeSpurtSpeedUpGutsDivisor"])
                     ** cb["CompeteBeforeSpurtSpeedUpGutsExponent"])
                    * cb["CompeteBeforeSpurtSpeedUpCoef"] * coef)
                h.compete_before_until = t + cb["CompeteBeforeSpurtActiveSec"]
                h.compete_before_next_check = (
                    h.compete_before_until
                    + cb["CompeteBeforeSpurtCoolDownSec"])
                h.hp = max(0.0, h.hp
                           - cb["CompeteBeforeSpurtConsumeStaminaValue"]
                           * (_style_coef_from_array(
                               cb["CompeteBeforeSpurtConsumeStaminaRunningStyleCoefArray"],
                               h.style, h.oonige)
                              * _distance_coef_from_array(
                                  cb["CompeteBeforeSpurtConsumeStaminaCourseDistanceCoefArray"],
                                  dist)
                              + (0.0 if far else
                                 cb["CompeteBeforeSpurtConsumeStaminaValueRateAddend"])))
    # ---- 耐力比拼 StaminaLimitBreakBuff：耐力>1200、终盘达最大冲刺后
    if phase >= 2 and h.stamina_limit_add is None and h.stamina > 1200 \
            and h.spurt and h.vel >= h.spurt["speed"] - 0.01:
        sb = P.get("StaminaLimitBreakBuff", {})
        if sb:
            dcoef = 0.0
            for row in sb["TargetSpeedDistanceCoefArray"]["Array"]:
                if dist < float(row["DistanceThreshold"]):
                    dcoef = float(row["Multiply"]); break
            # 随机系数三档表（概率 0.5/0.3/0.2，力量关系未证实，C级近似）
            u = rng.unit(h.idx, "stamina_limit_table", 0)
            acc, lo, hi = 0.0, 0.98, 1.0
            for row in sb["TargetSpeedRandomTableArray"]["Array"]:
                acc += float(row["Probability"]) / 1000000.0
                if u < acc:
                    lo = float(row["LowerLimit"]) / 10000.0
                    hi = float(row["UpperLimit"]) / 10000.0
                    break
            rcoef = rng.uniform(h.idx, "stamina_limit_coef", 0, lo, hi)
            h.stamina_limit_add = (math.sqrt(h.stamina - 1200.0)
                                   * sb["TargetSpeedForWholeCoef"]
                                   * dcoef * rcoef)
    # ---- 积蓄脚力 ConservePower（opt-in cfg conserve_power，默认关）----
    # 理论5.1 §终盘4（拟合）+ paramdefine ConservePower 组：力量(机制)
    # >1200、每1.5s 检查，放缓+6.7/通常+4.2（×跑法系数），领头竞争
    # ×0.95/焦躁×0.8 且释放活动系数 0.98/0.8；冲刺开始释放加速度
    # 0.001*sqrt((力量-1200)*130)*跑法距离系数*活动系数。积蓄量标度
    # 与释放持续时间未定案（理论观察约3s）：量以 % 计封顶100，
    # 持续=3s*量%*距离系数，低于阈值0.2s 不释放。仅供敏感性实验。
    if cfg.get("conserve_power") and not h.conserve_released:
        cp = P.get("ConservePower", {})
        if cp and getattr(h, "power_mech", h.power) > 1200:
            if h.spurt and h.pos >= h.spurt["start_pos"]:
                h.conserve_released = True
                dcoef = 1.0
                for row in cp.get(
                        "ReleaseConservePowerActivityTimeDistanceTypeCoefArray",
                        {}).get("Array", []):
                    if int(row["DistanceType"]) == (distance_type or 0):
                        dcoef = float(row["Coef"])
                duration = 3.0 * min(h.conserve_amount, 100.0) / 100.0 * dcoef
                if duration >= cp.get(
                        "ConservePowerReleasableActivityTimeThreshold", 0.2):
                    sd = 1.0
                    for row in cp.get(
                            "ReleaseConservePowerAccelRunningStyleAndDistanceTypeCoefArray",
                            {}).get("Array", []):
                        if int(row["RunningStyle"]) == h.style and \
                                int(row["DistanceType"]) == (distance_type or 0):
                            sd = float(row["Coef"])
                    h.conserve_add_accel = (
                        cp["ReleaseConservePowerAccelCoef"]
                        * math.sqrt((h.power_mech - 1200.0)
                                    * cp["ReleaseConservePowerDeclCoef"])
                        * sd * h.conserve_activity)
                    h.conserve_release_until = t + duration
            elif t >= h.conserve_next_check:
                h.conserve_next_check = t + cp.get(
                    "ConservePowerDefaultCoolDownTime", 1.5)
                def _coef(arr, key, val):
                    for row in cp.get(arr, {}).get("Array", []):
                        if int(row[key]) == val:
                            return float(row["Coef"])
                    return 1.0
                if h.temptation:
                    h.conserve_amount *= _coef(
                        "ConservePowerDecreaseCoefArray", "Mode", 4)
                    h.conserve_activity = _coef(
                        "ConservePowerDecreaseAccelCoefArray", "Mode", 4)
                elif getattr(h, "compete_top_active", False):
                    h.conserve_amount *= _coef(
                        "ConservePowerDecreaseCoefArray", "Mode", 3)
                    h.conserve_activity = _coef(
                        "ConservePowerDecreaseAccelCoefArray", "Mode", 3)
                else:
                    mode = 1 if h.mode == "pasedown" else 2
                    h.conserve_amount = min(100.0, h.conserve_amount
                        + _coef("ConservePowerIncreaseCoefArray", "Mode", mode)
                        * _coef("ConservePowerRunningStyleCoefArray",
                                "RunningStyle", h.style))
                    h.conserve_activity = 1.0
    # ---- 全开冲刺 ExtraTargetSpeed（opt-in cfg extra_spurt，默认关）----
    # 理论5.1 §终盘7（拟合）+ paramdefine ExtraTargetSpeed 组：速度
    # >2000、终盘达最大冲刺速度后进入，目标速度上限=冲刺速度+
    # foundation（StartParam2001→1.0、MaxParam3000→2.0 线性插值
    # [推断]，理论称2100速无人能达上限与低加速度相容）；加速抑制
    # 见主循环（0.068*力量加速度/(距离/1000)^1.5）。进入时抽
    # run_at_full_speed_random 的 10m 区（剩余距离内均匀[推断]）。
    if cfg.get("extra_spurt") and not h.extra_entered and phase >= 2 \
            and getattr(h, "speed_mech", h.speed) > 2000 and h.hp > 0 and h.spurt and h.max_spurt \
            and h.vel >= h.spurt["speed"] - 0.01:
        ex = P.get("ExtraTargetSpeed", {})
        if ex:
            h.extra_entered = True; h.extra_active = True
            frac = (getattr(h, "speed_mech", h.speed) - ex["ExtraTargetSpeedStartParam"]) / max(
                1.0, ex["ExtraTargetSpeedMaxParam"]
                - ex["ExtraTargetSpeedStartParam"])
            h.extra_target_add = (
                ex["ExtraTargetSpeedStartFoundation"]
                + (ex["ExtraTargetSpeedMaxFoundation"]
                   - ex["ExtraTargetSpeedStartFoundation"])
                * min(1.0, max(0.0, frac)))
            zstart = h.pos + rng.unit(h.idx, "extra_random_zone", 0) * \
                max(0.0, dist - RANDOM_ZONE_M - h.pos)
            h.extra_random_zone = (zstart, zstart + RANDOM_ZONE_M)
