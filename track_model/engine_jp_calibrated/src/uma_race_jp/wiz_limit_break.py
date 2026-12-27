"""贤さ突破 WizLimitBreakBuff（5周年，候选默认开、未定版）。

2026-12-27 用户批准升候选默认开（同坡度待遇）：实验求解器
`enable_wiz_limit_break=True` 为默认，原始侧 raw + floor 对齐；
1000 场消融完赛 MAE 1.5812→1.4917 秒、冠军命中 407→415、
冠军误差中位 +0.9019→+0.7458 秒（配对改善 853/变差 147）。
合成式细节（负值不放大、阶段映射、继承判定）仍为候选未定版，
矩阵/优化器结论引用时须标注；显式传 False 可关闭对照。
基础 solver 未接入本机制；实验求解器与 fast_solver 已接入
（2026-12-27，fast 模板预计算增幅、kernel 发动时乘），积蓄/耐力
同日接入 fast，变道仍只在实验求解器。

证据分级（2026-12-27，见 docs/WIZ-LIMIT-BREAK-20261227.md）：
- [实物] paramdefine WizLimitBreakBuff 全表：PhaseParamArray（阶段×跑法
  系数）、TargetAbilityTypeArray=[27,22]、SkillSelectionRuleArray
  （rarity 2..6，rarity6 排除继承）、WizCoefArray（阈值 1..9999）、
  CourseDistanceCoefArray（现行全 1.0）。
- [候选] 增幅合成 = 效果值 × (1 + 阶段跑法系数 × 智力倍率 × 距离系数)，
  只放大正值 27（目标速度）/22（当前速度·自然减速）效果；公式本体在
  服务端，客户端只有接口+Null 空壳（722 实读），合成式为理论明文+
  旧引擎 wizbuff 同形推断，未定版。
- [候选] 入参含绿技能修正与干劲、不含跑法适性；原始侧
  Raw×干劲+绿（mode="raw"，默认）vs 折半侧 Base+绿（mode="base"）
  未排除，消融对照。队伍加成/赛道类型加成是否计入未知，引擎无此两项。
- [未知] 档位对齐：alignment="floor" 按超出量+1 向下取档
  （智力 1700→501 档 0.85，与旧引擎口径一致）；"ceil" 按理论例
  1325（超出 125）→141 档 0.14 向上取档。两读法在整百智力处一致，
  消融对照判定。
- [候选] 继承判定沿用引擎既有口径：skill_id 以 9 开头。
  白技能 rarity=1 不在规则表内，恒不增幅（与理论「继承/白不受影响」
  一致）；红技能负值效果不增幅（理论未明文，旧引擎同口径）。
"""
from .constants import STATUS_THRESHOLD

MODES = ("raw", "base")
ALIGNMENTS = ("floor", "ceil")


def _array(node):
    """paramdefine 数组节点：{"Array": [...]} 或裸列表。"""
    if isinstance(node, dict) and "Array" in node:
        return node["Array"]
    return node


def load_tables(params):
    """从 paramdefine 读全表并缓存到 params 对象；缺键即报错。"""
    cached = getattr(params, "_wiz_limit_break_tables", None)
    if cached is not None:
        return cached
    raw = params.get("WizLimitBreakBuff")
    phase_coef = {}
    for entry in _array(raw["PhaseParamArray"]):
        for style in _array(entry["RunningStyleParamArray"]):
            phase_coef[(entry["Phase"], style["RunningStyle"],
                        style.get("RunningStyleEx", 0))] = style["Coef"]
    tables = {
        "phase_coef": phase_coef,
        "target_types": tuple(_array(raw["TargetAbilityTypeArray"])),
        "rules": {entry["Rarity"]:
                  bool(entry["SelectionRule"]["IsExcludeSuccessionSkill"])
                  for entry in _array(raw["SkillSelectionRuleArray"])},
        "wiz_coef": sorted((entry["WizThreshold"], entry["Multiply"])
                           for entry in _array(raw["WizCoefArray"])),
        "course_coef": sorted(
            (entry["CourseDistanceThreshold"], entry["Multiply"])
            for entry in _array(raw["CourseDistanceCoefArray"])),
    }
    params._wiz_limit_break_tables = tables
    return tables


def wiz_input(horse, mode="raw"):
    """入参智力：含绿修正与干劲、不含跑法适性（候选口径）。

    raw = 面板×干劲+绿（mech_stat）；base = 折半×干劲+绿。
    注意 stat_bonus["wisdom"] 只有绿技能增量（地面修正只加速度/力量），
    故 mech_stat("wisdom") 即原始侧拼装值，不混地面修正。
    """
    if mode == "raw":
        return horse.mech_stat("wisdom")
    if mode == "base":
        return horse.base_stat("wisdom") \
            + horse.stat_bonus.get("wisdom", 0.0)
    raise ValueError(f"wiz_limit_break mode 未知: {mode!r}")


def wiz_multiply(wiz_value, wiz_coef, alignment="floor"):
    """智力倍率查表。超出量<=0 恒 0（智力未过 1200 无增幅）。"""
    excess = wiz_value - STATUS_THRESHOLD
    if excess <= 0:
        return 0.0
    if alignment == "floor":
        key = excess + 1
        value = 0.0
        for threshold, multiply in wiz_coef:
            if key >= threshold:
                value = multiply
            else:
                break
        return value
    if alignment == "ceil":
        for threshold, multiply in wiz_coef:
            if threshold > excess:
                return multiply
        return wiz_coef[-1][1]
    raise ValueError(f"wiz_limit_break alignment 未知: {alignment!r}")


def course_coef(distance_m, course_coef_table):
    """距离系数：取不大于比赛距离的最大阈值档（现行全 1.0，口径惰性）。"""
    value = course_coef_table[0][1]
    for threshold, multiply in course_coef_table:
        if distance_m >= threshold:
            value = multiply
        else:
            break
    return value


def eligible(row, tables):
    """技能是否吃增幅：rarity 在规则表内，且非被排除的继承技能。"""
    rarity = row.get("rarity")
    if rarity not in tables["rules"]:
        return False
    if tables["rules"][rarity] and str(row.get("id", "")).startswith("9"):
        return False
    return True


def boost_pct(params, horse, phase, distance_m, mode="raw",
              alignment="floor"):
    """单次发动的增幅比例（如 0.221 = 效果值 +22.1%）。"""
    tables = load_tables(params)
    style_ex = 1 if horse.spec.oonige and horse.spec.style == 1 else 0
    coef = tables["phase_coef"].get((phase, horse.spec.style, style_ex))
    if coef is None:
        coef = tables["phase_coef"][(phase, horse.spec.style, 0)]
    return coef * wiz_multiply(wiz_input(horse, mode), tables["wiz_coef"],
                               alignment) \
        * course_coef(distance_m, tables["course_coef"])
