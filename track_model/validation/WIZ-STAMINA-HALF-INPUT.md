# 智力突破 Buff / 耐力胜负 sqrt(耐力-1200) 入参是否折半：代码实物定案

日期：2026-12-24。只读核查范围：722 反编译树
`workspace/projects/uma-722-decompile/full/src-tree`、`uma-track-model/il2cpp`
（含 gallop-slice）、`validation/STAT-HALF-EVIDENCE.md`、
`validation/ENGINE-CALIB-SECOND.md`、race-mechanics zh
（`RACE-MECHANICS-ZH.md` 与 part1/part4）。未运行克隆仓代码，未读真实包原文件。

## 结论先行（分级，不猜）

| 项 | 定案 | 级别 |
|---|---|---|
| 客户端是否存在两公式本体/调用点入参 | **不存在**：两计算器在客户端只有接口 + Null 空壳，工厂唯一具体子类是回放 AI 且返回 Null；全树无消费调用点。入参在服务端具体计算器里取，客户端实物读不到 | **已证实（阴性）** |
| 耐力胜负（StaminaLimitBreakBuff，スタミナ勝負）入参 | **折半侧**：`基础耐力 + 技能加成`，即 BaseStamina（>1200 部分折半→+队伍加成→×干劲→钳制）再加绿技能修正，`sqrt(该值-1200)`。与代码里最终属性 `Stamina` 的构成同形 | **候选·强**（理论明文 + 代码构成同形；无本体实读，未到已证实） |
| 智力突破 Buff（WizLimitBreakBuff）入参 | **原始侧**：`原始智力 × 干劲 + 技能修正`（引擎 `wiz_mech` 口径），不折半、不含跑法适性。反方候选 `BaseWiz + 技能修正`（折半）不能排除 | **候选**（措辞对照 + 档位表可达性 + 单场敏感性三项弱证据同向；无本体实读） |
| 两项的精确合成细节 | 队伍加成是否计入、钳制上下限、赛道类型加成（addStamina/addWiz）是否计入、智力档位对齐方式 | **未知** |

一句话：**代码实物只能定案「本体不在客户端」，定不了入参本身。**
耐力按折半、智力按原始是当前证据下最合理的候选口径，但两项都必须
保留开关，待多场效果量定标后才能升已证实。STAT-HALF-EVIDENCE.md §4
两行「未知」据此更新为「候选·强 / 候选」，不升已证实。

## 1. RaceParameter 的 Base/Raw 五维（已证实）

`umamusume/StandaloneSimulator/IRaceParameter.cs:8-28`：接口并列
`int RawSpeed/RawStamina/RawPow/RawGuts/RawWiz` 与
`float BaseSpeed/BaseStamina/BasePow/BaseGuts/BaseWiz`，另有
Motivation / MotivationCoef。`Gallop/IHorseRaceInfo.cs:8` 继承
IRaceParameter，故服务端计算器经 owner 能同时拿到 Raw、Base 与最终属性
`Speed/Stamina/Pow/Guts/Wiz`（:44-52）——三套口径在接口面都可达，
接口面本身不区分两 Buff 用哪套。

`StandaloneSimulator/RaceParameter.cs`：

- `:9` `STATUS_THRESHOLD = 1200`；Raw 五维 `:13-71`（int），
  Base 五维 `:73-131`（float）。
- 构造器 `:163` 入参五维原样存 Raw（`:171-175`），工作变量逐维
  `x-1200` 比较 + `*0.5f` 替换（speed/stamina/pow/guts/wiz 五处同构，
  `:183-263`），之后 +单人模式队伍加成（`:264-276`）、
  `AdjustByMotivation` 乘干劲并钳制（`:289-308`、`:351-389`）写入 Base。
  即 **Base = clamp((half(Raw) + 队伍加成) × 干劲)**，half 为 >1200 部分折半
  （截距式大常数伪影未逐字读到，靠结构 + HP 对账，见 STAT-HALF-EVIDENCE §1/§3）。
- `:312` 静态 `AdjustRawStatus(float)` 同一折半逻辑；722 全树 grep
  该名只有定义本身，**客户端无调用者**【实读·阴性，本轮复核】。
- 调用者 `Gallop/HorseData.cs:841`：入参是服务端下发 RaceHorseData 的
  面板五维。HorseData 对外转发 Raw*/Base* 两套（`:441-536`）。

最终属性构成（`Gallop/HorseRaceInfo.cs`）：

- `InitBaseStatusAdjust`（`:1993-2090`）：
  `_baseStaminaAdjusted = clamp(BaseStamina + addStamina, 1, [2000])`；
  `_baseWizAdjusted = clamp(BaseWiz × ProperRunningStyleCoef + addWiz, 1, [2000])`
  ——**智力乘跑法适性系数，耐力不乘**。addStamina/addWiz 是赛道类型加成
  （GetRaceTypeAdjust `:2092` 起）。上限 2000 仅在未解锁
  `UnlockFlag.RemoveStatusMaxLimit`（RaceDefine.cs:444，值 8）时钳制；
  与 `StaminaLimitBreakBuff` 解锁标志（:443，值 4）是两个不同标志，勿混
  （719 切片文档 FORMULAS-SKILL.md:115 把钳制分支记在
  StaminaLimitBreakBuff 名下，722 实读为 RemoveStatusMaxLimit，
  以 722 为准；719 命名/取值是否漂移未在本轮核）。
- 逐帧 getter：`Stamina`（`:1023-1045`）=
  `clamp(ApplyModifier(Stamina, _baseStaminaAdjusted), 1, [2000])`；
  `Wiz`（`:1155-1177`）同构。ApplyModifier 即绿技能等技能修正通道。
  故 **最终耐力 ≈ 基础耐力 + 赛道类型加成 + 技能修正**；
  **最终智力 ≈ 基础智力 × 跑法适性 + 赛道类型加成 + 技能修正**。

## 2. 两 Buff 的客户端实物：只有接口 + Null（已证实·阴性）

722 全树 grep `WizLimitBreakBuff|StaminaLimitBreakBuff`（.cs）命中面如下，
无一处公式本体或入参读取：

- 接口：`StandaloneSimulator/IHorseWizLimitBreakBuffCalculator.cs`
  只有 `float GetValue()` + `void Setup()`（无入参）；
  `IHorseStaminaLimitBreakBuffCalculator.cs` 只有
  `float TargetSpeed { get; }` + `void UpdateStaminaLimitBreakBuff(float deltaTime)`
  （入参只有时间）。**接口签名不携带属性入参**，属性只能由具体计算器
  构造时捕获 owner 后自行读取——而具体计算器不在客户端。
- Null 实现：`HorseWizLimitBreakBuffCalculatorNull.GetValue()` 恒 0；
  `HorseStaminaLimitBreakBuffCalculatorNull.TargetSpeed` 恒 0、Update 空体。
- 工厂：`Gallop/HorseRaceAIBase.cs:559/561` 两 `Create*Calculator()` 为
  abstract；全树唯一具体子类 `HorseRaceAIReplay`（:107-115）两工厂都
  `return new …Null()`。`UpdateActivateStatusStamina/WizLimitBreakBuff`
  （AIBase:1205-1215）只是调工厂换入计算器实例，不读属性。
- 消费面：`StaminaLimitBreakBuffAddTargetSpeed`（AIBase:476-484）转发
  计算器 TargetSpeed；`GetWizLimitBreakBuffValue()`（AIBase:1217-1221）
  转发 GetValue()。全树 grep 两名**无其他调用者**——技能效果合成处
  （智力突破乘到 ID=27/22 技能上、耐力突破加到目标速度上）不在客户端。
- 参数定义面在客户端：`Gallop/RaceParamDefine.cs:588-626`
  StaminaLimitBreakBuffParam（TargetSpeedForStaminaCoef /
  TargetSpeedForWholeCoef / 距离系数表 / 随机表）、`:628-690`
  WizLimitBreakBuffParam（PhaseParam / WizCoef{WizThreshold, Multiply} /
  CourseDistanceCoef / SkillSelectionRuleByRarity），挂在
  RaceParamDefine 的 `StaminaLimitBreakBuff` / `WizLimitBreakBuff` 字段
  （:1469-1471）。**只有字段结构，数值在 paramdefine 数据文件，
  公式与入参不在类型定义里。**
- 事件面：`StandaloneSimulator/SimulateEventType.cs` 有
  `StaminaLimitBreakBuff`（枚举值 7），回放事件参数只有
  horseIndex + finishTime（RaceEventPlayer.cs:541-545），**不带效果量**；
  智力突破**无事件类型**。真实包因此只能观测耐力突破的发动时刻，
  观测不到两项的效果量数值。
- il2cpp 线既有结论与此一致：INTERFACE-IMPL-REPORT.md:124-125 两接口
  「仅 Null、本体不在」；gallop-slice/FORMULAS-STANDALONE.md §0.3
  「耐力/智力突破只有接口 + Null 实现，真实比赛模拟的具体 AI 不在
  客户端二进制内」；STUB-MAP.md S-12/S-14 只有工厂与状态面。

结论：**入参来源在服务端具体计算器内，本地实物无从实读。**
以下两节的定案只能靠理论明文与代码构成/参数表结构互证，
级别上限为候选。

## 3. 耐力胜负 sqrt(耐力-1200)：候选·强 = 折半侧（Base + 技能）

证据：

1. **理论明文用「基础耐力」**：race-mechanics-zh-part4.md:44-48
   「耐力上限突破（Stamina Limit Break）スタミナ勝負……如果马娘的
   **基础耐力 + 技能加成**高于 1200，她在达到最大冲刺速度时将获得
   一个额外的目标速度增益」。该节自述「根据游戏参数文件推断、
   确证程度不如逆向工程」（:46），故不能升已证实；但用词是明确的
   基础属性口径。
2. **「基础属性」在同一理论体系内已定义为折半后**：
   race-mechanics-zh-part1.md:185-195「原始属性超过 1200 的部分，
   在转换为基础属性之前会被减半」「基础属性是经干劲修正后的原始
   属性」。与 RaceParameter 代码构成（§1）一致。故「基础耐力」
   一词在该体系内无歧义地指 BaseStamina（折半 + 干劲），不是面板值。
3. **代码构成同形**：最终属性 `Stamina` = ApplyModifier(技能修正,
   clamp(BaseStamina + addStamina))（§1），正是「基础耐力 + 技能加成」
   的形状（理论未提 addStamina 赛道类型加成，是否计入未知）。
   服务端计算器若直接读 `owner.Stamina` 即得此口径，无需另行拼装；
   读 RawStamina 再拼干劲/技能则是额外绕路。架构上折半侧更自然
   （此为推断，非实读）。
4. 量级自洽：面板耐力 1850、干劲 1.0、绿 60 时，折半侧入参
   = 1525+60 = 1585，sqrt(385) ≈ 19.6；原始侧 = 1910，
   sqrt(710) ≈ 26.6，相差约 36%。两口径效果量差异足够大，
   多场定标可分（见 §5）。

反方：无任何实物指向原始侧；唯一保留是理论该节自述推断来源、
公式图片缺失，sqrt 式本身（含系数 TargetSpeedForStaminaCoef 的
乘入位置）未在实物中读到。

**定案：候选·强，入参 = BaseStamina + 技能修正（折半），
sqrt(入参-1200)。** 引擎若现用原始侧应改折半侧或保留开关对照；
升已证实需多场效果量定标（§5）。

## 4. 智力突破 Buff：候选 = 原始侧（Raw × 干劲 + 技能），折半侧未排除

理论原文（race-mechanics-zh-part4.md:90-94）：「当马娘的智力（Wiz）
属性超过 1200 时……智力倍率以使用者的智力属性减去 1200 后对照下表
确定。**此处使用的智力属性受心情（motivation）与技能修正影响，
但不受跑法适性影响。**」档位表 WizThreshold 从 1 到 1901、末档 9999
（:98-149），与 RaceParamDefine.WizCoef{WizThreshold, Multiply}
结构对应。

先排除一口径：**不是最终属性 Wiz**。最终 Wiz 含
ProperRunningStyleCoef 跑法适性乘数（HorseRaceInfo.cs:2043-2046），
与「不受跑法适性影响」直接矛盾【代码 + 理论互证，已证实排除】。
剩下两个候选都满足「受干劲 + 技能、不受跑法」：

- A 原始侧：`RawWiz × 干劲 + 技能修正`（引擎 wiz_mech 口径，
  ENGINE-CALIB-SECOND.md §4 的 wiz_buff_raw_wiz 变体）；
- B 折半侧：`BaseWiz + 技能修正`（BaseWiz 已含折半 + 队伍加成 + 干劲）。

指向 A 的三项弱证据（同向，但各自不决定）：

1. **措辞对照**：同一理论体系内，作者在技能发动率处明写「基础智力
   属性」（part2:112）、耐力胜负处明写「基础耐力 + 技能加成」
   （part4:48），唯独智力突破处只写「智力属性」并逐项列明受/不受
   哪些修正。若入参是 BaseWiz+技能，写「基础智力 + 技能加成」即可
   一语道尽，与耐力节平行；作者改用合成式描述，更像在描述一个
   不是现成字段的拼装值（Raw×干劲+技能在代码里无现成属性，
   BaseWiz+技能也无现成属性——此点对 A 的支持有限，故只算弱证据）。
2. **档位表可达性**：档位是「入参-1200」的阈值，表到 1901（倍率
   1.11）、9999（1.12）。B 口径下入参 = BaseWiz+绿，面板智力 2000、
   干劲 1.04 时 BaseWiz ≈ 1664，超出量约 464，只用到 441 档；
   要够到 801 档需面板智力约 2650，1901 档需约 4760（无队伍加成/
   绿技能估算）。A 口径下面板 2000×1.04 超出量 880 已过 801 档，
   1901 档需面板约 2980。5 周年同时移除了属性 2000 上限
   （part1:177「这一上限以及其后所有属性上限，都已在 5 周年时
   移除」，与 RemoveStatusMaxLimit 解锁标志对应），档位表预留
   未来空间本身合理，不能单凭此定案；但 A 口径下整张表的利用率
   明显更贴合当前面板量级。STAT-HALF-EVIDENCE §4 原记录
   「paramdefine WizCoefArray 阈值档到 1901 与原始口径相容」同此。
3. **单场敏感性**：ENGINE-CALIB-SECOND.md §3，half_mech_wizraw
   （A 口径）使逐匹 |用时差| 均值 0.57→0.54（五变体最优）、
   真实胜者 runner6 用时差 +0.98→+0.44s、名次均值 4.65→3.85，
   收益分配更像真实；代价是整体更偏快（胜者差 -0.33→-0.57s）。
   单场 20 seed，作者自述「单场不足以定案入参口径」。

指向 B 的保留：一般公式入参默认用 Base 一侧（HP 上限等已证实，
STAT-HALF-EVIDENCE §3）；若服务端实现图省事读 BaseWiz+技能修正，
与耐力侧同构。理论例「1325 智力即超出 125，对应 141 阈值、
倍率 0.14」（part4:96）只说明入参值 1325 时的查表，不说明 1325
是面板值还是 Base 值，且超出量 125 对应 141 档的对齐方式本身
未明（RESTORE-ENGINE-MAP.md:165 记为待核「wiz-1199」对齐问题），
不能用作口径证据。

**定案：候选 A（原始侧，不折半），B 未排除。** 引擎维持
wiz_buff_raw_wiz 开关默认关、对照保留的现状是合适的；
翻默认或定版前须多场定标。

## 5. 未知与定标路径

未知（实物无据，不猜）：

- 两计算器服务端本体的入参读取字段（Raw/Base/最终属性）——
  客户端只有 Null，这是本轮最硬的阴性结论。
- 队伍加成（singleModeTeamRank 的 AddStatus）是否计入两入参：
  B 口径与耐力口径经 Base 自动含队伍加成，A 口径不含；
  理论两节均未提单人模式队伍加成。
- 赛道类型加成 addStamina/addWiz 是否计入；钳制（[1,2000] 或
  RemoveStatusMaxLimit 解锁后无上限）是否作用于入参。
- 智力档位对齐：超出量 125→141 档的查表规则（向上取档 /
  wiz-1199 偏移 / 例有误），未定。
- 耐力 sqrt 式的系数乘入位置与随机表（TargetSpeedRandomTable）
  的合成顺序；公式图片缺失、参数数值不在本轮范围文件内。

定标路径（不靠猜、靠效果量）：

- 耐力：事件 type7 只给发动时刻不给效果量，须用多场真实包的
  终盘目标速度/用时差反推增益量级，在面板耐力分布拉开的构成
  （如 1300 vs 1850 同场）下比较 sqrt(折半侧-1200) 与
  sqrt(原始侧-1200) 两预测的相对增益比（§3 量级差约 36%）。
- 智力：无事件面，须用固有/进化/金技能（ID=27/22）的实际效果量
  或多场同构成 A/B 变体对照；关键构成是面板智力高但干劲/绿技能
  不同的马，使 A/B 两口径预测倍率差拉大（如面板 1800：A 超出量
  约 600→约 0.89 档，B 超出量约 300→约 0.44–0.50 档，倍率差近一倍，
  单场敏感性已有方向性信号，多场可定）。
- 在定标完成前，引擎两项都保留开关、口径标注候选级别，
  矩阵/优化器结论不得把任一口径当已证实。

## 6. 证据索引

- 722 代码：`StandaloneSimulator/IRaceParameter.cs:8-28`、
  `RaceParameter.cs:9,13-131,163-308,312,351-389`、
  `IHorseWizLimitBreakBuffCalculator.cs`、
  `IHorseStaminaLimitBreakBuffCalculator.cs`、
  两 Null 计算器、`SimulateEventType.cs`（StaminaLimitBreakBuff=7）；
  `Gallop/HorseData.cs:441-536,841`、`HorseRaceInfo.cs:1004-1177,
  1993-2090`、`IHorseRaceInfo.cs:8,44-52`、`HorseRaceAIBase.cs:
  476-486,559-561,1205-1221`、`HorseRaceAIReplay.cs:107-115`、
  `RaceParamDefine.cs:588-690,1469-1471`、`RaceDefine.cs:439-448`、
  `RaceEventPlayer.cs:541-545`。全树 grep 两 Buff 名与
  AdjustRawStatus、GetWizLimitBreakBuffValue、
  StaminaLimitBreakBuffAddTargetSpeed 的命中面见 §2（阴性结论）。
- il2cpp 文档：INTERFACE-IMPL-REPORT.md:124-125,209-214；
  gallop-slice/FORMULAS-STANDALONE.md §0.3、§8（:439-446）；
  gallop-slice/FORMULAS-SKILL.md:115（719 钳制标志命名，与 722
  实读有出入，已在 §1 标注）；gallop-slice/STUB-MAP.md S-12/S-14；
  RESTORE-ENGINE-MAP.md:165（wiz-1199 对齐待核）。
- 理论 zh：race-mechanics-zh-part1.md:177,185-195；
  part2:112；part4:44-48（耐力）、:90-149（智力档位表）、:96（例）。
- 既有验证：STAT-HALF-EVIDENCE.md §1/§3/§4；
  ENGINE-CALIB-SECOND.md §1/§3/§4（wizraw 敏感性、开关现状）。
