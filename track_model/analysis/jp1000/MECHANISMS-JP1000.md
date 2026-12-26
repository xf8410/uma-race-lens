# 1000 场日服真实练习赛：机制与术语逆向报告

样本：`uma-race-data/jp-practice-1000-20261225`，客户端 742 / 2.51.1，1000 场、9000 匹、32 个赛道配置。本文回答“这些事件分别对应游戏里的什么机制”，并把官方证据、真实数据观察和尚未恢复的计算公式分开。

配套文件：

- `../replay/SCHEMA-REAL-V5.md`：逐字节格式、结果字段、事件参数。
- `summary.json`：全量聚合与校验结果。
- `races.jsonl`：1000 行去标识化逐场摘要。
- `course-manifest.json`：32 个赛道的 master 明文配置。
- `mechanics-help.json`：11 条官方日文机制说明原文。
- `skill-activation.csv`：1821 个技能的持有、发动和失败尝试统计。

## 1. 最重要的结论

1. **出迟不是焦躁。** `BadStart` 看出闸延迟；`Temptation` 才是掛かり/焦躁。二者在 9000 匹马中完全分开。
2. **追比不是泛指中盘竞争。** `CompeteFight` 的官方条件是最终直线、附近有势均力敌的马娘，提高速度和加速力，根性影响增幅。中盘另有 `CompeteTop`、`CompeteBeforeSpurt`、`SecureLead` 等位置竞争。
3. **“耐力胜负”最接近 `StaminaLimitBreakBuff`。** 官方条件是耐力超过 1200、赛程超过 2100m，并在最终冲刺满足条件时提速。1000 场中只在 363 场至少 2200m 的比赛出现，短于或等于 2100m 的比赛没有该事件。
4. **“全力全开”对应 `RunAtFullSpeed`，官方名称是全開スパート。** 条件是速度属性超过 2000，在最终冲刺满足条件时提高最高速度；不是焦躁。
5. **智力不是到 1600 才第一次增幅。** 静态表从 1001 起有多档系数，1601 只是其中一档。
6. **PM 放缓对应 `PositionKeepPaseDown`。** 它是位置保持控制器的一条分支，有独立目标速度和车道参数，但回放没有直接保存“PM 模式”字段。
7. **没有证据支持“过了某个固定距离就禁止超车”。** 真实轨迹在 95%–100% 赛程仍有 1303 次位置符号交换。拥挤可以由车道、位置保持与阻挡共同形成，不能归结为一个统一禁令距离。
8. **Base64 + gzip 不是加密。** 本批 `race_scenario` 在解码这两层后就是明文 v5 二进制；上传的 master 也是明文 SQLite。这里没有证据支持再套一层 AES。

## 2. 证据等级

| 证据 | 能证明什么 | 不能单独证明什么 |
|---|---|---|
| 719 IL2CPP metadata 与真实方法体 | 类名、枚举、序列化字段、客户端读取方式 | 服务端全部数值算法 |
| 742 / 2.51.1 的 1000 场原始包 | 真实比赛结果、帧、事件、参数和统计分布 | 未记录的服务端内部随机过程 |
| 上传 `master.mdb` | 赛道静态表、技能文本、机制帮助文本 | 与 719/742 精确同版；服务端公式 |
| CDN `race-paramdefine.json` | 官方静态参数与阈值表 | 当前服务端是否原样使用每一行配置 |
| `uma-race-jp-sim` 校准分支 | 可用于复现/近似的模拟器实现 | 官方公式本身 |

社区校准公式没有被混入官方结论。

## 3. 全部比赛事件对照

事件枚举来自 `StandaloneSimulator.SimulateEventType`。官方说明对应上传 master 的 `text_data category=450`，其索引与事件编号一一对应。

| ID | 官方枚举 / 中文对应 | 官方机制说明摘要 | 事件数 | 出现场数 |
|---:|---|---|---:|---:|
| 0 | Score | 枚举存在；本批未出现 | 0 | 0 |
| 1 | ChallengeMatchPoint | 枚举存在；本批未出现 | 0 | 0 |
| 2 | NOUSE_2 | 明确为未使用项 | 0 | 0 |
| 3 | Skill / 技能 | 技能发动记录；九参数格式见 Schema | 409045 | 1000 |
| 4 | CompeteTop / 逃马位置争夺 | 序盘至中盘，附近逃马消耗耐力提速；根性提高增幅和持续时间 | 1241 | 567 |
| 5 | CompeteFight / 追比 | 最终直线附近存在势均力敌者时提高速度和加速力；根性提高增幅 | 2380 | 722 |
| 6 | ReleaseConservePower / 蓄力释放 | 力量超过 1200 后，按此前积蓄脚力的时间提高最终冲刺加速力；焦躁或位置争夺时不能继续积蓄 | 8637 | 1000 |
| 7 | StaminaLimitBreakBuff / 耐力限界突破 | 耐力超过 1200、赛程超过 2100m，最终冲刺满足条件时提速；耐力越高增幅越大 | 3087 | 363 |
| 8 | CompeteBeforeSpurt / 中盘取位竞争 | 中盘远离领头或附近有马时消耗耐力提速；力量、根性影响增幅，根性、智力影响发动率 | 31924 | 1000 |
| 9 | StaminaKeep / 耐力保留 | 中盘预计最终冲刺耐力不足时停止位置调整；智力影响发动率和精度 | 2002 | 483 |
| 10 | SecureLead / 中盘确保领先 | 中盘与后方跑法集团的距离未拉开时消耗耐力提速；根性影响增幅，智力影响发动率 | 19713 | 998 |
| 11 | Performance / 演出状态 | 不在 category 450 帮助表；参数为马娘、performanceCount、SimulateEventStatus | 263 | 10 |
| 12 | RunAtFullSpeed / 全開スパート | 速度超过 2000，最终冲刺满足条件时提高最高速度；力量与“伸びを見せる”类效果影响释放的速度增幅 | 8028 | 999 |
| 13 | LastSpurt / 最终冲刺 | 终盘以后消耗耐力提高最高速度；速度、根性影响增幅；耐力不足会延迟或减弱 | 8942 | 1000 |
| 14 | Temptation / 掛かり、焦躁 | 序盘至中盘不按自身跑法保持位置，消耗耐力提速；智力越高发动率越低 | 815 | 570 |
| 15 | BadStart / 出遅れ、出迟 | 起跑至开始跑动的时间超过阈值时判定；部分技能可缩短该时间 | 1548 | 812 |

注意：事件数不是独立马娘数，也不是成功率。一个马娘可有多条事件；事件存在也不自动给出内部伤害、速度或随机数公式。

### 3.1 追比早段记录不是异常

少于 100m 的 275 条 `CompeteFight` 全部来自 33 场 `course_set=10301`，即新潟 1000m 直道，`turn=StraightLeft`。该赛道整场是直线路段，能很早满足“最终直线”条件。机制判断必须结合赛道几何，不能只用“赛程百分比太早”排除。

### 3.2 Performance 的小样本边界

263 条 Performance 只出现在 10 场。第三参数分布为 `None=61`、`ValueMax=192`、`ValueMaxFirst=10`。枚举和参数已确认，但样本不足以泛化更多演出规则。

## 4. 用户点名机制逐项核验

### 4.1 出迟与焦躁

`BadStart` 与出闸延迟呈干净分界：

| 分组 | 数量 | 最小延迟 | 最大延迟 |
|---|---:|---:|---:|
| 有 BadStart | 1548 | 0.080019s | 0.1s |
| 无 BadStart | 7452 | 0.000002s | 0.079945s |

本批经验边界约为 **0.08 秒**，静态 `startDelayMax=0.1`。这是一份样本的可复核边界，不把浮点边界直接提升为所有版本的精确服务器比较式。

焦躁事件与逐帧状态完全对应：815 匹有事件且出现非零焦躁模式，8185 匹无事件且无非零模式，没有互相缺失。模式计数为：

| 模式 | 含义 | 逐马帧状态数 |
|---|---|---:|
| 0 | Null | 1367683 |
| 1 | PositionSashi | 18 |
| 2 | PositionSenko | 290 |
| 3 | PositionNige | 2614 |
| 4 | Boost | 1094 |

因此“起跑慢就是焦躁”是错误术语合并。

### 4.2 力量、耐力与速度阈值

对事件持有者原始输入面板做交叉检查：

| 事件 | 检查 | 通过 / 总数 |
|---|---|---:|
| RunAtFullSpeed | 原始 speed > 2000 | 8028 / 8028 |
| ReleaseConservePower | 原始 power > 1200 | 8624 / 8637 |
| StaminaLimitBreakBuff | 原始 stamina > 1200 且距离 > 2100m | 3061 / 3087 |

后两类少量原始面板未过线的记录不是立即推翻官方文本的反例：官方条件可能使用技能、适性等修正后的属性。比如一匹原始耐力 1150 的马同时持有“非根幹距離◎”和“盛岡レース場◎”，修正后可以跨过 1200。当前数据没有完整恢复每匹马的修正后面板，所以报告保留这个边界。

### 4.3 智力 1600 与分档增幅

`WizLimitBreakBuff.WizCoefArray.Array` 是 `{WizThreshold, Multiply}` 的多档表：

| WizThreshold | Multiply |
|---:|---:|
| 1001 | 1.02 |
| 1101 | 1.03 |
| 1201 | 1.04 |
| 1301 | 1.05 |
| 1401 | 1.06 |
| 1501 | 1.07 |
| 1601 | 1.08 |
| 1701 | 1.09 |
| 1801 | 1.10 |
| 1901 | 1.11 |
| 9999 | 1.12 |

因此“智力达到 1600 以后才有增幅”不准确，1601 只是 1.08 这一档。`HorseWizLimitBreakBuffCalculatorNull.GetValue()` 返回 0 是回放 Null 计算器，不是官方服务器公式；完整增益应用位置和适用边界仍需真实方法体或专门对照样本。

结果块的 `guts_order` / `wiz_order` 不能用裸属性降序替代：裸面板基线分别只匹配 3434/9000、2269/9000。后续已用 722 ARM64 恢复完整比较器和修正链，并加入真实被动技能事件，两项均达到 **9000/9000、1000/1000 场一致**；详见 [722 排序恢复报告](../order722/REPORT.md)。

### 4.4 PM 放缓

客户端沿用 `Pase` 拼写。相关静态参数为：

| 参数 | 值 | 含义边界 |
|---|---:|---|
| `PositionKeepPaseDownBaseTargetSpeedMultiply` | 0.915 | 普通 PM 放缓目标速度倍率 |
| `PositionKeepPaseDownBaseTargetSpeedMultiplyPhaseMiddle` | 0.945 | 中盘阶段目标速度倍率 |
| `DeclRatePositionKeepPaseDown` | 0.5 | PM 放缓减速度系数 |
| `PositionKeepPaseDownTargetLane` | 0.18 | 放缓分支目标车道 |
| `PositionKeepCheckIntervalSec` | 2 | 位置保持检查间隔 |
| `PositionKeepCoolDownSec` | 1 | 位置保持冷却 |
| `PositionKeepStartSection` / `EndSection` | 1 / 10 | 主检查区间配置 |

不同跑法还有不同的前后距离窗口，不能简化成“所有跑法统一掉速 8.5%”。回放没有直接的 PM 模式字段，所以只能从车道、速度、阶段与附近马关系做间接识别；每次速度下降都不能直接标为 PM。

### 4.5 阻挡、拥挤与“末段禁止超车”

`BlockFrontHorseIndex` 是真实逐帧字段：-1 为无，0–8 为前方马娘索引。静态参数：

| 参数 | 值 |
|---|---:|
| `FrontBlockDistanceGap` | 2 |
| `FrontBlockLaneGap` | 约 1/24 |
| `SideBlockDistanceGap` | 1.05 |
| `SideBlockLaneGap` | 约 1/9 |
| `FrontBlockMaxSpeedRateMin` / `Max` | 0.988 / 1.0 |

1371699 条逐马状态中，16572 条有前方阻挡，占约 **1.208%**。

对每匹马的相邻关键帧做“前后位置符号变化”检测：冲线前合计 49641 次，95%–100% 赛程仍有 1303 次。该指标只是轨迹交换，不是官方超车事件数；冲线后的视觉位置变化也不能改写锁定名次。

`overTakeDistPerSpeed=15`、普通超车冷却 1.5 秒、连续超车冷却 6 秒都是超车控制参数，**不是“15m 后禁止超车”**。当前真实数据不支持统一的末段禁令距离。拥挤更可能由局部阻挡、车道选择和位置保持组合产生；若要为模拟器近似实现，必须单独标为近似规则。

## 5. 技能事件与失败记录

技能事件的九参数已经逐项命名，详见 Schema。持续时间整数单位为 1/10000 秒，-1 是持续生效标记。目标整数常见 1、2、4……256，最大 511，与九马位图吻合；位到马娘的映射仍标为派生解释。

1821 个技能的统计在 `skill-activation.csv`：

- `held`：输入中持有该技能的马娘记录数；
- `fired_events`：成功发动事件数；
- `fired_horses`：有发动事件的马娘记录数；
- `no_activate_Condition` / `Random` / `RaceSpRule`：尝试级未成功原因计数。

全量 `no_activate` 为 Condition 192311、Random 33716、RaceSpRule 0。所有“持有且从未发动”的技能都有记录，但另有 639 条记录对应同一技能后来也成功发动。因此不能直接拿 `no_activate / 持有` 当最终技能失败率。

## 6. 赛道明文与加密边界

32 个样本赛道的明文来自 `race_course_set`，并关联 `race_track`、`race`、`race_instance`、`race_course_set_status`。`course_set_status_id` 是单行关联键，不是状态表里的 `course_set_id`。

枚举经 719 `RaceUtil` 方法签名确认：

- ground：1 Turf，2 Dirt；
- turn / Rotation：1 Right，2 Left，3 StraightRight，4 StraightLeft；
- inout / CourseAround：1 None，2 Inner，3 Outer，4 OuterToInner。

场地名使用 `text_data category=456 AND index=race_track.id`，不能误用 `race_track.area` 当文本索引。完整原始整数、名称和状态关联见 `course-manifest.json`。

这层没有 `race_track_data` 表，也不包含 3D AssetBundle 的逐资源几何。3D 赛道资源、CDN 外层加密与本次 master/回放明文解析是不同工作层，不能混称。

## 7. 仍未闭环的项目

- 服务端内部随机数、速度/加速/耐力完整公式不是回放自带内容；本报告没有把社区校准公式冒充官方实现。
- 被动技能实际发动结果已可用于 Guts/Wiz 排序对账，但服务端技能修正实现本体与随机抽选 PRNG 仍未恢复。
- 智力分档表已确认，但完整服务器应用公式与回放识别方式未闭环。
- PM 没有直接模式字段，只能做有约束的轨迹推断。
- 位置符号交换不是官方超车事件，尚未恢复服务器内部每次超车决策。
- 3D 赛道 AssetBundle 几何及其与 742 的精确版本关系不在本批完成范围。
- `DefeatType` 的枚举和原始结果已保留；它是结果原因分类，不应被当作完整因果证明。

## 8. 复现

```bash
python3 track_model/replay/test_decoder.py
python3 track_model/replay/decoder.py --self-test
python3 track_model/replay/analyze_jp1000.py \
  --data-dir /path/to/uma-race-data/jp-practice-1000-20261225 \
  --master /path/to/master.mdb \
  --output-dir track_model/analysis/jp1000
```

`--self-test` 使用未入仓的隐私敏感故事样本；干净检出会明确显示 SKIP。`test_decoder.py` 的合成测试不依赖真实账号数据，1000 场原始包则作为独立集成样本，不复制进工具仓。
