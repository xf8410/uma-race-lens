# 赛道模型证据台账（离线迭代线 C）

> 汇总日期：2026-12-25。只汇总下列 8 份既有材料，不新增实测、不改引擎、不推送：
> `MODEL-ITERATION-THIRD.md`、`MISSING-SYNTHETIC.md`、`MISSING-SKILLS-ZH.md`、
> `SYNTHETIC-SKILL-SEPARATION.md`、`validation/STAT-HALF-EVIDENCE.md`、
> `validation/WIZ-STAMINA-HALF-INPUT.md`、`validation/FOUR-KEYS-DISCRIMINATION-PREP.md`、
> `validation/SKILL-THREE-LAYER-FIRST.md`（8 份均存在并已读）。
> 这 8 份材料引用的代码、日志、JSON 与其他报告，本台账未逐一复读；
> 「证据来源」列写的是本台账的直接出处，代码行号等为转引该出处的记录。
> 材料之间有新旧关系时以较新定案为准，并在条目中标明被更新的旧口径。

## 0. 先说清三个最容易混的口径

### 0.1 两组「4 键 21 项」不是同一组（共 6 键）

两组都是 4 个键、21 项，纯属数字巧合，构成不同，禁止合并叙述：

| | 真阻塞 4 键 | 合成线 4 键 |
|---|---|---|
| 出处 | `validation/FOUR-KEYS-DISCRIMINATION-PREP.md`（源头 `SKILL-4KEYS-HACHIMI.md`） | `MISSING-SYNTHETIC.md`、`MISSING-SKILLS-ZH.md` |
| 键与项数 | `is_behind_in` 16 项、`is_popularity_top_character_activate_advantage_skill` 2 项、`activate_count_param_skill` 1 项、`remain_distance_viewer_id` 2 项 | `is_behind_in` 16 项、`behind_near_lane_time_set1` 2 项、`is_run_at_full_speed` 2 项、`activate_count_param_skill` 1 项 |
| 技能数 | 17 个（14+1+1+1） | 19 条技能记录（14+2+2+1） |
| 「项」的定义 | 条件串中该键的出现次数（term 数）；如 viewer 的 2 项是同一字段的 `>=800` 与 `<=850` 两项 | 分支单元数；如 Shadow Break 固有/继承各有两分支同含 `is_behind_in`，故外道 14 技能记 16 项 |
| 引擎现状 | 4 键全部不进 ctx、恒 False + stub_hits，无一实现 | 2 键恒 False（`is_behind_in`、`activate_count_param_skill`）；前列突围已有推断实现（D5m/L0.15 道宽）；全力冲刺为 opt-in 全开状态、默认关 |
| 共同部分 | 两组只共享 `is_behind_in` 与 `activate_count_param_skill` 两键（16+1=17 项）；各自独有 2 键 4 项；两组合计 6 个不同键 | 同左 |

推论纪律：

- 说「4 键 21 项」时必须带组名（真阻塞组 / 合成线组），否则指代不明。
- 合成线的敏感性结论（`MISSING-SYNTHETIC.md`）只覆盖合成线 4 键，
  对真阻塞组独有的 popularity、viewer 两键没有任何证据；
  真阻塞组的判别设计（`FOUR-KEYS-DISCRIMINATION-PREP.md`）也不覆盖
  前列突围与全力冲刺两键。
- `MISSING-SKILLS-ZH.md` 的 19 技能清单是合成线组的清单，不是真阻塞组的清单。

### 0.2 矩阵有效率 42.1%（旧）与 45.0%（新）不得混比

| | 旧口径 | 新口径（当前基线） |
|---|---|---|
| 出处 | `MODEL-ITERATION-THIRD.md` §3 对照列（折半前） | `MODEL-ITERATION-THIRD.md` §3（2026-12-24 整批重录） |
| 口径标识 | 折半关（`stat_half_over1200` 默认关时期） | `stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24` |
| 有效 | 1079/2560 = 42.1% | 1153/2560 = 45.0%（普通 1098 + 常驻 55） |
| 能发动但无效 | 999（39.0%） | 913（35.7%，880 + 常驻无收益 33） |
| 不能发动 | 482（18.8%） | 494（19.3%） |

- 规格两批相同：草/泥×短/英/中/长×逃/先/差/追 32 格×80 池=2560，
  5 seed CRN，焦点速2200/耐1700/力1700/根1300/智1700，预算 1500。
  唯一口径变化是 1200 折半翻默认；旧 cells/results 已备份
  （`exhaustive/matrix/.cells-pre-half-20261224/`、`results-pre-half-20261224.json`），
  新 `results.json` SHA-256 为
  `141c1d7049595c1448d402a8314d1e0e0e5529639b2aaa49d6f7620b0597136c`
  （>512KiB 按打包政策不入仓，哈希钉死在 `MODEL-ITERATION-THIRD.md` §3）。
- 逐技能-格换桶 705/2560（27.5%）：无效→有效 361、有效→无效 288、
  无效→不能 34、不能→无效 21、不能→有效 1。净差 +74（1153−1079）
  是双向迁移的残差，**不得读作技能变强/变弱，不得跨口径拼构筑结论**。
- 两个百分比都是**模型内相对量，非真实胜率**；42.1% 及更早基线仅作对照。
- 注意新口径分组里「跑法逃 44.4%」是新矩阵的分组有效率，
  与旧口径总有效率 42.1% 无关，勿混。
- 穷举单格与优化器未随本批重录，仍是旧口径，与新矩阵不得混比
  （`MODEL-ITERATION-THIRD.md` §6）。

### 0.3 523 三层判定：高置信只有 18 条

第一份真实包（东京 2400 草、9 匹、168 帧）技能事件 523 条
（`validation/SKILL-THREE-LAYER-FIRST.md`）：

- **能发动层全实证**（523/523，见台账 E-20）；
- **效果生效层整体是候选判定**：置信分级 A 档只有 **18 条**
  （effect_consistent 16 + partial 1 + no_evidence_candidate 1），
  B 档 77 条、C 档 115 条、D 档 259 条、not_assessable 54 条，
  D 档（混杂重）占多数。
- 另一个「18」：t>0 事件发动瞬间同马已持续技能中位数 3.0 个、
  窗口内重叠其他同马事件中位数 7.0 个，`conc_window≤1` 的低并发事件
  也只有 18 条。两个 18 定义不同（A 档是综合分级，低并发是单一指标），
  材料未声明是同一批 18 条，不得默认等同。
- A 档只表示混杂少，不表示因果已证；收益层全部为观测、非因果。
  因此「523 条已判定」只能指能发动层与计数对账，
  不能指 523 条的效果/收益都已定案。

## 1. 已证实

「已证实」= 有代码实物、确定性对账或全量计数支撑。合成/模型内计算结果
单列在 §1.5，其「已证实」仅指计算本身在给定假设下成立，不指游戏真值。

### 1.1 属性折半（1200 阈值）

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-01 | 赛道计算也折半：面板五维（Raw）进入比赛时，>1200 部分折半，再加单人模式队伍加成、乘干劲系数并钳制，得到基础属性 Base；比赛公式（HP 上限、目标速度等）用 Base 一侧。Raw 原样保留、面板数字不被改 | `validation/STAT-HALF-EVIDENCE.md` 结论先行、§1；`validation/WIZ-STAMINA-HALF-INPUT.md` §1 | 722（versionCode 722 / versionName 2.34.0）`RaceParameter.cs:9` `STATUS_THRESHOLD=1200`，构造器 `:183-263` 五维逐项 `x-1200` 比较 + `*0.5f` 替换，顺序折半→+队伍加成→×干劲→钳制；719 切片同构，机制跨版本未变。与育成训练涨幅显示无关 |
| E-02 | 五维全部折半，不是只有耐力 | `STAT-HALF-EVIDENCE.md` §1 | speed/stamina/pow/guts/wiz 五处同构替换（722 `:198/:213/:228/:243/:258` 比较、`:188-192` 五项 `*0.5f`） |
| E-03 | 入参是服务端下发的比赛马数据 `RaceHorseData` 面板五维，不是育成训练临时值 | `STAT-HALF-EVIDENCE.md` §1；`WIZ-STAMINA-HALF-INPUT.md` §1 | `Gallop/HorseData.cs:841` 构造 `RaceParameter`；HorseData 对外暴露 Raw*/Base* 两套 |
| E-04 | HP 初值被折半公式精确复现：最终耐力 = half(面板耐力)×干劲 + 绿耐力，HP 上限 = 0.8×最终耐力×跑法系数 + 距离，9/9 匹误差 ≤0.6（帧 HP 为整数，余差即取整） | `STAT-HALF-EVIDENCE.md` §3 | 第一份东京 2400 包，9 匹面板耐力 1300–1853；反序（先干劲后折半）误差 −31~+19 不成立，顺序同时被锁死。单场样本，但为确定性对账非拟合 |
| E-05 | 游戏内文本/master 本地导出无折半官方说明；CDN paramdefine 无「>1200 折半」参数项，阈值 1200 与系数 0.5 是代码常量 | `STAT-HALF-EVIDENCE.md` §2 | 阴性结论，范围限本地 master 导出（12 表，无 help/text 类表）与 CDN paramdefine 样本；paramdefine 中形似的 StatusThreshold 是技能系数分档，与折半无关 |
| E-06 | 引擎已补折半且已翻默认开：`stat_half_over1200` 默认开，显式 `False` 可关，meta 如实记录；单测 `test_stat_half_over1200_hp` 更新为默认开断言 + 显式 False 旧口径并通过 | `MODEL-ITERATION-THIRD.md` §1 | 更新 `STAT-HALF-EVIDENCE.md` 中「默认关、翻默认须重录」的旧状态；重录已于 2026-12-24 完成（§0.2）。三机制（积蓄脚力/全开冲刺/冲刺前取位）维持 opt-in 默认关，未混翻 |
| E-07 | 引擎同构成复跑：东京 2400、9 匹、20 seed，折半关胜者用时 109.205±0.166s（vs 真实 110.251s 差 −1.05s），新默认 110.367±0.184s（差 +0.12s）；新默认与显式开变体逐项一致（胜者分布/用时/leader 检查点全同），翻默认等价性成立；base 精确复现第二轮头条数 | `MODEL-ITERATION-THIRD.md` §2 | 单场构成、20 seed；胜者分布 3:18,6:1,4:1 两变体相同；recall 折半关 0.879、新默认 0.870；HP 冲线均值真实 348.1、新默认 507.5、折半关 670.9——HP 冲线仍未对齐，不因用时对齐而宣称全对齐。逃收益偏高、技能时刻 ≤2s 占比约 0.29 未解，未调参 |

### 1.2 智力突破 / 耐力胜负：本体不在客户端（阴性定案）

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-08 | 两公式本体与入参读取不在客户端：722 接口 `IHorseWizLimitBreakBuffCalculator`（`GetValue()`+`Setup()`）与 `IHorseStaminaLimitBreakBuffCalculator`（`TargetSpeed`+`UpdateStaminaLimitBreakBuff(deltaTime)`）签名不携带属性入参；唯一具体实现为 Null 空壳（恒 0/空体），工厂唯一具体子类是回放 AI 且返回 Null；全树无消费调用点 | `validation/WIZ-STAMINA-HALF-INPUT.md` §2；`MODEL-ITERATION-THIRD.md` §4 | 已证实（阴性）。入参在服务端具体计算器里取，本地读不到。参数定义面（`RaceParamDefine.cs:588-690`）只有字段结构，数值在 paramdefine 数据文件。耐力突破事件 type7 只带 horseIndex+finishTime、不带效果量；智力突破无事件类型——真实包只能观测耐力突破发动时刻，观测不到两项效果量 |
| E-09 | 智力突破入参不是含跑法适性的最终属性 Wiz | `WIZ-STAMINA-HALF-INPUT.md` §4；`MODEL-ITERATION-THIRD.md` §4 | 已证实排除：最终 Wiz 含 `ProperRunningStyleCoef` 跑法适性乘数（`HorseRaceInfo.cs:2043-2046`），与理论明文「不受跑法适性影响」直接矛盾。排除后剩原始侧/折半侧两候选（C-05） |
| E-10 | 最终属性构成：最终耐力 ≈ 基础耐力 + 赛道类型加成 + 技能修正；最终智力 ≈ 基础智力 × 跑法适性 + 赛道类型加成 + 技能修正（智力乘跑法适性、耐力不乘）；钳制 [1,2000] 仅在未解锁 `RemoveStatusMaxLimit` 时生效，与 `StaminaLimitBreakBuff` 解锁标志是两个不同标志 | `WIZ-STAMINA-HALF-INPUT.md` §1 | 722 `HorseRaceInfo.cs` `InitBaseStatusAdjust`（`:1993-2090`）与逐帧 getter 实读；719 切片文档把钳制分支记在 StaminaLimitBreakBuff 名下，以 722 为准，719 命名/取值是否漂移未核 |

### 1.3 条件键现状（两组分开记）

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-11 | 真阻塞 4 键 21 项计数经 master-cdn `skill_data` 2255 行全量复算一致：`is_behind_in` 16 项/14 技能、`is_popularity_top_character_activate_advantage_skill` 2 项/1 技能（113401211）、`activate_count_param_skill` 1 项/1 技能（101703211）、`remain_distance_viewer_id` 2 项/1 技能（300101） | `validation/FOUR-KEYS-DISCRIMINATION-PREP.md` §0；`MODEL-ITERATION-THIRD.md` §5 | 字典文件为 2026-12-22 口径（137 键/2223 行），master-cdn 现 2255 行；4 键项数/技能数与字典及 `SKILL-4KEYS-HACHIMI.md` 一致。仅 `activate_count_param_skill` 有不含此键的兜底分支（condition_2） |
| E-12 | 真阻塞 4 键恒 False 是同一条通用路径：引擎 ctx 不含 4 键（全仓 grep 引擎 `.py` 对 4 键 0 命中），`eval_condition` 遇缺键记 `stub_hits` 并使该 `@` 分支为 False；precondition 含此键时永不锁存。被动结算与静态条件路径同样不提供 4 键 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §1.1 | `engine/sim.py` `_check_skills` 约 L1335 起、`engine/skills.py` `eval_condition` L91–115（行号为该材料记录时口径）。`is_exist_chara_id` 已在 ctx 中，300101 的阻塞只剩 viewer 一键 |
| E-13 | 第一份真实包对真阻塞 4 键的直接证据为 0：9 匹持有技能中 4 键全部 0 命中 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §0；`MODEL-ITERATION-THIRD.md` §5 | 东京 2400、9 匹、523 技能事件样本。首包价值是测量基础设施已验证（E-20、E-22），不是 4 键证据 |
| E-14 | 合成线 4 键 21 单元计数经 master-cdn 2255 行复算：19 条技能记录、21 处条件出现 = 21 个分支单元（`is_behind_in` 14 技能/16 项、`behind_near_lane_time_set1` 2/2、`is_run_at_full_speed` 2/2、`activate_count_param_skill` 1/1） | `MISSING-SYNTHETIC.md` §0；`MISSING-SKILLS-ZH.md` 开头 | 中文名与说明来自本地中文文本表。外道 14 技能含继承版 3 个与固有同名（效果弱一档）；前列 2 个为富士奇石固有+继承；全力 2 个为多旺达两进化（另有兜底分支，缺的只是全力分支）；绿计数 1 个为鲁道夫象征进化（兜底分支能发动，缺的只是 3 倍持续档） |
| E-15 | 合成线两键的引擎现状：前列突围已有推断实现 D5m/L0.15 道宽（paramdefine 数组首项，S-24）；全力冲刺为 opt-in 全开状态、默认关（extra_spurt 关时恒 0） | `MISSING-SYNTHETIC.md` §0 | 「已实现」指引擎里有代码，不指语义已证实——两者的真值等级见候选栏 C-08、C-09。合成线新增的 opt-in 假设层 `cfg["hypothesis_missing_keys"]` 默认关，默认关时两阻塞键仍不进 ctx、默认口径不变，meta 记录假设配置；单测 `test_missing_keys_hypothesis_opt_in` 通过，全套 38 测 37 过，1 个既有失败 `test_static_and_composition_keys`（换回 origin 版 sim.py 同样失败，非合成线引入） |
| E-16 | 红技能共 60 个（白 32、金 14、进化 14），第一份真实比赛里只发动 3 条 | `MISSING-SKILLS-ZH.md` §五；`SYNTHETIC-SKILL-SEPARATION.md` §三 | 红技能不是「判不准」，是样本太少。代表类：扣耐力（领放牵制）、降速度（居中彷徨/束缚/恼杀术）、降加速（布阵）、焦躁延长（对领放策略）、泥地（沙上的舞姬）、降视野（睥睨八方） |

### 1.4 矩阵新基线（模型内相对量）

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-17 | 新口径矩阵 32 格整批重录完成 32/32：有效 1153（45.0%）、能发动但无效 913（35.7%）、不能发动 494（19.3%），合计 2560 | `MODEL-ITERATION-THIRD.md` §3 | 口径与规格见 §0.2。运行中 runtime 重启一次，20 格检查点同引擎哈希 `--resume` 续完；日志 `matrix-half-rerecord.log`+`matrix-half-resume.log`，报告 `exhaustive/matrix/MATRIX-REPORT.md`。全部为模型内相对量，非真实胜率 |
| E-18 | 新口径分组有效率：跑法逃 44.4%/先 51.7%/差 45.3%/追 38.8%；距离短 37.7%/英 42.5%/中 46.1%/长 53.9%；草 46.6%/泥 43.4% | `MODEL-ITERATION-THIRD.md` §3 | 模型内相对量。泥长 2500 与草长 3200 不对齐，草/泥长距离勿直比 |
| E-19 | 组合 Δ 中位跨格中位：beam 0.715s（0.386–2.020）、greedy 0.839s（0.398–1.936） | `MODEL-ITERATION-THIRD.md` §3 | 模型内相对量非胜率 |

### 1.5 第一份真实包：523 三层与分拆对账

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-20 | 能发动层全实证：523 条技能事件（t=0 共 49、t>0 共 474），唯一 (runner,skill) 501 对、唯一 skill_id 219 个；detail 分支号与 master 持续时间（`float_ability_time/10000×2400/1000`）对账 523/523 一致；target_flags 自身 479 条、零 41 条、他马/多目标 3 条 | `validation/SKILL-THREE-LAYER-FIRST.md` 结论 1 | 东京 2400、9 匹单场。detailIndex 为 0 起、与 master 分支号 1 起差 1，映射须逐技能用持续时间对账确认（`FOUR-KEYS-DISCRIMINATION-PREP.md` §1.2） |
| E-21 | 回耐/扣耐（type9）效果对齐规则实证：跳变出现在「首个帧时刻 ≥ 发动时刻的帧」之后的步长内；同受体同跳变步长合并 39 组，hp excess/期望中位数 0.998，35/39 组落在 0.8–1.25（期望 = value × 首帧 hp）；heal_only 8 条全部一致，回耐组 ratio<0.3 为 0 组 | `SKILL-THREE-LAYER-FIRST.md` 结论 2、计数 | 本包最硬的效果生效证据；同时证明帧基线须这样取，直接用发动时刻插值会把跳变抹平/错位一关键帧。回耐公式可作引擎 hp 池口径校准 |
| E-22 | 分拆工具已落地并在首包验证：帧 168（167+1 哨兵）、事件 623、技能发动 523；每马发动 58/61/54/66/70/36/65/52/61，合计 523 对账一致；事件类型技能 523、取位 39、确保领先 20、存脚/冲刺/全开/耐力胜负各 9、追比 3、出迟 1、温存 1；红技能文件 3 个（与三层判定红 3 条一致）；分拆产物 547 文件约 15MB；敏感扫描 0 命中，脱敏登记 108 处 | `SYNTHETIC-SKILL-SEPARATION.md` §三 | `replay/split_capture.py`：原始 race.json 原样保留作证据，分拆另出目录不动原文件；脱敏 fail-closed，写出前递归扫敏感键、命中非空拒绝写出。窗口全场帧重复是体积大头 |
| E-23 | 测量通道与限制（首包已验证部分）：技能事件带 frameTime/runner/skillId/detailIndex/startDistance（发动时已跑距离，精确值）/activate_count，发动事件与持有列表 100% 对账；逐帧有 lane（raw，/1000=m 为推断换算）、speed（/100=m/s 已验证）、hp、pos、blocked_by；五维/跑法/技能/适性/干劲/人气全量在包内，runner_index = frame_order−1 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §1.2 | 限制同为已确认事实：中段关键帧 dt=1.0656s（起步/终点段加密到 0.0666s），最终弯道大概率落稀疏段、帧间事件只能区间定位；HUD `hud.jsonl`（10Hz）首包未回传；末位马 pos 字段被帧时刻占用、真实距离不在包内；帧 pos 与事件 startDistance 坐标系有系统偏差（中位 0.7–1.2s，各马不一）；脱敏已抹除 viewer_id 类字段 |

### 1.6 合成计算的计算事实（假设口径，非游戏真值）

以下数字是「在假设轴取某值时模型算出什么」，计算本身已跑完并留档；
假设轴的真值不在已证实之列。全部 Δ/发动率/覆盖率为模型内相对量，
非真实胜率、非真实发动率；发动 force=True 关发动率抽签（与矩阵同口径）。

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| E-24 | 合成 episode 网格已跑：外道 912 episode、前列 2100 episode、全力 68 episode、绿计数 363 episode；矩阵补格 608 行（21 单元×合法格×假设变体）；合成引擎 episode 25 行。脚本 `exhaustive/matrix/missing_synthetic.py`，结果 `exhaustive/matrix/missing-synthetic-results.json`，耗时约 1506s（3 worker） | `MISSING-SYNTHETIC.md` §1、§6 | 网格均匀是设计量，触发覆盖率不是真实发生率。协议噪声明示：Δ 噪声底 ±0.002s（\|Δ\|≤0.002 不作信号）；B 中 default 变体（外道/绿/全力）为解析行（分支恒不发动、Δ 记 0），未逐格实跑。补格沿用 matrix.py 协议，不改矩阵池与既有 results |
| E-25 | 外道补格上界：即使 upper 上界（`is_behind_in` 恒真代入），矩阵场构成下也只有 76/640 seed 发动、Δ 中位恒 0（发动 seed 中 Δ>0.01 者 68/640，单 seed 最大约 0.35s）；any/符号假设 41/640，overtaken/δ0.2/W2.5 严格端 0/640，default 恒 False 0/640 | `MISSING-SYNTHETIC.md` §3 | 结论形态是上界：在现行矩阵口径下这 14 技能对格结论的影响 ≤ 上界行，默认恒 False 不扭曲矩阵排序。瓶颈不在阈值，在共现条件 `change_order_onetime<0` 的单 tick 窗口 + 最终弯名次几乎不动（同属性固定对手场）+ 引擎 lane 塌缩（最终弯多数马 lane=0）。矩阵场不是外道阈值的判别仪器 |
| E-26 | 前列三档阈值补格发动 36（strict D2.5/L0.0556）/38（default D5/L0.15）/62（loose D10/L0.416/any），分母均为 80 seed；loose Δ 中位（中位）0.008s、max 0.230s，长距离格收益最大（草长固有 Δ 中位 0.230s） | `MISSING-SYNTHETIC.md` §3 | strict 与 default 几乎同结果；风险只在宽松端读法。模型内相对量 |
| E-27 | 全力三假设补格全格全 seed 发动（各 40/40），差别在发动时刻与 Δ：vel≥0.98 约 200m 触发、Δ 中位 0.178s（含泥英格 0.455s 异常大值，泥英 vel≥1.00 反为 −0.147s）；vel≥1.00 Δ 中位 0.101s；extra 开在 1018–1343m 触发、Δ 中位 0.099s。合成 episode（东京 1600 先）：extra 开 5/5@1328m Δ0.123、vel≥0.98 5/5@202m Δ0.143、vel≥1.00 5/5@451m Δ0.276 | `MISSING-SYNTHETIC.md` §3、§4 C3 | 限短/英格。语义未定（U-09），此处只记假设→结果的映射 |
| E-28 | 绿计数补格（+7 绿构筑，草中/长格）：owned_green 与 owned_passive 两口径全发动（各 20/20）、Δ 中位 0.305s（分支1持续 5.4×距离/1000，约为兜底分支2 的 3 倍）；activated_green_log 与 default 同为 0/20。合成 episode：填充 0/3/6 绿两口径均 0/5，7 绿 owned 5/5 Δ0.317、activated 0/5，8 绿 owned 5/5 Δ0.334 | `MISSING-SYNTHETIC.md` §3、§4 C4 | 计数口径一错整分支价值归零或拉满、无中间带——这是敏感性事实，不是口径真值 |
| E-29 | 合成消融示例已跑（1600m，序盘加速 A + 终盘加速 B 错开）：无 76.784s、A 省 0.018s、B 省 0.074s、A+B 省 0.089s，交互 −0.003s（近可加） | `SYNTHETIC-SKILL-SEPARATION.md` §五 | 模型内相对量非真实胜率。合成分离的是模型内效果量与交互，触发阈值语义在合成里是自设的，定不了真值 |

## 2. 候选

「候选」= 有方向性证据但未到定案，或理论/翻译/推断实现。候选不得当已证实
写入构筑结论；引擎侧对应开关维持默认关或 opt-in 标注。

| 编号 | 结论 | 证据来源 | 口径/边界 |
|---|---|---|---|
| C-01 | 折半截距式 `1200+(x-1200)*0.5` | `STAT-HALF-EVIDENCE.md` §1、§5 | 推断：大常数 `3.2981647E+09f`/`1.1506811E+09f` 是 Cpp2IL 寄存器伪影，截距项未逐字读到；阈值 1200、系数 0.5、五维同构、>1200 才替换四点为原文结构，且被 HP 确定性对账（E-04）独立证实 |
| C-02 | 绿技能在折半与干劲之后加、不折半（绿耐力 0/40/60 整档加在最后才对齐） | `STAT-HALF-EVIDENCE.md` §1、§4、§5 | 推断·强：HP 对账锁顺序；绿技能在服务端/技能修正层的代码原文未读到。引擎实现顺序为折半→干劲→地面/绿技能 |
| C-03 | 全开冲刺速度 >2000 阈值用原始口径（折半后最终速度约 1700 达不到 2000，真实包全员面板 2200+ 且 type12 全发；引擎以 speed_mech = 原始×干劲+绿承载） | `STAT-HALF-EVIDENCE.md` §4、§5 | 推断·强：事件全发实证 + 理论（RACE-MECHANICS-ZH.md:1553，转引） |
| C-04 | 耐力胜负入参 = BaseStamina + 技能修正（折半侧），`sqrt(入参-1200)` | `WIZ-STAMINA-HALF-INPUT.md` §3；`MODEL-ITERATION-THIRD.md` §4 | 候选·强：理论明文「基础耐力+技能加成」（该节自述由参数文件推断、确证程度低）+「基础属性」在同一理论体系内已定义为折半后 + 代码构成同形（最终 Stamina 形状）。无本体实读，未到已证实。量级：面板耐力 1850、干劲 1.0、绿 60 时折半侧入参 1585、sqrt(385)≈19.6，原始侧 1910、sqrt(710)≈26.6，相差约 36%，多场定标可分。更新 `STAT-HALF-EVIDENCE.md` §4 该行原「未知」 |
| C-05 | 智力突破入参 = RawWiz×干劲 + 技能修正（原始侧，不折半、不含跑法适性；引擎 wiz_mech 口径，`wiz_buff_raw_wiz` 开关保留默认关） | `WIZ-STAMINA-HALF-INPUT.md` §4；`MODEL-ITERATION-THIRD.md` §4 | 候选（弱于 C-04）：措辞对照 + 档位表可达性（档位到 1901/9999，原始侧利用率更贴合当前面板量级）+ 单场敏感性（half_mech_wizraw 使逐匹 \|用时差\| 均值 0.57→0.54、真实胜者 runner6 用时差 +0.98→+0.44s、名次均值 4.65→3.85，代价整体更偏快 −0.33→−0.57s；单场 20 seed 不足以定案）三项弱证据同向。反方 BaseWiz + 技能修正（折半侧）未排除。面板 1800 智力两口径倍率差近一倍，多场可分。更新 `STAT-HALF-EVIDENCE.md` §4 该行原「未知」 |
| C-06 | 积蓄脚力（存脚）力量转换：基础力量与原始力量两项各折半后相加，>1200 部分近 1:1（引擎 power_mech 同口径） | `STAT-HALF-EVIDENCE.md` §4 | 理论口径（RACE-MECHANICS-ZH.md:1316，转引），公式本体不在客户端，未独立证实 |
| C-07 | 技能发动率智力用基础智力 BaseWiz（折半后×干劲），引擎 base_wiz 随折半；发动率 p = max(20, 100 − 9000/基础智力)%（智力 1200→92.5%，1600→94.4%） | `STAT-HALF-EVIDENCE.md` §4；`FOUR-KEYS-DISCRIMINATION-PREP.md` §1.3 | 理论 + 引擎口径（RACE-MECHANICS-ZH.md:193-195，转引），未单独对账；发动率公式记为 paramdefine 实物（`engine/params.py` L104–105），本台账未复读 |
| C-08 | 前列突围现行推断实现 D5m/L0.15 道宽可用，中段区间内结论不敏感 | `MISSING-SYNTHETIC.md` §2 A2、§3、§4 C2 | 合成网格（2100 episode）：现行推断覆盖 8.6%，与近邻组 D2.5/L0.0556（2.1%）分歧仅 6.4%、与 D7.5/L0.15（12.9%）分歧 4.3%；宽松端 D10/L0.416（48.6%）与现行分歧 40.0%。端点数值取 paramdefine 邻近参数组，仅作区间候选。真实语义未实证（`MISSING-SKILLS-ZH.md` §二「在用但没实证」） |
| C-09 | 全力冲刺现行绑定为 extra（全开）状态，opt-in 默认关 | `MISSING-SYNTHETIC.md` §0、§2 A3 | 与 Hachimi 译文「达到最高速度」存在张力；网格上状态轴与速度轴分歧恒 50%（独立取值所致），只定位判别区。若真实语义是最高速度状态该分支是序盘加速技，若是全开状态是终盘技，构筑结论方向相反——合成线四键中假设轴影响最大，判别优先级高于其 2 项体量 |
| C-10 | `is_behind_in` 语义方向：后方对手比自身更靠内栏（B 级收窄）；16 项全与 `change_order_onetime<0` 同分支，描述全为「外から追い抜いて」，Hachimi 译文同向 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §2.1；`MISSING-SKILLS-ZH.md` §一 | 翻译只收窄语义方向，不给阈值/判定对象/时序。禁用镜头参数 `BehindPosCheck*`（12.5/50/0.15，与本键无关，已证排除）。对象/阈值/窗口/持续帧数全未知（U-06） |
| C-11 | 外道判别敏感性排序：对象轴比阈值轴更敏感 | `MISSING-SYNTHETIC.md` §2 A1 | 合成网格（912 episode，均匀设计量）：any_behind/符号/∞ 覆盖 86.2%、behind1/符号/∞ 40.8%、两者分歧 45.4%；overtaken 符号版与 δ0.1/W5 分歧 28.1%。这是采集设计依据（优先制造「被超越马在内侧、但名次后一名是另一匹外侧马」episode），不是阈值证据。只采典型外道超越正例分不开任何一对假设 |
| C-12 | popularity 键 `-1` = 任意（不限 ability_type）；viewer 指向「玩家角色」 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §3.1、§5.1 | 均获翻译支持，未经真实包验证；锁存/瞬时、advantage 限定、选马规则全未知（U-07、U-08） |
| C-13 | `activate_count_param_skill` 的 param 划分两口径（skill_category=0 与 ability_type 1..5）高度重合但不等同；计数口径候选为所持数/开赛生效数/发动次数（合成线记为 owned_green/owned_passive/activated_green_log） | `FOUR-KEYS-DISCRIMINATION-PREP.md` §4.1；`MISSING-SYNTHETIC.md` §2 A4 | 合成网格（363 episode）：owned_green 与 activated_green_log 覆盖同为 36.4% 但分歧 46.3%，owned_passive 54.5%。判别构筑干净：带 ≥7 绿但中盘前绿技未发动过的马、5 绿+3 其他被动的马，两场定向构筑即可判别 |
| C-14 | 三机制（积蓄脚力/全开冲刺/冲刺前取位）公式为 C 级近似，维持 opt-in 默认关；half_mech 胜者偏快 −0.33s 与机制误差未分离；half_mech_wizraw −0.57s | `MODEL-ITERATION-THIRD.md` §1、§2 | 单场构成 20 seed：half_mech 胜者 109.925±0.305s、HP 冲线均值 327.6（真实 348.1）、recall 0.889；half_mech_wizraw 109.677±0.324s、HP 315.8、recall 0.889。翻默认待多场样本，不单场调参 |
| C-15 | 523 第二层计数：effect_consistent 290、no_evidence_candidate_ineffective 136、not_assessable 54、insufficient_magnitude_candidate 23、partial 19、partial_or_insufficient_candidate 1（合计 523） | `SKILL-THREE-LAYER-FIRST.md` 计数 | 判定线为该报告任意但固定的阈值（速度类 ratio≥0.5 一致等），不是游戏公式；ratio 不是效果实现率（目标速度类实际 dv 还取决于与目标速度的差、弯道/阶段/堵车 cap）。多数「一致」只是与效果方向相容的相关，不是因果证明。partial 19 条全部为回耐子效果一致 + 速度子效果无证据/量不足，不等于整技无效；not_assessable 54 条（绿/常时 41、出闸 8、lane 5）不等于无效 |
| C-16 | 523 第三层收益观测：observed_held 158、observed_loss 157、observed_gain 103、not_assessable_no_pos 56、not_assessable_pre_race 49（合计 523），全部后缀 not_causal | `SKILL-THREE-LAYER-FIRST.md` 计数 | 无反事实（同构成去单技重跑不存在），名次/相对位移只报观测变化；名次为 pos 已知 8 马子集内名次。效果一致与观测收益并不对齐（如 effect_consistent 中 observed_loss 99 条多于 observed_gain 59 条），不得用第三层反推技能强弱 |
| C-17 | 采集错开 + 文件分拆的执行口径：同场多目标按序盘/中盘/终盘错开触发、红马 ≤2、受体跑法唯一、留对照马；停止规则按事件数（每子类 ≥8 条低并发事件、扣耐 ≥5），未发动场次也发；与混距离 10 把 + 未知键 10 把 + 红 12 把合并执行、错开后实际把数更少 | `SYNTHETIC-SKILL-SEPARATION.md` §一、§二 | 这是已定案的采集/保存流程（用户 2026-12-24 澄清口径），不是游戏机制证据。解码端分拆优先于 so 端分拆（原始证据/脱敏/迭代/手机负担四项对比，§四）；so 只管完整落盘原始包 + hud |

## 3. 未知

「未知」= 现有 8 份材料无据或明确记为未定。不猜阈值、不拟合点值；
解锁门槛见 §4。

| 编号 | 未知项 | 证据来源 | 现状/判别路径 |
|---|---|---|---|
| U-01 | 智力突破、耐力胜负两入参的精确合成：队伍加成是否计入、赛道类型加成 addStamina/addWiz 是否计入、钳制是否作用于入参、智力档位对齐方式（超出量 125→141 档的查表规则）、耐力 sqrt 式系数乘入位置与随机表合成顺序 | `WIZ-STAMINA-HALF-INPUT.md` §5；`MODEL-ITERATION-THIRD.md` §4 | 本体在服务端（E-08），本地无从实读。定标靠多场效果量反推：耐力用终盘目标速度/用时差反推增益（两口径差约 36%），智力用固有/进化/金技能实际效果量或多场同构成 A/B（面板 1800 两口径倍率差近一倍）。定标前两项保留开关、标注候选 |
| U-02 | `AdjustByMotivation` 钳制上下限字面值（伪影吞）；`AdjustRawStatus` 在服务端的调用形态；服务端比赛判定与客户端 RaceParameter 是否同公式的直接证据 | `STAT-HALF-EVIDENCE.md` §1、§5 | 服务端同公式目前为推断（客户端是回放/展示侧，HP 对账证明服务端结果与此式一致）；722 全树 grep `AdjustRawStatus` 只有定义本身、客户端无调用者 |
| U-03 | 三机制翻默认、wizraw 定案、逃收益偏高、技能时刻 ≤2s 占比约 0.29 的成因 | `MODEL-ITERATION-THIRD.md` §2、§6 | 待多场样本（10 把混距离 + 未知键定向 + 红技能定向），不单场调参。穷举单格/优化器仍旧口径、未重录 |
| U-04 | 引擎 `change_order_onetime` 符号方向：现符号 prev−current（<0=刚被超越）与字典说法（<0=刚超越）相反（涉及 138 项） | `MISSING-SYNTHETIC.md` §4 C1 | 已知未决项，直接决定外道技能发动方向，须先于 is_behind 阈值定案；合成线未翻符号（影响面远超本组）。合成 episode 中两读法各有 1/5 seed 发动但触发点不同（1854m vs 1818m）；判别靠真实包发动帧名次变化方向 |
| U-05 | 引擎 lane 塌缩：无外道保持时最终弯 lane 普遍塌缩到 0（target lane 每 tick 回内 0.02m 的物理桩），外道几何在引擎内近乎不存在 | `MISSING-SYNTHETIC.md` §4 C1 | 引擎合成 episode 只能做方向/自洽判别，阈值判别靠 A 网格设计 + 真实包。此为引擎桩的已知局限，不是游戏事实 |
| U-06 | `is_behind_in` 判定对象（刚被超越者/名次后一名/窗口内任意后方马/最近后方马）、横向差是纯符号还是有阈值 δ、纵向窗口 G、持续帧数/时长、是否独立于超越事件、绝对位置读法 H_abs | `FOUR-KEYS-DISCRIMINATION-PREP.md` §2；`MISSING-SYNTHETIC.md` §5 | 真阻塞组 P0。设计：eligible episode ≥30（发动 ≥12、未发动 ≥12、lot 折算后有效负例 ≥8），δ 只报区间界，禁用镜头参数；需 HUD 10Hz 补帧（最终弯在稀疏帧段）。未解锁维持恒 False，不猜阈值。判别主力为 B 组条件型（发动时刻即条件成立时刻），A 组前置型只做事后一致性验证 |
| U-07 | popularity 键：事件是锁存（曾发动）还是瞬时（发动那一帧/短窗口）还是持续窗口、advantage 限定有无、自身为第一人气时是否自触发、并列第一人气的定义 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §3 | 真阻塞组 P1，约 10 场判别格（a 中盘发动最终弯无技能 / b 有最终弯技能 / c 只发动非优势类 / d 技能极少）。advantage 类口径暂按 {9,22,27,31} 登记为候选、不预设为真 |
| U-08 | viewer 键选马规则：自身 / chara_id=1002 的马 / 同 viewer 队友马 / 玩家主马，现有单例不可区分；且 300101 持有者与 chara 1002 能否同时出现在可采集构成中（可得性门） | `FOUR-KEYS-DISCRIMINATION-PREP.md` §5 | 真阻塞组 P3，先过可得性门，不可得则直接停在恒 False、不排采集配额。阈值 800–850m 本身是 master 原值、无单位疑问。判别需探针输出匿名 viewer 分组哈希（同文件内可 join、不可逆），不能用原始 ID 入仓 |
| U-09 | `is_run_at_full_speed` 真实语义：全开状态（extra）还是达到最高速度（vel 比值阈值） | `MISSING-SYNTHETIC.md` §2 A3、§3、§5 | 合成线判别优先级第 1（影响最大）：带 112102111/112102211 的马跑短/英，一场发动帧位置（序盘达速段 vs 终盘全开段）即可分开 vel 读法与 extra 读法。判别样本是「已达冲刺速但未进全开」或「全开中速度跌破阈值」的帧 |
| U-10 | `behind_near_lane_time_set1` 真实 D/L 阈值，尤其宽松端读法（set1 译文丢「近距离」）是否成立；计时对象 | `MISSING-SYNTHETIC.md` §2 A2、§5 | 中段区间已不敏感、不必精测；判别采集瞄准 gap 5–10m 或 lane_diff 0.15–0.416 道宽持续 ≥1s 的贴身 episode |
| U-11 | `activate_count_param_skill` 计数口径与 param 划分标准、分支优先级（分支2 是否优先于分支1） | `FOUR-KEYS-DISCRIMINATION-PREP.md` §4；`MISSING-SYNTHETIC.md` §5 | 真阻塞组 P2（对照最干净）：分支2 发动即证明 phase_random 窗口已到达且 lot 已通过；优先级由「计数远超阈值（如所持 9）时分支1 是否稳定先发」一格同时判别。因有兜底分支，本键维持阻塞的实际损失最小 |
| U-12 | 523 速度类单技因果归因：no_evidence 136 条中「无效发动」与「效果无效」分不开（合并候选）；分段有效只给了 phase 分层计数，单技分段收益不可得；收益层无反事实 | `SKILL-THREE-LAYER-FIRST.md` 结论 3、4、局限 | 单场 9 马、每马 36–70 条技能、并发混杂是主限制；1.0656s 关键帧下 0.15m/s 级目标速度效果与阶段加减速同量级。升格需多场同技能低并发样本聚合，或引擎同构成 inert 消融对账。帧尾 f32、事件 payload +26..50 未知字段未用不命名 |
| U-13 | 红技能效果量（受体速度/耐力曲线掉多少）：60 个红技能首包只发动 3 条（red_other_target 3 条：consistent 2、no_evidence 1，置信 A/C/C 各一） | `MISSING-SKILLS-ZH.md` §五；`SKILL-THREE-LAYER-FIRST.md` 候选例子 | 定向挑带红技能的马跑 12 把（与 C-17 错开配表合并执行）；红技能单独带受体对照分拆，受体字段语义未定、明示 unknown 不猜 |
| U-14 | 判别采集的测量补齐：HUD 10Hz 补帧（首包未回传）、末位马 pos 缺失的补法、帧 pos 与事件 startDistance 坐标偏差的对齐、lane raw /1000=m 换算的实证 | `FOUR-KEYS-DISCRIMINATION-PREP.md` §1.2 | 后续采集必须 race.json + hud.jsonl 一并发；特征量报告为区间而非点值（±1 帧 / ±0.5s 敏感性窗口）；持有者或关键对照马若是末位，scenario 通道缺 pos，须靠 HUD 补或该场降级 |

## 4. 解锁与引用纪律（汇总自各材料）

- **4 键解锁门槛**（任一键从恒 False 改默认实现须同时满足，
  `FOUR-KEYS-DISCRIMINATION-PREP.md` §1.3）：① 候选假设中恰有一个与
  全部 episode 相容、其余被排除；② 确认批（未参与拟合的新场次）逐
  episode 预测无一例矛盾（lot=1 未发动按 p_lot 折算后仍相容）；
  ③ 阈值给区间界而非点估计。未满足维持恒 False + stub_hits，
  至多做默认关 opt-in 假设版并标注。合成线口径相同
  （`MISSING-SYNTHETIC.md` §5：假设集恰一可行 + 确认批无矛盾 +
  阈值给区间界）。
- **分析单位是 eligible episode 不是场**：窗口内除待判键外所有已知
  条件项均为真才计入；正例只给支持界、负例才给排除界；全部场次入账、
  不许事后挑场；假设空间预注册，发现批与确认批分开
  （`FOUR-KEYS-DISCRIMINATION-PREP.md` §1.3）。
- **合成不解锁任何默认实现**：合成 episode 的阈值/对象/计数口径是假设轴，
  只量敏感性与指采集几何，合成不冒充真实阈值（`MISSING-SYNTHETIC.md`
  口径横幅；`SYNTHETIC-SKILL-SEPARATION.md` §五）。
- **数字引用**：矩阵 45.0%（新）/42.1%（旧）、合成 Δ/覆盖率、消融秒数
  均为模型内相对量，非真实胜率/发动率，引用时必须带口径；
  523 引用时必须带层与置信（能发动 523/523 已证实，效果层 A 档仅 18 条，
  收益层非因果）。
- **采集配额顺序**（真阻塞组，`FOUR-KEYS-DISCRIMINATION-PREP.md` §6）：
  is_behind_in（试点 5 场、预期约 10–20 场）→ popularity（判别格凑齐
  约 10 场）→ activate_count_param（约 8–12 场）→ remain_distance_viewer
  （先过可得性门，可得时约 5–8 场）；合成线敏感性排序
  （`MISSING-SYNTHETIC.md` §5）：全力语义 → 绿计数口径 →
  外道对象+符号 → 前列宽松端。两套排序分属两组键，执行时按
  C-17 错开配表合并共采，不互相替代。
