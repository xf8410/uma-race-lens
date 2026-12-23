"""技能：条件表达式求值子集 + 效果类型映射。
条件语法（masterdb skill_data）：@ = OR 分支，& = AND，! = NOT，var<op>value。
效果类型映射（2026-12-22 以 master-cdn text_data category47/48 技能名/描述
+ skill_data 数值分布交叉确认，见 engine/STUB-CLEARANCE.md S-07）：
  1..5 属性 v/10000 点；6 大逃化；8 视野 v/10000 m；9 体力回复 v/10000 比例；
  10 出闸延迟倍率 v/10000（0.4/0.9/1.5 与理论5.1 逐值吻合）；
  13 焦躁持续 +v/10000 秒；
  21 当前速度 CurrentSpeed v/10000 m/s（Gallop SkillAbilityType 枚举实读，
     il2cpp/gallop-slice/FORMULAS-SKILL.md §3；master 中全为负值妨害）；
  22 当前速度(自然减速) CurrentSpeedWithNaturalDeceleration v/10000 m/s
     （one-time 并入当前速度后自然衰减，FORMULAS-SPEED-POSITION §2.1）；
  27 目标速度 v/10000 m/s；28 变道速度；29 焦躁率 v/10000 个百分点；
  31 加速度 Accel v/10000 m/s^2（枚举实读；旧映射 21目标/22加速/31即时
     三处全错，第五批 Gallop 修正）；32 全属性 v/10000 点；
  35 固定目标跑道 v/10000 道宽（危険回避，理论5.1 固定模式 0.5 道宽）；
  48 全开冲刺专用加速（伸びを見せる，opt-in extra_spurt 时生效，S-14）；
  38 妨害免疫；42 同分支效果持续倍率 v/10000；
  501..503 嘉年华专用（比赛外，known no-op）。
未映射（语义已识别、数值/机制未证实，no-op + stub_hits）：
  14 出闸延迟增（850/1000 缩放未知）、
  37 强制发动稀有技能、41 强制发动全场「シンパシー」、
  49 固有再发动、
  50 人气条件无视。"""
import json, os, re

EFFECT_MAP = {1: "stat_speed", 2: "stat_stamina", 3: "stat_power", 4: "stat_guts",
              5: "stat_wiz", 6: "oonige", 8: "vision", 9: "heal",
              10: "start_delay_mult", 13: "temptation_time",
              21: "current_speed", 22: "current_speed_natural",
              27: "target_speed",
              28: "lane_speed", 29: "temptation_rate", 31: "accel",
              32: "stat_all", 35: "fixed_lane", 38: "debuff_immune",
              48: "extra_accel",
              42: "duration_mult",
              501: "known_noop", 502: "known_noop", 503: "known_noop"}
# 开赛结算的被动效果类型（绿技能/常时效果）；14/41/50 数值未证实，
# 随被动分支结算时记 stub_hits 不施加（见 STUB-CLEARANCE S-07/S-16）
PASSIVE_TYPES = {1, 2, 3, 4, 5, 6, 10, 14, 29, 32, 38, 41, 50,
                 501, 502, 503}
STAT_KEYS = {"stat_speed": "speed", "stat_stamina": "stamina", "stat_power": "power",
             "stat_guts": "guts", "stat_wiz": "wiz"}
_CMP = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b, ">": lambda a, b: a > b, "<": lambda a, b: a < b}
_TERM = re.compile(r"^(!?)([a-z_][a-z0-9_]*)(>=|<=|==|!=|>|<)(-?\d+(?:\.\d+)?)$")

# 随机位置类变量：开赛时按 (技能, 分支detail, 变量, 条件值) 预抽 10m 发动区
# （理论5.1 §技能5: 随机发动类在要求范围内选一段 10m 区间，区内且满足其他
# 条件可发动；旧版为单点跨帧暴露，复合条件窗口过窄，S-10），
# 值决定抽区范围（阶段号/弯道号/距离率等），区内暴露实际值、区外哨兵 -1。
RANDOM_VARS = {"phase_random", "phase_firsthalf_random", "phase_laterhalf_random",
               "phase_firstquarter_random", "straight_random", "corner_random",
               "all_corner_random", "phase_corner_random", "phase_straight_random",
               "is_finalcorner_random", "down_slope_random", "distance_rate_after_random",
               # 2026-12-22 补齐（CONDITION-KEYS-UPDATE.md）：上坡/最终直线/阶段半程直线随机区
               "up_slope_random", "up_slope_random_later_half", "last_straight_random",
               "phase_first_half_straight_random", "phase_latter_half_straight_random",
               # 全开冲刺中随机区：区在进入全开时抽取（非开赛预抽），
               # 暴露逻辑在 sim._check_skills 特判（S-24，opt-in）
               "run_at_full_speed_random"}

class OrderRate:
    """order_rate 的名次取整求值[理论5.1，经 SKILL-CONDITION-DICTIONARY 转述，
    paramdefine 无对应字段、游戏代码未证实，见 STUBS S-20]：
    条件值 V（百分比）先四舍五入（.5 向上）转名次阈值 R=round_half_up(V/100*N)，
    再以当前名次 order 与 R 按原运算符比较。例：9 人 order_rate>50 -> R=5 ->
    order>=6（连续百分比口径则 order>=5）。ctx 中放本对象；放普通数值时
    eval_condition 退回连续比较（旧口径，cfg order_rate_mode="continuous"）。"""
    __slots__ = ("order", "field_size")
    def __init__(self, order, field_size):
        self.order, self.field_size = int(order), max(1, int(field_size))
    def threshold_rank(self, value):
        return int(value / 100.0 * self.field_size + 0.5)  # 四舍五入，.5 向上（非银行家舍入）
    def compare(self, op, value):
        return _CMP[op](self.order, self.threshold_rank(value))
    def __repr__(self):
        return f"OrderRate(order={self.order}, field_size={self.field_size})"

def _cmp(actual, op, val):
    if isinstance(actual, OrderRate):
        return actual.compare(op, val)
    # 集合值（已发动分支号集合 / 同 tick 跨过的多个随机点值）：
    # == 成员判定、!= 非成员、其余比较为任一成员满足。[推断]见 STUBS S-18
    if isinstance(actual, (set, frozenset, tuple, list)):
        if op == "==":
            return any(float(x) == val for x in actual)
        if op == "!=":
            return all(float(x) != val for x in actual)
        return any(_CMP[op](float(x), val) for x in actual)
    return _CMP[op](float(actual), val)

def eval_condition(expr, ctx, stub_hits):
    """ctx: dict var->number（或数值集合，见 _cmp）。未知变量 -> 该项 False 并记
    stub_hits。空表达式=True。"""
    if not expr:
        return True
    for branch in str(expr).split("@"):
        ok = True
        for term in branch.split("&"):
            term = term.strip()
            if not term:
                continue
            m = _TERM.match(term)
            if not m:
                stub_hits.add(f"cond-parse:{term}")
                ok = False; break
            neg, var, op, val = m.group(1), m.group(2), m.group(3), float(m.group(4))
            if var not in ctx:
                stub_hits.add(f"cond-var:{var}")
                ok = False; break
            r = _cmp(ctx[var], op, val)
            if neg:
                r = not r
            if not r:
                ok = False; break
        if ok:
            return True
    return False

def condition_vars(expr):
    return set(re.findall(r"[a-z_][a-z0-9_]*", str(expr or "")))

def random_terms(*exprs):
    """表达式中随机点变量的 (var, value) 集合。数据中随机点项全部为 ==整数
    （master-cdn 全量核对，CONDITION-KEYS §4.1）；非 == 项 value=None。"""
    out = set()
    for expr in exprs:
        for term in re.split(r"[@&]", str(expr or "")):
            m = _TERM.match(term.strip())
            if m and m.group(2) in RANDOM_VARS:
                out.add((m.group(2), int(float(m.group(4))) if m.group(3) == "==" else None))
    return out

def lot_terms(var, *exprs):
    """表达式中 random_lot / random_lot_shared 的 == 值集合（master-cdn 全量
    仅见 ==15/30/50/60）。语义[推断，STUBS S-23]：百分比概率门，抽选值
    roll∈[0,100)，roll<值 时该 == 项成立；引擎以集合成员判定暴露通过的阈值。"""
    out = set()
    for expr in exprs:
        for term in re.split(r"[@&]", str(expr or "")):
            m = _TERM.match(term.strip())
            if m and m.group(2) == var and m.group(3) == "==":
                out.add(int(float(m.group(4))))
    return out

# ---------- skill_data.json 装载（容错） ----------
_SKILL_DB, _SKILL_SRC = None, "not-loaded"
def load_skill_db(path=None):
    global _SKILL_DB, _SKILL_SRC
    if _SKILL_DB is not None:
        return _SKILL_DB, _SKILL_SRC
    cands = [path] if path else []
    cands += [os.path.join(os.path.dirname(__file__), "..", "data", "master-cdn", "skill_data.json"),
              os.path.join(os.path.dirname(__file__), "..", "data", "master", "skill_data.json"),
              os.path.join(os.path.dirname(__file__), "..", "data", "skill_data.json"),
              os.path.expanduser("~/workspace/projects/uma-masterdb-decoded/skill_data.json")]
    for p in cands:
        if p and os.path.isfile(p):
            try:
                rows = json.load(open(p, encoding="utf-8"))
                _SKILL_DB = {int(r["id"]): r for r in rows}
                _SKILL_SRC = f"skill_data:{os.path.basename(p)}({len(_SKILL_DB)} rows)"
                return _SKILL_DB, _SKILL_SRC
            except Exception:
                continue
    _SKILL_DB, _SKILL_SRC = {}, "STUB: skill_data not found"
    return _SKILL_DB, _SKILL_SRC

def normalize_skill(spec, distance, stub_hits):
    """把 {id} / 内联 dict 统一成引擎技能 dict。持续/冷却：float_*/10000 * 距离/1000 秒
    （理论 5.1：实际持续/冷却 = 基础值 × 赛道距离/1000）。"""
    if isinstance(spec, (int, str)):
        spec = {"id": int(spec)}
    out = {"id": spec.get("id"), "name": spec.get("name") or f"skill{spec.get('id')}",
           "level": int(spec.get("level", 1)),
           "force": bool(spec.get("force")), "no_lot": bool(spec.get("no_lot")),
           # 继承固有标记（succession_skill_count 求值用，输入侧标注[推断]）
           "succession": bool(spec.get("succession") or spec.get("inherited")),
           # 消融标记（借 mioX 消融口径思想，GPL 不搬代码）：inert=只去效果、
           # 保留发动（条件判定/冷却/发动史/事件照常），供配对消融避免
           # 前提类技能（activate_count_*/is_used_skill_id 等）重复归因。
           "inert": bool(spec.get("inert")),
           "branches": []}
    if "branches" in spec or "condition" in spec or "effects" in spec:  # 内联定义
        # branches: 多分支内联（detail 按序 1..n，或分支 dict 自带 detail）；
        # 单分支简写等价于 branches=[spec 本身]
        for i, br in enumerate(spec.get("branches") or [spec]):
            out["branches"].append({
                "detail": int(br.get("detail", i + 1)),
                "precondition": br.get("precondition", ""), "condition": br.get("condition", ""),
                "duration": float(br.get("duration", 3.0)),
                "cooldown": float(br.get("cooldown", 500.0)),
                "effects": [{"type": int(e["type"]), "value": float(e["value"]),
                             "target_type": int(e.get("target_type", 1)),
                             "target_value": int(e.get("target_value", 0)),
                             "level_usage": int(e.get("level_usage", 1))}
                            for e in br.get("effects", [])]})
        return out
    db, _ = load_skill_db()
    row = db.get(int(spec["id"])) if spec.get("id") is not None else None
    if row is None:
        stub_hits.add(f"skill-id-not-found:{spec.get('id')}")
        return out
    scale = distance / 1000.0
    for a in (1, 2, 3):
        cond = row.get(f"condition_{a}") or ""
        effects = []
        for b in (1, 2, 3):
            t = row.get(f"ability_type_{a}_{b}") or 0
            if t:
                effects.append({"type": int(t),
                                "value": float(row.get(f"float_ability_value_{a}_{b}") or 0),
                                "target_type": int(row.get(f"target_type_{a}_{b}") or 1),
                                "target_value": int(row.get(f"target_value_{a}_{b}") or 0),
                                "level_usage": int(row.get(
                                    f"ability_value_level_usage_{a}_{b}") or 1)})
        if cond or effects:
            out["branches"].append({
                # detail=主数据分支号 a（1/2/3），供 is_activate_other_skill_detail
                # 分支历史判定；跳过空分支时不重排号
                "detail": a,
                "precondition": row.get(f"precondition_{a}") or "", "condition": cond,
                "duration": (row.get(f"float_ability_time_{a}") or 0) / 10000.0 * scale,
                "cooldown": (row.get(f"float_cooldown_time_{a}") or 5000000) / 10000.0 * scale,
                "effects": effects})
    out["activate_lot"] = row.get("activate_lot")
    return out

def is_passive(skill):
    """全部分支效果都是被动类 -> 绿技能/常时效果，开赛时按条件结算
    （S-16：只结算首个条件成立的分支，分支互斥见 STUB-CLEARANCE）。"""
    effs = [e for br in skill["branches"] for e in br["effects"]]
    return bool(effs) and all(e["type"] in PASSIVE_TYPES for e in effs)


_LEVEL_TABLE = None
def level_coef(ability_type, level, level_usage=1):
    """技能等级数值缩放（S-14）：master skill_level_value 表
    float_ability_value_coef/10000；level_usage=2 为 Inverse（取倒数，
    IL2CPP SkillAbilityValueLevelCalculator.ApplyLevelToValue 实证；
    usage=1 Normal）。无表/无行时 1.0。"""
    global _LEVEL_TABLE
    if _LEVEL_TABLE is None:
        _LEVEL_TABLE = {}
        for rel in ("data/master-cdn-extra/skill_level_value.json",):
            path = os.path.join(os.path.dirname(__file__), "..", rel)
            if os.path.isfile(path):
                try:
                    for r in json.load(open(path, encoding="utf-8")):
                        _LEVEL_TABLE[(int(r["ability_type"]),
                                      int(r["level"]))] = \
                            float(r["float_ability_value_coef"]) / 10000.0
                except Exception:
                    _LEVEL_TABLE = {}
                break
    coef = _LEVEL_TABLE.get((int(ability_type), int(level)), 1.0)
    return 1.0 / coef if int(level_usage) == 2 and coef else coef
