# 722 GutsOrder / WizOrder 公式恢复与 1000 场真实回放闭环

日期：2026-12-26

## 结论

在日服练习赛 1000 场、9000 匹马的样本上，最终模型得到：

- **GutsOrder：9000/9000 逐马一致，1000/1000 场整场一致。**
- **WizOrder：9000/9000 逐马一致，1000/1000 场整场一致。**
- 最终模型残差为 0。

这条链路包含：1200 以上属性压缩、干劲、Wiz 的跑法适性、实际发动的 Guts/Wiz/AllStatus 被动技能、数值上下限，以及官方比较器。

边界：静态主样本是 **722 / 2.34.0**，真实回放来自 **742 / 2.51.1**。因此这是跨版本、样本域内的完全对账，不声称所有客户端版本完全相同。模型直接消费回放中的实际被动技能发动结果，**没有恢复或冒充服务端随机数**。本报告也不代表整场比赛的全部服务端公式已经恢复。

## 1. 输入与代码证据

### 722 二进制

- SO SHA-256：`beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271`
- metadata SHA-256：`acebfd0b61b1a560b5f81ea38a4e27e52aa5f8f4ce9a4cc4fb30f30caa4097a66b`

| 方法 | 722 RVA | 证据 |
|---|---:|---|
| `HorseParameterOrderCalculator.ApplyOrder` 比较器 | `0x74a902c` | 降序、epsilon 与 HorseIndex |
| `RaceUtilMath.Approximately` | `0x848e70c` | `abs(a-b)<1e-6f` |
| `HorseRaceInfo.get_Guts` | `0x8cd96b0` | 技能修正与 `[1,2000]` |
| `HorseRaceInfo.get_Wiz` | `0x8cd98a8` | 技能修正与 `[1,2000]` |
| `SkillModifierReceiver.ApplyModifier` | `0x8e38f6c` | Guts=3、Wiz=4 修正入口 |

`Approximately` 的实读 float 为 `9.999999974752427e-07`，bits `0x358637bd`。

### 真实数据与 master

- 回放：1000 份日服练习赛包，742 / 2.51.1；1000/1000 严格解码。
- 上传 master SHA-256：`5025d7cf8a448d6edfdc54ece62e472e5d249c36c4373252a830a2619e82b47d`
- master 的精确客户端版本身份仍未建立；本轮只把它作为静态表快照，并用真实结果验证所用条目。
- 所有 9000 匹马 `team_rank=0`，练习赛不进入 Single/ScenarioTeamRace 的团队属性加分分支。

## 2. 排序前属性公式

### 2.1 1200 以上部分减半

对原始属性 \(r\)：

\[
A(r)=
\begin{cases}
r, & r\leq1200\\
1200+(r-1200)\times0.5, & r>1200
\end{cases}
\]

### 2.2 干劲系数

master `race_motivation_rate`：

| motivation | 术语 | 系数 |
|---:|---|---:|
| 1 | 絶不調 | 0.96 |
| 2 | 不調 | 0.98 |
| 3 | 普通 | 1.00 |
| 4 | 好調 | 1.02 |
| 5 | 絶好調 | 1.04 |

基础属性为：

\[
B_s=clamp(A(r_s)\times m,1,2000)
\]

### 2.3 Wiz 额外乘跑法适性

Guts 不乘该系数。Wiz 在 `HorseRaceInfo.InitBaseStatusAdjust` 中额外乘当前跑法的适性系数：

\[
B'_{wiz}=clamp(B_{wiz}\times p_{runningStyle},1,2000)
\]

master `race_proper_runningstyle_rate`：

| 适性 ID | 常见评级 | 系数 |
|---:|---|---:|
| 1 | G | 0.10 |
| 2 | F | 0.20 |
| 3 | E | 0.40 |
| 4 | D | 0.60 |
| 5 | C | 0.75 |
| 6 | B | 0.85 |
| 7 | A | 1.00 |
| 8 | S | 1.10 |

当前跑法由 `running_style` 决定，再读取对应的 `proper_running_style_nige/senko/sashi/oikomi`，不是任选一项适性。

### 2.4 被动技能

最终用于比较的值：

\[
V_{guts}=clamp(B_{guts}+P_{guts},1,2000)
\]

\[
V_{wiz}=clamp(B'_{wiz}+P_{wiz},1,2000)
\]

其中被动加成在干劲和 Wiz 跑法适性之后相加，不再乘干劲或跑法适性。

本批样本中的被动技能均为 1 级；`skill_level_value` 对 Guts/Wiz 的 1 级系数均为 10000，即 1.0。所有相关技能均为自身目标、Direct 数值用法。

被动加成直接由真实回放决定：

1. 取 `time_sec=0` 的技能发动事件。
2. `skill_detail_index=0/1/2` 对应 master 第 1/2/3 效果组。
3. `float_ability_time=-1` 为持续被动。
4. `float_ability_value/10000` 得到属性数值，例如 400000 → +40、600000 → +60。
5. `SkillAbilityType.Guts=4` 加 Guts，`Wiz=5` 加 Wiz，`AllStatus=32` 同时加五项属性，因此必须同时计入 Guts 和 Wiz。

最后漏掉的正是 `AllStatus=32`。例如 `盛運のドラムロール` 的全属性 +60 不属于单独的 4/5 类型；补入后两项残差同时归零。

这种处理也覆盖随机抽选型被动：使用真实事件中的实际发动结果，而不是重新猜测 `random_lot_shared` 或服务端 PRNG。

## 3. 官方比较器

对修正后的 float 属性降序排列。若：

\[
|a-b|<10^{-6}
\]

则按 `HorseIndex` 升序。随后将 0…8 写回 `GutsOrder/WizOrder`，并列马不共享序号。

原生比较器在 `a>b` 时返回 -1，否则返回 1；近似相等分支返回 HorseIndex 差值。

## 4. 1000 场分层对账

| 模型 | Guts 逐马匹配 | Guts 整场匹配 | Wiz 逐马匹配 | Wiz 整场匹配 |
|---|---:|---:|---:|---:|
| 裸面板 | 3434/9000 | 49/1000 | 2269/9000 | 4/1000 |
| +1200 压缩、干劲、上下限 | 6400/9000 | 333/1000 | 2929/9000 | 28/1000 |
| +Wiz 跑法适性 | 6400/9000 | 333/1000 | 5154/9000 | 134/1000 |
| +实际发动的 4/5/32 被动 | **9000/9000** | **1000/1000** | **9000/9000** | **1000/1000** |

最终模型中，1980 匹马有 Guts 被动修正，3382 匹马有 Wiz 被动修正。最终 `mismatch_actual_minus_expected` 两项均为空。

这条分层表说明：旧分析用裸属性排序得到低匹配率，并不能否定官方比较器；真正缺失的是比较器之前的修正链。

## 5. 产物、测试与复现

- `replay/analyze_order722.py`：分层验证器，输出不含账号标识的统计与诊断。
- `replay/test_analyze_order722.py`：5 项公式测试全部通过。
- `analysis/order722/order722-summary.json`：完整机器可读统计。

回放目录的 18 项测试通过，9 项因私有原始样本未入仓而按设计跳过；赛道导出器另有 6 项测试全部通过。

```bash
python3 track_model/replay/analyze_order722.py \
  --data-dir /path/to/jp-practice-1000-20261225 \
  --master /path/to/master.mdb \
  --output-dir track_model/analysis/order722

python3 -m unittest discover -s track_model/replay -p 'test*.py' -v
```

## 6. 尚未恢复或未覆盖

1. `ISkillParamModifier` 在 722 全量类型清单中只有接口，没有实现类；服务端实现本体仍未取得。
2. 服务端 PRNG 与随机被动抽选过程未恢复；本模型使用回放给出的实际发动结果。
3. 当前全量验证只覆盖日服练习赛、本批技能等级与事件类型。团队赛加分、解除属性上限、非 1 级被动、其他比赛模式及后续版本需要各自复验。
4. GutsOrder/WizOrder 的闭环不等于速度、HP、追比、焦躁、位置保持、超车等全部比赛公式已闭环。
