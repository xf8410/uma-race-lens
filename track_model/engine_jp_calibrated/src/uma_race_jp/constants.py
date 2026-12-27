"""具名常数层：全仓唯一允许出现裸数值的地方（数据文件除外）。

每条常数标注来源等级：
- [实物] 日服 paramdefine / 722 客户端 / master 实读；
- [验证] 日服 1000 场回放逐帧验证；
- [社区] 社区逆向，候选口径，未定版；
- [定义] 数学/单位定义。
逻辑代码只引用名字，不写裸数字（0、1 除外）。
"""

# ---- 时间与赛段 [验证] 帧间隔 0.0666s；24 赛段为技能条件 section 口径
TICK_SECONDS = 1.0 / 15.0
TICKS_PER_SECOND = 15
SECTION_COUNT = 24
PERCENT = 100.0

# ---- 阶段边界（占总距离比例）[社区/paramdefine 阶段表对应]
PHASE_START_END = 1.0 / 6.0
PHASE_MIDDLE_END = 2.0 / 3.0
PHASE_END_END = 5.0 / 6.0
PHASE_START, PHASE_MIDDLE, PHASE_END, PHASE_LAST = 0, 1, 2, 3
PHASE_KEYS = ("Start", "Middle", "End", "Last")

# ---- 属性折半 [实物] 722 STATUS_THRESHOLD=1200，超过部分折半
STATUS_THRESHOLD = 1200.0
STATUS_OVERFLOW_RATE = 0.5
STAT_MIN = 1.0

# ---- 适性系数 [社区] 距离适性对终盘目标速度的乘数 S/A/B/C/D/E/F/G
APTITUDE_SPEED = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8,
                  "D": 0.6, "E": 0.4, "F": 0.2, "G": 0.1}
# 距离适性对加速度的乘数 [社区]（S/A/B/C 同档，旧引擎实读口径）
APTITUDE_DIST_ACCEL = {"S": 1.0, "A": 1.0, "B": 1.0, "C": 1.0,
                       "D": 1.0, "E": 0.6, "F": 0.5, "G": 0.4}
# 场地适性对加速度的乘数 [社区]
APTITUDE_ACCEL = {"S": 1.05, "A": 1.0, "B": 0.9, "C": 0.8,
                  "D": 0.7, "E": 0.6, "F": 0.5, "G": 0.4}
# 跑法适性对智力的乘数 [社区]
APTITUDE_STYLE_WIZ = {"S": 1.1, "A": 1.0, "B": 0.85, "C": 0.75,
                      "D": 0.6, "E": 0.4, "F": 0.2, "G": 0.1}
# 干劲系数 [实物] master race_motivation_rate，722 AdjustByMotivation
# 五维逐项乘算；日服1000包 HP 初值按干劲分层中位误差与此一致
MOTIVATION_RATE = {1: 0.96, 2: 0.98, 3: 1.0, 4: 1.02, 5: 1.04}
MOTIVATION_DEFAULT = 3

# ---- 跑法编号 [实物] master running_style
STYLE_NIGE, STYLE_SENKO, STYLE_SASHI, STYLE_OIKOMI = 1, 2, 3, 4
STYLE_NAMES = {1: "逃", 2: "先", 3: "差", 4: "追"}

# ---- 封堵包络 [验证] 日服1000包：梯形包络精确率81.8%/召回82.4%
# lane 单位为归一化道宽；包络随纵向间距线性收窄
BLOCK_ENVELOPE_SLOPE = 0.6

# ---- 车道 [验证] 日服1000包首帧相邻闸位 lane 差恒为 1/18 道宽
LANE_SPACING = 1.0 / 18.0
# 随机发动区长度 [社区] 理论5.1 §技能5：要求范围内选一段 10m 区间
RANDOM_ZONE_M = 10.0
# 阶段边界（占总距离比例，含下界）[社区]
PHASE_BOUNDS = ((0.0, PHASE_START_END), (PHASE_START_END, PHASE_MIDDLE_END),
                (PHASE_MIDDLE_END, PHASE_END_END), (PHASE_END_END, 1.0))

# ---- 技能效果类型 [实物] Gallop SkillAbilityType 枚举实读（旧引擎核对）
# 注意旧版误标：8=视野（非扣耐）、22=当前速度自然减速（非目标速度下降）
ABILITY_STAT = {1: "speed", 2: "stamina", 3: "power", 4: "guts",
                5: "wisdom"}   # 绿技能属性点，开赛结算
ABILITY_STAT_ALL = 32          # 全属性点
ABILITY_OONIGE = 6             # 大逃化
ABILITY_VISION = 8             # 视野（红技能，机制未建模只登记）
ABILITY_HP = 9                 # 体力回复/扣除（符号定方向，比例口径）
ABILITY_START_DELAY = 10       # 出闸延迟倍率
ABILITY_TEMPTATION_TIME = 13   # 焦躁持续延长（红技能）
ABILITY_CURRENT_SPEED = 21     # 当前速度（向前出，红技能为负）
ABILITY_CURRENT_SPEED_NATURAL = 22  # 当前速度（自然减速）
ABILITY_TARGET_SPEED = 27      # 目标速度（符号定方向）
ABILITY_SPEED_UP = ABILITY_TARGET_SPEED  # main tick 回归测试旧名兼容别名
ABILITY_LANE_SPEED = 28        # 变道速度（变道未建模只登记）
ABILITY_TEMPTATION_RATE = 29   # 焦躁率百分点
ABILITY_ACCEL = 31             # 加速度（符号定方向）
ABILITY_EXTRA_ACCEL = 48       # 全开冲刺专用加速
# 技能数值缩放 [实物] float_ability_value /10000；时长 float_ability_time/10000 秒
# 再按 距离/AbilityTimeDivideDistance 缩放（paramdefine Skill 组）
SKILL_VALUE_DIVISOR = 10000.0
SKILL_TIME_DIVISOR = 10000.0

# ---- 智力检定 [实物] RaceUtil.CalcActivatePer 形式，参数在 paramdefine Skill 组
WISDOM_LOG_COEF = 0.1

# ---- 位置保持距离缩放 [实物] paramdefine PositionKeepPaseBaseDistance/Coef
# ---- 焦躁/下坡判定间隔 [社区] 每秒判定一次
PER_SECOND_CHECK_TICKS = TICKS_PER_SECOND

# ---- 数值容差 [定义]
EPS = 1e-9
FINISH_EPS_M = 1e-6

# ---- 技能分支/效果槽/目标类型 [实物] master skill_data 结构
SKILL_BRANCHES = (1, 2, 3)
SKILL_EFFECT_SLOTS = (1, 2, 3)
TARGET_SELF = 1
TARGET_STYLE_MASK = 18
# ---- 距离分类上限 [实物] master：短/英/中/长
DISTANCE_TYPE_LIMITS = ((1400, 1), (1800, 2), (2400, 3))
DISTANCE_TYPE_LONG = 4
# ---- 技能条件近似边界 [候选] 最终弯/最终直道判定比例
FINAL_CORNER_FRACTION = 0.5
LAST_STRAIGHT_FRACTION = 0.75
WISDOM_SECTION_DIVISOR = 10.0
HASH_BYTES = 8
HASH_SPACE = float(1 << (HASH_BYTES * 8))
MAX_TIME_FACTOR = 4  # 安全上限倍数（防死循环，非游戏参数）
GROUND_TURF = 1
GROUND_DIRT = 2

# 焦躁概率 [社区] ((Val1/2)/log10(0.1*智力+1))^2 %
TEMPTATION_VAL_DIVISOR = 2.0
# 超车判定 [社区] 前方 1..20m 且自身更快
OVERTAKE_GAP_MIN_M = 1.0
OVERTAKE_GAP_MAX_M = 20.0
# 马身换算 [社区] bashin_diff 条件口径
BASHIN_M = 2.5
# 基础距离 [实物] is_basis_distance：距离为 400 的倍数
BASIS_DISTANCE_M = 400

HALF = 2.0  # [定义] 半程/中点
SQUARE_EXPONENT = 2  # [定义] 平方指数（全开力量解放推断式 mech_power^2）
QUARTER = 4.0  # [定义] 四分之一
# 技能冷却 [实物] float_cooldown_time/10000 秒，缺失/0 按 500s
# （lens 范式）；缩放距离 paramdefine Skill.CoolDownTimeDivideDistance
SKILL_COOLDOWN_DIVISOR = 10000.0
SKILL_COOLDOWN_DEFAULT_RAW = 5000000
START_FLOOR_AFTER_S = 2.0  # [社区] 起跑后最小速度地板生效时刻
NO_HORSE_BASHIN = 99  # [社区] 无前后马时 bashin_diff 哨兵
PHASE_LAST_INDEX = 3  # [定义] 阶段编号上限
ROTATION_RIGHT = 1  # [候选] rotation 条件值：1=右回り、2=左回り
ROTATION_LEFT = 2

# ---- 积蓄脚力 ReleaseConservePower（type6）[候选] 2026-12-26 归档实验
# 力量门与折半阈值同为 1200 [实物] 官方说明：力量超过 1200 后积蓄；
# 第 10/24 赛段终点停止积累为 GlobalSim 观测口径 [候选]，日服未定版；
# Mode 编号为 paramdefine ConservePower 各系数表的行键 [实物]。
CONSERVE_POWER_THRESHOLD = STATUS_THRESHOLD
CONSERVE_CUTOFF_SECTION = 10.0
CONSERVE_SECTION_COUNT = float(SECTION_COUNT)
CONSERVE_GAIN_INTERVAL_S = 1.0
CONSERVE_MODE_PACE_DOWN = 1
CONSERVE_MODE_NORMAL = 2
CONSERVE_MODE_RUSHING = 4
# ---- 耐力胜负 StaminaLimitBreakBuff（type7）[候选] 2026-12-26 归档实验
# 耐力门 1200、距离>2100 [实物] 官方说明；随机表概率/区间缩放为
# paramdefine 原始整数口径 [实物]，力量修正语义未证实 [未知]。
STAMINA_LIMIT_THRESHOLD = STATUS_THRESHOLD
STAMINA_LIMIT_PROBABILITY_SCALE = 1000000.0
STAMINA_LIMIT_VALUE_SCALE = 10000.0

# ---- 变道（实验）[候选] 2026-12-26 日服1000场真实轨迹条件验证
# 变道速度公式结构 [实物] 722 HorseRaceInfo._CalcLaneMoveSpeed：
# base*(add+pow*powCoef)，终盘再乘 (1+名次*0.01)，变道加速度
# base*laneMoveAccelMoveSpeedBaseCoef；数值全在 paramdefine。
# 目标车道 [验证中位/候选]：序盘向内收至约 0，中盘小偏移，
# 终盘（距离率>=2/3）按跑法向外，终点 lane 中位逃0.08/先0.27/
# 差0.28/追0.36；目标判定本体在服务端，此表为轨迹拟合候选。
LANE_TARGET_MIDDLE = {1: 0.0, 2: 0.05, 3: 0.05, 4: 0.055}
LANE_TARGET_FINAL = {1: 0.08, 2: 0.27, 3: 0.28, 4: 0.36}
LANE_ORDER_COEF = 0.01       # [实物] 722 终盘变道速度名次系数
LANE_MOVE_SPEED_MAX = 0.6    # [实物] 722 RaceUtil 常量
LANE_SLOT_STEP = LANE_SPACING  # [候选] 个体槽位步长=闸位间距（v4边界）
# 真实中盘 lane 全场散布中位约 0.11，全员同 lane 会永久封堵（v1 实测退化）

# ---- 取位 CompeteBeforeSpurt（type8）/ 持久力温存 StaminaKeep（type9）
# [候选未定版] 2026-12-27 两段式 need 反推（STAMINA-KEEP-TRIGGER 报告）：
# 赛段 11-15、入口 tick 对齐的 31-tick 检查网格（paramdefine
# StaminaKeepCheckIntervalSec=2 的实现口径为 31 tick，非精确 2.0s）[验证]；
# need=2/3 前中盘目标速度耗体力 + 2/3 后最高冲刺速度耗体力（含根性
# 终盘倍率），q=hp/need 有效阈值 coef≈1.09（过渡带 1.04-1.12，
# 不是 paramdefine 的 1.035-1.04，拟合值不写成官方常数）[候选]；
# 通知概率低智力约 2/3、高智力≈1 的分段经验值 [候选，低智样本少]。
PER_MILLE = 1000.0  # [定义] 千分位换算（取位近马系数分母口径）
STAMINA_KEEP_CHECK_TICKS = 31
STAMINA_KEEP_COEF_CANDIDATE = 1.09
STAMINA_KEEP_WIZ_THRESHOLD = 300.0
STAMINA_KEEP_NOTICE_LOW_WIZ = 0.67
STAMINA_KEEP_NOTICE_HIGH_WIZ = 0.99

# ---- 取位 type8 / 领先确保 SecureLead（type10）新方向候选
# （2026-12-27，formula="new" 开关切换、未定版；现默认仍旧候选）。
# 证据：日服 1000 场真实包首次检查与事件间隔复核，见
# docs/COMPETE-LEAD-REWRITE-20261227.md。
# [验证] 检查网格 31 tick（paramdefine CheckIntervalSec=2 实现口径，
# 与 SK 网格同锚）；持续 31 tick（中位 2.065s）；同马间隔中位
# 63 tick ≈ 两格（发动后下一格落在持续+冷却内被跳过）。
COMPETE_LEAD_CHECK_TICKS = 31
COMPETE_LEAD_ACTIVE_TICKS = 31
COMPETE_LEAD_COOLDOWN_TICKS = 15  # [实物] CoolDownSec=1s × 15 tick/s
# [验证-经验拟合] type8 无 SK 且 far 成立首次检查触发率 0.8465
# （7080 行）；用作每次检查概率是候选外推，非官方常数、非每 tick 概率。
COMPETE_BS_FAR_PROBABILITY = 0.8465
# [验证-经验拟合] type8 near-only（far 不成立、无 SK）首次触发率
# 按近马数分档（near=0 严格 0；样本 1016 行，分档样本小）。
COMPETE_BS_NEAR_PROBABILITY = (0.0, 0.2159, 0.2800, 0.2727, 0.3830, 0.4762)
# [验证-经验拟合] type10 连续概率门：横轴 = min_opponent
# |纵向间距| / 安全领先距离 base（前后都算，×1.5 绝对距离分类
# acc 0.8031）；纵轴 = 每次检查发动概率。干净子集 gap<1.5×base
# 首次约 0.62-0.70，1.6-2.1×base 平滑衰减，>2.3×base ≤0.07。
# 分段线性是拟合候选，非官方公式；PerCoef=20 语义仍未解。
SECURE_LEAD_GATE_POINTS = ((0.0, 0.65), (1.5, 0.65), (1.6, 0.60),
                           (2.0, 0.25), (2.1, 0.15), (2.3, 0.05),
                           (2.6, 0.0))
