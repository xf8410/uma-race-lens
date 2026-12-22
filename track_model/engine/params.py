"""参数层：优先读 CDN 解密的 race-paramdefine.json（1432 数值），缺失时用内置默认值。
默认值来源：paramdefine 实测值 + 《大赛理论 5.1》。官方拼写 PaseDown/PaseUp（少 u）。
2026-12-22 第五批：加载器白名单放开——paramdefine 119 顶层键全量合并
（此前只进 DEFAULTS 的 56 键、63 键被静默丢弃，见 il2cpp/RESTORE-PROGRESS.md
与 engine/PATCH-MERGE-5.md）。机制类 23 键同时登记进 DEFAULTS（paramdefine
实测值），文件缺失时也能喂 S-06/S-15/S-21 等 STUB；仅登记数值、不猜公式，
引擎尚无消费代码，轨迹不变。演出类 35 键与元数据 5 键只载入不使用。"""
import json, os

DEFAULTS = {
    "raceBaseSpeedBaseSpeed": 20.0, "raceBaseSpeedBaseDistance": 2000.0,
    "raceBaseSpeedDistanceRate": 1000.0,
    "accelPowCoef": 0.0006, "accelPowCoefUpSlope": 0.0004, "AccelPowCoefSqrt": 500.0,
    "declBase": 1.0, "declRateStart": 1.2, "declRateMiddle": 0.8, "declRateEnd": 1.0,
    "declRateHpZero": 1.2, "DeclRatePositionKeepPaseDown": 0.5,
    "addSpeedParamCoef": 0.002, "baseTargetSpeedCoef": 1.05,
    "StartSpeed": 3.0, "StartAccelAdd": 24.0, "startDelayMax": 0.1,
    "LastSpurtDistanceGoalBuffer": 60.0, "lastSpurtSpeedDelta": 0.1,
    "lastSpurtStep2PerVal1": 15.0, "lastSpurtStep2PerVal2": 0.05,
    "LastSpurtTargetSpeedGutsCoef1": 450.0, "LastSpurtTargetSpeedGutsPow": 0.597,
    "LastSpurtTargetSpeedGutsCoef2": 0.0001,
    "Speed": {"MinSpeedRate": 0.85, "MinSpeedGutsCoefSqrt": 200.0,
              "MinSpeedGutsCoef": 0.001, "TargetSpeedMin": 13.0,
              "PhaseAccelCoefArray": {"Array": [
                  {"Start": 1, "Middle": 1, "End": 0.996, "Last": 0.996},
                  {"Start": 0.985, "Middle": 1, "End": 0.996, "Last": 0.996},
                  {"Start": 0.975, "Middle": 1, "End": 1, "Last": 1},
                  {"Start": 0.945, "Middle": 1, "End": 0.997, "Last": 0.997}]},
              "PhaseAccelCoefExArray": {"Array": [
                  {"Start": 1.17, "Middle": 0.94, "End": 0.956, "Last": 0.956}]}},
    "BasetTargetSpeed": {  # 官方拼写 Baset
        "PhaseBaseTargetSpeedPerArray": {"Array": [
            {"Start": 100, "Middle": 98, "End": 96.2, "Last": 96.2},
            {"Start": 97.8, "Middle": 99.1, "End": 97.5, "Last": 97.5},
            {"Start": 93.8, "Middle": 99.8, "End": 99.4, "Last": 99.4},
            {"Start": 93.1, "Middle": 100, "End": 100, "Last": 100}]},
        "PhaseBaseTargetSpeedPerExArray": {"Array": [
            {"Start": 106.3, "Middle": 96.2, "End": 95, "Last": 95}]},
        "BaseTargetSpeedRandomMinusVal1": -0.65, "BaseTargetSpeedRandomMinusVal2": 5500.0},
    "Block": {"FrontBlockDistanceGap": 2.0, "FrontBlockLaneGap": 0.0416667,
              "SideBlockDistanceGap": 1.05, "SideBlockLaneGap": 0.111111,
              "FrontBlockMaxSpeedRateMin": 0.988, "FrontBlockMaxSpeedRateMax": 1.0},
    "Hp": {"HpInitialVal1": 0.8, "HpDecBase": 20.0, "HpMaxCoefOoNige": 0.86,
           "HpMaxCoefNige": 0.95, "HpMaxCoefSenko": 0.89, "HpMaxCoefSashi": 1.0,
           "HpMaxCoefOikomi": 0.995, "SpeedGapParam1": 12.0, "SpeedGapParam1Pow": 144.0,
           "HpDecRateBaseTemptation": 1.6, "HpDecRateMultiplyDownSlopeAccelMode": 0.4, "HpDecRateBasePositionKeepPaseDown": 0.6,
           "HpGutsCoef": 200.0, "HpGutsCoefSqrt": 600.0,
           "HpDecRateBaseNormal": 1.0, "HpDecRateBaseCompeteTopNige": 1.4,
           "HpDecRateBaseTemptationAndCompeteTopNige": 3.6,
           "HpDecRateBaseCompeteTopOonige": 3.5,
           "HpDecRateBaseTemptationAndCompeteTopOonige": 7.7},
    "PositionKeep": {
        "PositionKeepCheckIntervalSec": 2.0, "PositionKeepCoolDownSec": 1.0,
        "PositionKeepStartSection": 1, "PositionKeepEndSection": 10,
        "PositionKeepContinueSection": 1,
        "PositionKeepSpeedUpBaseTargetSpeedMultiply": 1.04,
        "PositionKeepSpeedUpEndDistanceDiff": 4.5,
        "PositionKeepSpeedUpEndDistanceDiffOne": 12.5,
        "PositionKeepSpeedUpEndDistanceDiffOonige": 17.5,
        "PositionKeepOvertakeEndDistanceDiff": 10.0,
        "PositionKeepOvertakeEndDistanceDiffOonige": 27.5,
        "PositionKeepOvertakeBaseTargetSpeedMultiply": 1.05,
        "PositionKeepPaseUpDownDistanceDiffMinSenko": 3.0,
        "PositionKeepPaseUpDownDistanceDiffMaxSenko": 5.0,
        "PositionKeepPaseUpDownDistanceDiffMinSashi": 6.5,
        "PositionKeepPaseUpDownDistanceDiffMaxSashi": 7.0,
        "PositionKeepPaseUpDownDistanceDiffMinOikomi": 7.5,
        "PositionKeepPaseUpDownDistanceDiffMaxOikomi": 8.0,
        "PositionKeepPaseBaseDistance": 1000.0, "PositionKeepPaseBaseDistanceCoef": 0.0008,
        "PositionKeepPaseDownBaseTargetSpeedMultiply": 0.915,
        "PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle": 0.945,
        "PositionKeepPaseUpBaseTargetSpeedMultiply": 1.04,
        "PositionKeepPaseUpExBaseTargetSpeedMultiply": 2.0,
        "PositionKeepSpeedUpStartPerVal1": 20.0, "PositionKeepOvertakeStartPerVal1": 20.0,
        "PositionKeepPaseUpStartPerVal1": 15.0,
        # 标杆动态更换参数（paramdefine 实物 10/10/2，语义未定案 S-02；
        # 登记于此使 paramdefine 合并可读入，引擎暂不使用）
        "PaseMakerChangeForwardRunningStyleRange": 10.0,
        "PaseMakerChangeMostForwardStyleRange": 10.0,
        "PaseMakerChangeTopHorseNotMostForwardStyleCount": 2},
    # 地面状况修正 [良,稍重,重,不良]（paramdefine 实测）
    "_groundModifierParamTurf": {"Array": [
        {"addSpeed": 0, "addPower": 0, "multiHpSub": 1},
        {"addSpeed": 0, "addPower": -50, "multiHpSub": 1},
        {"addSpeed": 0, "addPower": -50, "multiHpSub": 1.02},
        {"addSpeed": -50, "addPower": -50, "multiHpSub": 1.02}]},
    "_groundModifierParamDirt": {"Array": [
        {"addSpeed": 0, "addPower": -100, "multiHpSub": 1},
        {"addSpeed": 0, "addPower": -50, "multiHpSub": 1},
        {"addSpeed": 0, "addPower": -100, "multiHpSub": 1.01},
        {"addSpeed": -50, "addPower": -100, "multiHpSub": 1.02}]},
    "WizLimitBreakBuff": {},  # 有 paramdefine 时填充 PhaseParamArray 等，见 wizbuff.py
    "Temptation": {"TemptationLotSectionMin": 2, "TemptationLotSectionMax": 9,
                   "TemptationStartPerVal1": 13.0,
                   "TemptationForceEndTime": 12.0, "TemptationEndCheckTime": 3.0,
                   "TemptationEndPer": 55.0, "OikomiToSashiPer": 10.0,
                   "OikomiToSenkoPer": 20.0, "OikomiToNigePer": 70.0,
                   "SashiToSenkoPer": 25.0, "SashiToNigePer": 75.0,
                   "SenkoToNigePer": 100.0},
    "Slope": {"UpSlopeAddSpeedVal1": 200.0, "DownSlopeAddSpeedVal1": 0.3,
              "DownSlopeAddSpeedVal2": 10.0, "DownSlopeAddSpeedStartWizRate": 0.04,
              "DownSlopeAddSpeedEndPer": 20.0},
    "Skill": {"AbilityTimeDivideDistance": 1000.0, "CoolDownTimeDivideDistance": 1000.0,
              "LotActivatePerVal1": 100.0, "LotActivatePerVal2": 9000.0,
              "ActivatePerMin": 20.0, "LaneMoveAddParam1": 0.0002,
              "LaneMoveAddParam2": 0.5,
              # 条件键求值用（paramdefine 实测，2026-12-22 补齐）
              "InfrontHorseNearDistance": 2.5, "BehindHorseNearDistance": 2.5,
              "InfrontHorseNearLaneDistance": 0.0556,
              "BehindHorseNearLaneDistance": 0.0556, "GoodStartTime": 0.05,
              # behind_near_lane_time_set1 的参数组（paramdefine 实物；
              # set1=数组首项[推断]，S-24）
              "BehindNearParamArray": {"Array": [
                  {"Distance": 5.0, "LaneDistance": 0.15}]}},
    "Near": {"DistanceThreshold": 3.0, "LaneDistanceThreshold": 0.16667},
    "Surrounded": {"DistanceGapAbs1": 1.5, "LaneGap1": 0.16667,
                   "DistanceGap2": 3.0, "LaneGapAbs2": 0.08333},
    "CompeteFight": {"DistanceGap": 3.0, "LaneGap": 0.25,
                     "TargetContinueTime": 2.0, "SpeedGap": 0.6,
                     "TargetOrderPer": 50.0, "HpPer": 5.0, "HpPer2": 15.0,
                     "AddParam1Coef1": 200.0, "AddParam1Coef2": 0.708,
                     "AddParam1Coef3": 0.0001, "AddParam2Coef1": 160.0,
                     "AddParam2Coef2": 0.59, "AddParam2Coef3": 0.0001},
    # 以下参数组 paramdefine 实物（2026-12-22 接入，见 STUB-CLEARANCE S-14）；
    # 默认值仅为文件缺失时回退，运行时以 race-paramdefine.json 全量合并为准
    "CompeteTop": {"CheckStartDistance": 150.0, "CheckEndSection": 6,
                   "EndSection": 9, "DistanceGap1": 3.75, "LaneGap1": 0.165,
                   "DistanceGap2": 5.0, "LaneGap2": 0.416,
                   "TimeCoef1": 700.0, "TimeCoef2": 0.5, "TimeCoef3": 0.012,
                   "AddParam1Coef1": 500.0, "AddParam1Coef2": 0.6,
                   "AddParam1Coef3": 0.0001},
    "CompeteBeforeSpurt": {}, "SecureLead": {},
    # 积蓄脚力/全开冲刺参数组（paramdefine 实物；机制 opt-in 默认关，
    # 公式中未定案部分见 STUB-CLEARANCE2 S-14，cfg conserve_power /
    # extra_spurt=True 启用做敏感性实验）
    "ConservePower": {
        "ReleaseConservePowerAccelCoef": 0.001,
        "ReleaseConservePowerDeclCoef": 130.0,
        "ReleaseConservePowerActivityTimeCoef": 1450.0,
        "ConservePowerDefaultCoolDownTime": 1.5,
        "ConservePowerReleasableActivityTimeThreshold": 0.2,
        "ConservePowerIncreaseCoefArray": {"Array": [
            {"Mode": 1, "Coef": 6.7}, {"Mode": 2, "Coef": 4.2}]},
        "ConservePowerDecreaseCoefArray": {"Array": [
            {"Mode": 3, "Coef": 0.95}, {"Mode": 4, "Coef": 0.8}]},
        "ConservePowerDecreaseAccelCoefArray": {"Array": [
            {"Mode": 3, "Coef": 0.98}, {"Mode": 4, "Coef": 0.8}]},
        "ConservePowerRunningStyleCoefArray": {"Array": [
            {"RunningStyle": 1, "Coef": 1.0}, {"RunningStyle": 2, "Coef": 0.75},
            {"RunningStyle": 3, "Coef": 1.0}, {"RunningStyle": 4, "Coef": 0.7}]},
        "ReleaseConservePowerAccelRunningStyleAndDistanceTypeCoefArray":
            {"Array": []},
        "ReleaseConservePowerActivityTimeDistanceTypeCoefArray":
            {"Array": [{"DistanceType": 1, "Coef": 0.45},
                       {"DistanceType": 2, "Coef": 1.0},
                       {"DistanceType": 3, "Coef": 0.875},
                       {"DistanceType": 4, "Coef": 0.8}]}},
    "ExtraTargetSpeed": {
        "ExtraTargetSpeedStartParam": 2001.0,
        "ExtraTargetSpeedStartFoundation": 1.0,
        "ExtraTargetSpeedMaxParam": 3000.0,
        "ExtraTargetSpeedMaxFoundation": 2.0,
        "ExtraAccelSuppressCoef": 0.068, "ExtraAccelExponent": 1.5,
        "ExtraSkillAccelSuppressCoef": 0.0,
        "BeforeExtraAccelSuppressCoef": 0.0,
        "ExtraTargetRawSpeedParam": 2001.0,
        "ExtraPowerAdjustCoef": 100000.0},
    "StaminaLimitBreakBuff": {},
    "forceInMoveLaneThreshold": 0.12,
    "forceInMoveTargetSpeedAddRunningOut": 0.02,
    "forceInMoveTargetSpeedAddProceding": 0.01,
    "forceInMoveTargetSpeedAddInsertion": 0.01,
    "forceInMoveTargetSpeedAddChasing": 0.03,
    "forceInMoveTargetSpeedAddRandomRange": 0.1,
    "visibleDistance": 20.0,
    # 变道速度（paramdefine 实测；公式见 engine/LANE-SPEED-RECONCILE.md）
    "laneMoveSpeedBase": 0.02, "laneMoveSpeedAdd": 0.3,
    "laneMoveSpeedPowCoef": 0.001, "laneMoveSpeedOutCoef": 0.05,
    "laneMoveAccelMoveSpeedBaseCoef": 1.5,
    # --- 第五批白名单放开：机制类 23 键（paramdefine 实测值，仅登记待公式）---
    # S-15 冲刺：lastSpurt* 四字段（候选选择法等 HorseLastSpurtCalculator 本体）
    "LastSpurtTargetSpeedCoefSqrt": 500, "lastSpurtDistanceMaxFromGoal": 100,
    "lastSpurtStep2SpeedDelta": 0.10000000149011612,
    "lastSpurtBaseTargetSpeedAddCoef": 0.009999999776482582,
    # S-06 变道/封堵/外移：overTake*/Congestion*/lastMoveOut*
    # （目标跑道公式等 TargetLaneStrategy* 本体，勿猜）
    "overTakeDistPerSpeed": 15, "overTakeCoolDownTime": 1.5,
    "overTakeCountCoolDownTime": 6, "overTakeInLaneCoefEnd": 1,
    "overTakeOutLaneCoefEnd": 1.149999976158142,
    "CongestionLaneGapAbs": 0.30000001192092896, "CongestionHorseCntThreshold": 3,
    "lastMoveOutLaneNormalizeVal": 0.10000000149011612, "lastMoveOutLaneCoef": 0.5,
    "lastMoveOutLaneAddRandom": 0.10000000149011612,
    "LastMoveOutStartFinalCornerRate": 0,
    # S-21 空间计时阈值：BehindPosCheck*（重置/计数口径等触发器子类本体）
    "BehindPosCheckDistanceThresholdTop": 12.5,
    "BehindPosCheckDistanceThreshold": 50,
    "BehindPosCheckLaneDistanceMeterThreshold": 0.15000000596046448,
    # 其余机制候选：语义未证实，只登记（Global.SingleModeAdd* 疑育成侧加成）
    "Global": {"FinishTimeCoef": 1.1799999475479126, "SingleModeAddSpeed": 400,
               "SingleModeAddStamina": 400, "SingleModeAddPow": 400,
               "SingleModeAddGuts": 400, "SingleModeAddWiz": 400},
    "CourseSetAdjust": {"CoefAndThresholdArray": {"Array": [
        {"Coef": 0.05000000074505806, "StatusThreshold": 300},
        {"Coef": 0.10000000149011612, "StatusThreshold": 600},
        {"Coef": 0.15000000596046448, "StatusThreshold": 900},
        {"Coef": 0.20000000298023224, "StatusThreshold": 2000}]}},
    "Popularity": {"Z1Add": 1, "Z1Coef": 0.20000000298023224, "Z2Add": 1,
                   "Z2Coef": 0.20000000298023224, "RankCenterZ1Pow": 1.5,
                   "RankCenterZ2Pow": 0.800000011920929, "DeviationBase": 50,
                   "DeviationCoef": 10, "DeviationThreshold": 55,
                   "DeviationMinus": 54, "DeviationFix": 1},
    "Defeat": {"DefeatSameRunningStylePer": 75, "DefeatGutsOrderPer": 33,
               "DefeatTemptaionCount": 1, "DefeatFrontBlockAccumulateTime": 1,
               "DefeatLoseFinishOrder": 2, "DefeatLoseBashinDiff": 5,
               "DefeatProperDistance": 6, "DefeatProperGround": 6,
               "DefeatMotivation": 2},
    "WaitStartDashSec": 0.07500000298023224,
}

# 白名单放开的 63 键分类（2026-12-22 对 data/race-paramdefine.json 实测：
# 119 顶层键 = 原 DEFAULTS 56 + 以下 63）。机制类已登记进 DEFAULTS；
# 演出/元数据类仅由 load_params 全量载入、引擎不消费。paramdefine 新增
# 未分类键同样全量载入（不静默丢弃），分类表由测试对账提醒补登记。
PARAMDEFINE_MECHANISM_KEYS = (
    "Global", "LastSpurtTargetSpeedCoefSqrt", "lastSpurtDistanceMaxFromGoal",
    "lastSpurtStep2SpeedDelta", "CourseSetAdjust",
    "lastSpurtBaseTargetSpeedAddCoef", "CongestionLaneGapAbs",
    "CongestionHorseCntThreshold", "lastMoveOutLaneNormalizeVal",
    "lastMoveOutLaneCoef", "lastMoveOutLaneAddRandom",
    "LastMoveOutStartFinalCornerRate", "overTakeDistPerSpeed",
    "overTakeCoolDownTime", "overTakeCountCoolDownTime",
    "overTakeInLaneCoefEnd", "overTakeOutLaneCoefEnd", "Popularity",
    "Defeat", "BehindPosCheckDistanceThresholdTop",
    "BehindPosCheckDistanceThreshold",
    "BehindPosCheckLaneDistanceMeterThreshold", "WaitStartDashSec",
)
PARAMDEFINE_PRESENTATION_KEYS = (
    "runMotionSpeedCoef", "runMotionSpeedMin", "runMotionSpeedMax",
    "runMotionSpeedBaseHorseSpeed", "runMotionSpeedHorseSpeedRate",
    "runMotionBlendRateMinSpeedOffset", "runMotionBlendRateMaxSpeedOffset",
    "laneMoveRotYThresholdPerSec", "laneMoveRotYThresholdRotZ",
    "laneMoveRotYPerMovedLane", "laneMoveRotYMax", "laneMoveRotYRotatePerSec",
    "laneMoveRotYRotatePerSecToZero", "laneMoveRotZThresholdPerSec",
    "laneMoveRotZThresholdRotZ", "laneMoveRotZPerMovedLane", "laneMoveRotZMax",
    "laneMoveRotZRotatePerSec", "laneMoveRotZRotatePerSecToZero",
    "RunMotionSpeedCoefByRunningType",
    "DisableWinnerOverRunMotionConditionArray", "footDirtBaseEnergy",
    "lowerDirtBaseEnergy", "upperDirtBaseEnergy", "dirtDistance", "dirtAngle",
    "footDirtStep", "lowerDirtStep", "upperDirtStep", "EventCameraIntervalSec",
    "EventCameraUnPlayableDistanceFromGoal",
    "SkillCutInEventCameraUnPlayableDistanceFromGoalTeamStadium", "Camera",
    "Jikkyo", "Sound",
)
PARAMDEFINE_META_KEYS = (
    "m_GameObject", "m_Enabled", "m_Script", "m_Name", "paramDefineVersion",
)
_CANDIDATES = [
    os.path.join(os.path.dirname(__file__), "..", "data", "race-paramdefine.json"),
    os.path.expanduser("~/workspace/projects/uma-cdn-decrypt/samples/race-paramdefine.json"),
]

def _merge(dst, src):
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst

def load_params(path=None):
    """返回 (params, source_label)。容错：文件不存在/结构不符 -> 内置默认值。
    paramdefine 顶层键全量合并（119/119），不再按 DEFAULTS 白名单截断；
    DEFAULTS 仅作文件缺失/字段缺失时的回退。"""
    import copy
    params = copy.deepcopy(DEFAULTS)
    for p in ([path] if path else []) + _CANDIDATES:
        if p and os.path.isfile(p):
            try:
                raw = json.load(open(p, encoding="utf-8"))
                obj = raw
                if isinstance(raw, dict) and isinstance(raw.get("data"), dict) \
                        and "PositionKeep" in raw["data"]:  # data/race-paramdefine.json 包装
                    obj = raw["data"]
                    obj.setdefault("paramDefineVersion", raw.get("_paramDefineVersion"))
                elif isinstance(raw, dict) and "objects" in raw:  # Unity bundle 导出结构
                    obj = next(o["data"] for o in raw["objects"]
                               if o.get("classId") == 114 and "PositionKeep" in o.get("data", {}))
                _merge(params, obj)
                return params, (f"paramdefine:{os.path.basename(p)} "
                                f"(version={obj.get('paramDefineVersion','?')}, "
                                f"keys={len(obj)}/{len(obj)})")
            except Exception:
                continue
    return params, "builtin-defaults(STUB: paramdefine not found)"
