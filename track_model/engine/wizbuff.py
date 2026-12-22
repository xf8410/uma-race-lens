"""智力突破 Buff（5周年）：技能效果增幅 = PhaseCoef(跑法,阶段) × WizMultiply(智力)。
PhaseCoef 与 TargetAbilityTypeArray=[27,22] 来自 paramdefine.WizLimitBreakBuff 实测；
WizMultiply 档位来自用户提供表（1300:0.1 1400:0.2 1500:0.5 1600:0.8 1700:0.85
1800:0.9 1900:1.0 2000:1.01），档位间线性插值，表外外推标注 STUB（见 STUBS.md S-12）。
校验：1700逃前期 0.26×0.85=22.1%、先 0.21×0.85=17.9%、差末期 0.23×0.85=19.6%，与用户表一致。
阶段映射假设：前期/中期/末期/最终 = phase 0/1/2/3（STUB）。"""
# [phase][style] 系数（paramdefine WizLimitBreakBuff.PhaseParamArray，大逃同逃）
PHASE_COEF = {
    0: {1: 0.26, 2: 0.21, 3: 0.19, 4: 0.15},
    1: {1: 0.23, 2: 0.21, 3: 0.18, 4: 0.17},
    2: {1: 0.19, 2: 0.21, 3: 0.23, 4: 0.25},
    3: {1: 0.16, 2: 0.21, 3: 0.24, 4: 0.27},
}
# 用户档位表（参考）：1300:0.1 1400:0.2 1500:0.5 1600:0.8 1700:0.85 1800:0.9 1900:1.0 2000:1.01
# 与 paramdefine WizCoefArray 在 1900/2000 档冲突（代码表为 0.95/1.0），以代码为准。
WIZ_TABLE = [(1200, 0.0), (1300, 0.1), (1400, 0.2), (1500, 0.5), (1600, 0.8),
             (1700, 0.85), (1800, 0.9), (1900, 0.95), (2000, 1.0)]  # 代码表档位点
# paramdefine WizLimitBreakBuff.WizCoefArray 全表（WizThreshold, Multiply），
# 阈值按 wiz-1199 对齐档位点（1700->501->0.85 与用户表吻合；对齐方式为推断 STUB）
WIZ_COEF_ARRAY = [(1,0),(21,.02),(41,.04),(61,.06),(81,.08),(101,.10),(121,.12),(141,.14),
 (161,.16),(181,.18),(201,.20),(221,.26),(241,.32),(261,.38),(281,.44),(301,.50),(321,.56),
 (341,.62),(361,.68),(381,.74),(401,.80),(421,.81),(441,.82),(461,.83),(481,.84),(501,.85),
 (521,.86),(541,.87),(561,.88),(581,.89),(601,.90),(621,.91),(641,.92),(661,.93),(681,.94),
 (701,.95),(721,.96),(741,.97),(761,.98),(781,.99),(801,1.0),(901,1.01),(1001,1.02),
 (1101,1.03),(1201,1.04),(1301,1.05),(1401,1.06),(1501,1.07),(1601,1.08),(1701,1.09),
 (1801,1.10),(1901,1.11),(9999,1.12)]
DEFAULT_TARGET_TYPES = (27, 22)  # paramdefine TargetAbilityTypeArray=[27,22]；Gallop 枚举实读: 27=目标速度,22=当前速度(自然减速)（非加速度）

def wiz_multiply(wiz, params=None):
    """智力系数：paramdefine WizCoefArray 阶梯查表（代码实物，优先于用户档位表）。"""
    table = WIZ_COEF_ARRAY
    if params:
        try:
            table = [(e["WizThreshold"], e["Multiply"]) for e in
                     params["WizLimitBreakBuff"]["WizCoefArray"]["Array"]]
        except Exception:
            pass
    key = wiz - 1199
    val = 0.0
    for threshold, multiply in table:
        if key >= threshold:
            val = multiply
        else:
            break
    return val

def wiz_boost_pct(wiz, style, phase, params=None):
    """返回增幅比例（如 0.221 = +22.1%）。params 含 WizLimitBreakBuff 时优先用其 PhaseCoef。"""
    coef = PHASE_COEF[phase][style]
    if params:
        try:
            arr = params["WizLimitBreakBuff"]["PhaseParamArray"]["Array"]
            for entry in arr:
                if entry["Phase"] == phase:
                    for sp in entry["RunningStyleParamArray"]["Array"]:
                        if sp["RunningStyle"] == style and sp.get("RunningStyleEx", 0) == 0:
                            coef = sp["Coef"]
        except Exception:
            pass
    return coef * wiz_multiply(wiz, params)
