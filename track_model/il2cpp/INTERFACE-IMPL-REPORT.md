# 判定本体寻址：InterfaceImpl 实现者全查（719 合成 metadata）

日期：2026-12-22 夜。任务：Gallop 切片结论「位置意识/冲刺/目标速度/技能判定
本体不在命名类型」之后，查合成 metadata / method_map 的 InterfaceImpl
实现者、StandaloneSimulator 接口实现、回放派生类，定位本体寻址。
**只落盘本地，未推仓。**

产物：本报告、`interface-impl-scan.json`（全量数据）、
`tools/interface_impl_scan.py`（可复跑解析器，只读输入）。

证据分级：**【实物】** = 本地文件直接解析/实读；**【推断】** = 由结构推出；
**【未证实】** = 未读/无法由现有实物裁定。

## 0. 结论先行

**FORMULAS-STANDALONE §10 建议的 (a) 已做完，阴性定案（在合成 metadata
命名类型范围内）【实物】：**

1. StandaloneSimulator 全部 31 个接口，在全部 99 个 image、55,579 个
   TypeDef 中查直接实现者 + 派生类 + 子接口实现者的传递闭包：
   位置意识（IHorsePositionKeepCalculator）、标杆（IHorsePaseMakerCalculator）、
   基础目标速度、焦躁、积蓄脚力、耐力保持、耐力/智力突破、冲刺前比拼、
   领先确保、全开冲刺、顺序变化计数的**具体实现者有且只有 Null 类**。
   没有藏在 Gallop/全局命名空间/其他程序集的非 Null 实现者，也没有
   靠改名躲开名字检索的实现者——接口实现表不依赖名字。
2. 仅有的非 Null 计算器实现：`Gallop.HorseTargetSpeedCalculatorOverRun`、
   `Gallop.HorseTargetLaneCalculatorOverRun`（+ 策略
   `Gallop.TargetLaneStrategyOverRun`、`StandaloneSimulator.TargetLaneStrategyOverTake`）、
   `StandaloneSimulator.HorseVisibleCalculator`。即客户端只保留
   **OverRun（终盘冲线后）与可见性**的真实计算，比赛本体计算不在客户端。
3. 冲刺（LastSpurt）连接口都没有：全 umamusume.dll 无 LastSpurt 计算器
   类型（只有枚举 `LastSpurtCalcResult` 与触发器类名），
   `HorseRaceAIBase` 的冲刺五属性全 abstract，唯一派生
   `HorseRaceAIReplay` 全部返回 false/0/True 常量【实读】。
4. 技能判定：`ISkillTrigger` 是 **0 方法的标记接口**；其实现闭包
   191 类（SkillTriggerBase + 189 派生 + SkillTriggerNull），全部方法
   只有 `.ctor`×190、`GetTag`×67、`GetTagList`×5、`.cctor`×1，
   **没有任何判定方法**（无 IsTrigger/CheckTrigger，全程序集同名检索 0）。
   `ISkillParamModifier`（11 法，含 CalcApplyValue/Apply×3）与
   `ISkillAbility`（get_AbilityType）**实现者为 0**——效果修正本体同样不在。
5. 回放派生树完整枚举（§4）：RaceManager / HorseRaceAIBase /
   HorseRaceInfo / SkillManager / RaceHorseManagerBase / CourseManager /
   RaceViewBase 的派生类**全部是 Replay / StoryReplay / CutInEditor**，
   无实时模拟派生类。`HorseRaceAIReplay` 的 12 个 Create*Calculator
   工厂实读全返回 Null（可见性与 OverRun 两类除外）【实读】。

即：**真实比赛模拟（位置意识/标杆/目标速度/冲刺/技能判定/效果修正）
的判定本体不在 719 客户端二进制的命名类型内**，与「服务端算完、
客户端读 RaceSimulateReader 回放」的形态一致【推断】。剩余路线只有
FORMULAS-STANDALONE §10 的 (b) 逐帧数据反推与 (c) paramdefine 语义对位，
以及 §6 列出的少量未读地址（OverRun 本体、CreatePaseMakerCalculator 体）。

## 1. 解析方法与实物对账【实物】

输入（哈希实测，与 synthetic-metadata-fetch.md 记录一致）：

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| `artifacts-719/uma719_global-metadata.dat` | 38,362,508 B | `27301d3f…7926e0e` |
| `artifacts-719/uma_method_map.tsv` | 208,096 行 | `4b5d0f7c…2e0a` |

注意：`uma719_metadata_report.txt/.final.json` 里的 section 偏移是**旧版**
（interfaces 仅 1,276 B、多段为 0），与现本体 header 不符，**勿用**。
现本体 header（v31，31 组 offset/size）实测：

- typeDefinitions @26500804，4,890,952 B = 55,579 × 88 B；
- interfaces @26402612，98,192 B = **24,548 个 i32 TypeIndex**；
- interfaceOffsets @38032316，330,192 B；vtableMethods 1,811,364 B；
- methods 12,321,720 B = 342,270 × 36 B；images 99 个，
  umamusume.dll 为 type 0–32,570（32,571 类）。

TypeDef 88 B 布局用已知类型校准（IHorseRaceAI=161、Null=193/205/206、
RaceUtil=454 等，flags 接口 0xa1 / abstract 0x81 / sealed 0x101 与
TypeAttributes 吻合）：name/namespace/byvalTypeIndex/declaring/parent/
element/genericContainer/flags/fieldStart/methodStart/event/property/
nested/**interfacesStart**/vtableStart/interfaceOffsetsStart + 8 个 u16
计数（method/property/field/event/nested/vtable/**interfaces**/ifoff）
+ bitfield + token。

接口条目是 TypeIndex，经各 TypeDef 的 `byvalTypeIndex` 反查到 TypeDef：
**24,548 条全部解析成功、0 未解析**，且 Σ interfaces_count = 24,548
与 section 条数精确相等；parentIndex 54,224 条同样 0 未解析。
已知样本对位正确（193 Null → 194 IHorsePositionKeepCalculator 等）。

语义要点【实物】：interfaces 列表是**直接实现**（派生类列表为空，
如 HorseRaceAIReplay interfaces=[]），故实现者须取
「直接实现者 ∪ 其全部派生 ∪ 子接口实现者闭包」，本报告的
「有效/具体实现者」均为此闭包。接口继承在 SS 相关范围内只有一处：
`Gallop.IHorseRaceInfo : StandaloneSimulator.IRaceParameter`。

合成 metadata 的已知剥离/伪影（影响结论边界，见 §7）：
declaringTypeIndex 全为 -1（嵌套关系剥离，嵌套类以 `<>c` 等名字平铺）；
event/property/nestedTypes section 为空；interfaceOffsets 的接口 ID
是另一套索引空间（同一接口跨类一致，如 IRaceParameter 恒为 57418，
但与 byval 对不上，未映射【未证实】，本报告不依赖它）；
个别 token 异常（如 RaceUtil 0x7f0001c6）。

寻址口径警告【实物】：metadata 的 methodStart 与 method_map 的槽位
index **不是同一编号**（如 Gallop.RaceManager metadata methodStart=113308，
method_map 槽位 113329 起，差 21，系嵌套类方法在槽序中交错）。
SS 段与 horse 段恰好重合。Cpp2IL 切片用 method_map 槽位，
类型归属用 metadata，两者勿混。

## 2. StandaloneSimulator 31 接口实现者全表【实物】

SS 命名空间共 297 类（idx 137–455）：接口 31、具体 219、abstract 23、
Null 17、枚举 7。31 接口实现闭包如下（具体 = 非 abstract 非接口；
全量见 json）：

| idx | 接口 | 法数 | 直接实现者 | 具体实现者（闭包） | 判定 |
|---:|---|---:|---|---|---|
| 191 | IHorsePaseMakerCalculator | 1 | HorsePaseMakerCalculatorNull | 仅 Null | **标杆本体不在** |
| 194 | IHorsePositionKeepCalculator | 5 | HorsePositionKeepCalculatorNull | 仅 Null | **位置意识本体不在** |
| 207 | IHorseBaseTargetSpeedCalculator | 2 | HorseBaseTargetSpeedCalculatorNull | 仅 Null | **基础目标速度不在** |
| 208 | IHorseTargetSpeedCalculator | 3 | Null + Gallop.…OverRun | Null + OverRun | 仅 OverRun 本体 |
| 200 | IHorseTargetLaneCalculator | 7 | Null + Gallop.…OverRun | Null + OverRun | 仅 OverRun 本体 |
| 201 | ITargetLaneStrategy | 1 | TargetLaneStrategyBase(abs) | Null / OverTake / Gallop.…OverRun | 变道策略部分在 |
| 211 | IHorseTemptationCalculator | 7 | HorseTemptationCalculatorNull | 仅 Null | 焦躁本体不在 |
| 165 | IHorseAccumulateConservePowerCalculator | 5 | …Null | 仅 Null | 积蓄脚力不在 |
| 166 | IHorseConservePowerCalculator | 5 | …Null | 仅 Null | 同上 |
| 160 | IHorseStaminaKeepCalculator | 2 | …Null | 仅 Null | 耐力保持不在 |
| 159 | IHorseConsumeStaminaCalculator | 3 | CompeteBeforeSpurtNull + SecureLeadNull | 仅两 Null | 冲刺前比拼/领先确保不在 |
| 167 | IHorseRunAtFullSpeedCalculator | 2 | …Null | 仅 Null | 全开冲刺不在 |
| 169 | IHorseStaminaLimitBreakBuffCalculator | 2 | …Null | 仅 Null | 耐力突破不在 |
| 171 | IHorseWizLimitBreakBuffCalculator | 2 | …Null | 仅 Null | 智力突破不在 |
| 180 | IHorseOrderChangeCounter | 11 | …Null | 仅 Null | 顺序变化计数不在 |
| 213 | IHorseVisibleCalculator | 4 | HorseVisibleCalculator | 本体在 | 可见性本体在 |
| 161 | IHorseRaceAI | 76 | Gallop.HorseRaceAIBase(abs) | Gallop.HorseRaceAIReplay | 仅回放 AI |
| 437 | ISkillTrigger | **0** | SkillTriggerBase(abs) + SkillTriggerNull | 181 类全无判定法 | **技能判定不在** |
| 436 | ISkillParamModifier | 11 | **无** | 无 | **效果修正不在** |
| 429 | ISkillAbility | 1 | **无** | 无 | 同上 |
| 432 | ISkillDetail | 18 | SkillDetail | 数据类在 | 仅数据面 |
| 216 | IYamlLoadable | 1 | **无** | 无 | 与判定无关（疑服务端/剥离） |
| 137 | ICourseAttribute | 2 | CourseStraight/Corner/Slope | 三本体在 | 赛道属性在 |
| 148 | IRaceCourseAttributeAccessor | 4 | Gallop.…Null + Gallop.RaceManager(abs) | Null + Replay 系 | 回放面 |
| 190 | IRaceParameter | 12 | RaceParameter / Gallop.HorseData / Gallop.HorseRaceInfo(abs) / …Simple / Gallop.IHorseRaceInfo(接口) | 数据面 5 类 | 参数面在 |
| 195–197 | IProper{Distance,GroundType,RunningStyle}Accessor | 4/2/4 | Gallop.HorseData | HorseData | 适性面在 |
| 441 | IRaceEventRecorder | 25 | Gallop.…Null + Gallop.RaceManager(abs) | Null + Replay 系 | 记录面 |
| 442 | IRaceRandomGenerator | 4 | RaceRandom + Gallop.RaceManager(abs) | RaceRandom + Replay 系 | 随机源在 |
| 443 | IRaceTimeAccessor | 6 | Gallop.RaceManager(abs) + Gallop.…Null | Replay 系 + Null | 时间面 |

补充名字面复核【实物】：umamusume.dll 内 `Calculator` 命名类型共 54 个，
除上表 Null/接口外只有静态辅助类（Hp/InitialLane/Order/OvertakeTarget/
Slope/Delay/Phase/BorderTime/SkillAbilityValueLevel 等）与 Gallop OverRun
三类（HorseAccelCalculatorOverRun 无接口，CalcAccelPerSec 一法）；
`PositionKeep` 命名仅 Null/接口/枚举/PositionKeepParam；
`LastSpurt` 命名仅枚举与触发器类。名字面与接口面互相印证。

## 3. 技能判定寻址【实物】

- `ISkillTrigger`（437）0 方法标记接口；`SkillTriggerBase`（222，
  abstract，1 法 .ctor）派生 189 类（180 具体 + 10 abstract 含基类），
  方法名全集 {.ctor:190, GetTag:67, GetTagList:5, .cctor:1}。
  即触发器类只携带「我是谁（Tag）」，逐帧求值方法不存在于这些类型。
- 全局命名空间另有 `SkillTriggerBase`（7262，.ctor/.cctor，2 字段，
  无派生）与 SkillTriggerPhase/Type/AllPhaseRandom（7262 段），
  是解析侧注册表类，非判定本体【推断，方法面实物】。
- `SkillTriggerCreatorSimulate` 只有 CreateTriggerTagList 系列
  （解析侧，restore-skilltrigger 已记）；全程序集 `Trigger` 命名方法
  230 个，余者为 UI/实况/主数据查询，无技能逐帧判定入口。
- Gallop 侧 `SkillManager`（16488，abstract，24 法）唯一派生
  `SkillManagerReplay`（16489，4 法：CreateSkillView/UpdateFirstGroup/
  UpdateSecondGroup/.ctor）——表现层，无 SkillManagerSimulate 类型。
- `ISkillParamModifier.CalcApplyValue` 在全程序集只有接口声明本身，
  无任何实现方法同名。

结论：技能触发求值与效果修正的本体与位置意识等同理，不在客户端
命名类型；客户端只剩 Tag 注册表 + SkillDetail 数据 + 效果表现。

## 4. 回放派生树【实物】

parentIndex 全图派生（idx / 法数）：

```
Gallop.RaceManager (16729, abs, 231)
└─ Gallop.RaceManagerReplayBase (16753, abs, 241)
   ├─ Gallop.RaceManagerReplay (16734, 23)
   │  └─ Gallop.RaceManagerCutInEditor (16730, 3; SetupSimulator 空体【实读】)
   └─ Gallop.RaceManagerStoryReplay (16754, 77)
Gallop.HorseRaceAIBase (15700, abs, 125) : IHorseRaceAI
└─ Gallop.HorseRaceAIReplay (15701, 30)          ← 唯一派生
Gallop.HorseRaceInfo (15703, abs, 295) : IHorseRaceInfo, IRaceParameter
└─ Gallop.HorseRaceInfoReplay (15704, 51)
   └─ Gallop.HorseRaceInfoStoryReplay (15706, 3)
Gallop.SkillManager (16488, abs, 24)
└─ Gallop.SkillManagerReplay (16489, 4)          ← 唯一派生
Gallop.RaceHorseManagerBase (15719, abs, 60) : IRaceHorseManager
├─ Gallop.RaceHorseManagerReplay (15723, 11)
└─ Gallop.RaceHorseManagerCutInEditor (15720, 7)
Gallop.CourseManager (15612, abs, 54)
└─ Gallop.CourseManagerReplay (15615, 65)        ← 唯一派生
Gallop.RaceViewBase (16470, abs, 117) : IRaceView
├─ Gallop.RaceViewReplay (16479, 105)
├─ Gallop.RaceViewStoryReplay (16482, 59)
└─ Gallop.ReceViewLegendReplay (16484, 6; 原拼写 Rece)
StandaloneSimulator.TargetLaneStrategyBase (202, abs, 6)
├─ TargetLaneStrategyNull (203) / TargetLaneStrategyOverTake (204)
└─ Gallop.TargetLaneStrategyOverRun (15731, 3)
```

Gallop 内 `Replay` 命名类型在 umamusume.dll 共 16 个（json 全量），
除上树外为 RaceSoundReplay/JikkyoAccessorReplay/Dialog*；
含 umamusume.Http 段请求/响应类（idx ≥33058）共 40 个，均非模拟本体。
`Gallop.HorseRaceInfoSimple`（15705，219 法）是 IHorseRaceInfo 的
另一具体实现（非 HorseRaceInfo 派生），为简化数据面【推断】。

`HorseRaceAIReplay` 工厂实读（src-horse/umamusume.extra.cs）：
CreatePositionKeep/Temptation/TargetLane/BaseTargetSpeed/ConservePower/
StaminaLimitBreak/WizLimitBreak/CompeteBeforeSpurt/SecureLead
全 `return new …Null()`；CreateVisible 返回真实 HorseVisibleCalculator；
CreateTargetSpeed/TargetLaneCalculatorOverRun 返回 OverRun 本体。
注：CreateSecureLeadCalculator 实读返回 HorseCompeteBeforeSpurtCalculatorNull
（非 SecureLeadNull），两类同接口——是真代码还是反编译类型混淆【未证实】，
不影响结论。

## 5. 本体寻址总表

| 判定 | 接口/基类地址 | 客户端本体 | 寻址结论 |
|---|---|---|---|
| 位置意识 | IHorsePositionKeepCalculator 194 | 仅 Null 193 | 不在客户端 |
| 标杆 | IHorsePaseMakerCalculator 191（仅 Update 一法） | 仅 Null 192；注入点 RaceHorseManagerReplay.CreatePaseMakerCalculator 槽位 105546（体未读【未证实】，预期 Null） | 不在客户端 |
| 基础目标速度 | IHorseBaseTargetSpeedCalculator 207 | 仅 Null 205 | 不在客户端 |
| 目标速度合成 | IHorseTargetSpeedCalculator 208 | Null 206 + OverRun 15708（槽位 105223–105227） | 仅 OverRun |
| 目标跑道 | IHorseTargetLaneCalculator 200 / ITargetLaneStrategy 201 | Null + OverRun 15707（105212–105222）/ OverTake 204 / OverRun 策略 15731（105595–105597） | 部分在 |
| 冲刺规划 | 无接口；HorseRaceAIBase abstract 属性面 | Replay 返回常量 | 不在客户端 |
| 焦躁/积蓄/突破/比拼/领先/全开 | 211/165/166/169/171/159/167 | 仅 Null | 不在客户端 |
| 可见性 | IHorseVisibleCalculator 213 | HorseVisibleCalculator 212 | 在（已切片） |
| 技能触发判定 | ISkillTrigger 437（标记）+ SkillTriggerBase 222 派生 189 | 只有 Tag | 不在客户端 |
| 技能效果修正 | ISkillParamModifier 436 / ISkillAbility 429 | 实现者 0 | 不在客户端 |
| AI 编排 | IHorseRaceAI 161 → HorseRaceAIBase 15700 | 仅 Replay 15701 | 回放面 |
| 比赛编排 | RaceManager 16729 | ReplayBase/Replay/Story/CutInEditor | 回放面 |

## 6. 下一刀（按性价比）

1. OverRun 本体三类 + HorseAccelCalculatorOverRun（槽位 104349–104350）
   公式实读：是客户端仅存的真实速度/变道计算，可能与本体共用
   paramdefine 语义（如 OverRun 目标速度如何由当前速度/剩余距离合成）。
   horse 段切片已含 105212–105227，src-horse 已有反编译，未做公式报告。
2. `RaceHorseManagerReplay.CreatePaseMakerCalculator`（槽位 105546）与
   CutInEditor 版（105535）体实读，确认标杆注入恒为 Null，闭环 §5。
3. 判定本体转 (b) 逐帧数据反推 / (c) paramdefine 字段语义对位；
   客户端侧不要再找模拟实现类——接口面已证明不存在（§7 边界内）。

## 7. 结论边界【未证实项】

- 结论范围 = **合成 metadata 的命名 TypeDef 全集**（99 image）。
  合成 metadata 是重建产物：declaring 剥离、部分 section 为空、
  interfaceOffsets ID 空间未映射，证明它不是原样 metadata；
  若重建时系统性漏掉某类实现者，本结论会被推翻——但 interfaces
  条数与计数精确对账、已知实现关系与反编译产物逐项吻合、
  Null 工厂实读互证，漏检概率低【推断】。
- 泛型构造类型、运行时动态加载程序集、原生代码（.so 内非托管逻辑）
  不在 TypeDef 检索范围内【未证实】；但计算器接口若有托管实现，
  必以 TypeDef 形式出现于某 image，已全查。
- 服务端模拟本体是否存在/如何实现，本报告无证据，仅由客户端形态
  推断【推断】。
- CreatePaseMakerCalculator 体、OverRun 公式、CreateSecureLead 返回
  类型真伪，未读/未定【未证实】，见 §6。
