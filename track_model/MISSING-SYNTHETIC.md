# 缺失技能合成判别与矩阵补格（线3，2026-12-24）

> **口径横幅**：本文全部 Δ 用时、发动率、触发覆盖率均为**模型内相对量，
> 非真实胜率、非真实发动率**。合成 episode 的阈值/对象/计数口径是
> **假设轴**，用来量「结论对未知阈值有多敏感、真实采集该瞄准哪种几何」，
> **合成不冒充真实阈值**，不解锁任何默认实现。发动 force=True 关发动率
> 抽签（与矩阵同口径），期望值另乘发动率时须单独标注。

## 0. 范围与口径对齐

任务分组 4 键 21 项，master-cdn `skill_data`（2255 行）复算：
**19 条技能记录、21 处条件出现 = 21 个分支单元**（Shadow Break 固有/
继承各有两分支同含该键，故外道 14 技能记 16 项）。

| 键 | 技能/项 | 引擎现状（本线前） |
|---|---|---|
| `is_behind_in==1`（外道超越） | 14 / 16 | 不进 ctx，恒 False + stub_hits |
| `behind_near_lane_time_set1>=1`（前列突围） | 2 / 2 | 推断实现 D5m/L0.15道宽（paramdefine 数组首项，S-24） |
| `is_run_at_full_speed==1`（全力冲刺） | 2 / 2 | opt-in 全开状态，默认关（extra_spurt 关时恒 0） |
| `activate_count_param_skill>=7`（绿计数） | 1 / 1 | 不进 ctx，恒 False + stub_hits（分支2兜底可发动） |

注意与「真阻塞 4 键」（`is_behind_in` / `remain_distance_viewer_id` /
`is_popularity_top_...` / `activate_count_param_skill`，
`SKILL-4KEYS-HACHIMI.md`、仓内 `validation/FOUR-KEYS-DISCRIMINATION-PREP.md`）
**不是同一分组**：本线含已推断实现的前列、opt-in 的全力，不含
viewer/popularity 两键。两组共 6 键，勿混。

技能清单见 `MISSING-SKILLS-ZH.md`；21 单元明细（技能 id/分支/条件串）
在结果 JSON `units`。

## 1. 方法

脚本 `exhaustive/matrix/missing_synthetic.py`，结果
`exhaustive/matrix/missing-synthetic-results.json`，三部分：

- **A 合成 episode 网格**：确定性均匀网格扫候选假设
  （判定对象 × 横向阈值 δ × 纵向窗口 W 等），报触发覆盖率与假设间
  分歧率。网格均匀是设计量，覆盖率不是真实发生率；分歧率大的几何区
  就是真实采集的判别区。
- **B 矩阵补格**：沿用 `matrix.py` 协议（8 代表赛道、焦点
  速2200/耐1700/力1700/根1300/智1700、固定 8 对手、5 seed CRN 配对、
  plain 基线复用矩阵 cells 的 `baseline_times_s`），21 单元逐个注入
  合法格 × 假设变体，共 **608 行**（单元-格-变体）。多数单元从未进过
  矩阵池（固有/继承被池过滤、全力分支1被 choose_branch 的兜底分支
  遮蔽、绿分支1在草格恒 False），本补格不改矩阵池与既有 results。
  跑法：条件指定者从之，无指定取代表跑法（外道固有/继承=差、
  前列=先、全力=先、绿=先/差）；全力限短/英格，绿限草中/长格
  （`course_distance>=2000 & ground_type==1 & track_id 10001..10010`）。
- **C 合成引擎 episode**：代表技在人为构成下扫假设轴
  （外道保持填充技、绿填充计数 0/3/6/7/8、全开开关），25 行。

引擎侧新增 **opt-in 假设层** `cfg["hypothesis_missing_keys"]`
（`engine/sim.py`，默认关）：`is_behind_in`（对象
behind1/any_behind/overtaken、lane_delta 道宽、window_m）、
`activate_count_param_skill`（owned_green/owned_passive/
activated_green_log）、`behind_near_lane_time_set1` 阈值/对象覆盖、
`is_run_at_full_speed`（extra/vel_ratio/lastspurt）。默认关时
两阻塞键仍不进 ctx、默认口径不变；meta 记录假设配置。
单测 `test_missing_keys_hypothesis_opt_in` 新增并通过；
全套 38 测 37 过，1 个既有失败 `test_static_and_composition_keys`
（换回 origin 版 sim.py 同样失败，非本线引入）。

两个已知协议噪声，明示不藏：① Δ 噪声底 ±0.002s（技能存在但未发动
也会因计时器更新路径微扰，矩阵配对同此结构；|Δ|≤0.002 不作信号）；
② B 中 default 变体（外道/绿/全力）为解析行——分支恒不发动、
发动 0、Δ 记 0（噪声底内），未逐格实跑。

## 2. A：阈值区间敏感性（合成网格）

### A1 外道超越 is_behind_in（912 episode）

网格：被超越马 lane_diff（焦点 lane − 对方 lane）−0.30..0.60 道宽 ×
纵向 gap {0,1,2.5,5,10,20}m × 名次后一名同/异马 × 另有内侧后方马。

| 假设（对象/δ/W） | 触发覆盖 |
|---|---:|
| any_behind/符号/∞ | 86.2% |
| any_behind/δ0.1/W5 | 75.7% |
| overtaken/符号/∞ | 63.2% |
| behind1/符号/∞ | 40.8% |
| overtaken/δ0.1/W5 | 35.1% |
| behind1/δ0.1/W5 | 33.8% |
| overtaken/δ0.2/W2.5 | 21.1% |
| overtaken/δ0.3/W2.5 | 15.8% |
| behind1/δ0.2/W2.5 | 5.3% |

判别要点：**对象轴比阈值轴更敏感**——any 与 behind1 符号版分歧
45.4%、overtaken 符号版与 δ0.1/W5 分歧 28.1%。真实采集优先制造
「被超越马在内侧、但名次后一名是另一匹外侧马」（及反之）的 episode，
一次分开对象假设；δ 判别需 lane_diff 落在 (0, 0.3] 道宽的窄带样本，
W 判别需 gap 在 2.5–10m 的样本。只采「典型外道超越」正例分不开
任何一对假设（全预测发动）。

### A2 前列突围 behind_near_lane_time_set1（2100 episode）

网格：身后马 gap 0..12m × |lane_diff| 0..0.5 道宽 × 持续
{0.5,1,1.5,2}s，计时 ≥1s 触发。端点数值取 paramdefine 邻近参数组，
仅作区间候选。

| 假设 (D/L) | 触发覆盖 |
|---|---:|
| D2.5/L0.0556（近邻组） | 2.1% |
| D5/L0.15（现行推断） | 8.6% |
| D7.5/L0.15 | 12.9% |
| D5/L0.25 | 14.3% |
| D10/L0.416（宽松端） | 48.6% |

现行推断与近邻组分歧仅 6.4%、与 D7.5/L0.15 分歧 4.3%——**中段区间
内结论不敏感**，宽松端（set1 译文丢「近距离」的读法）才显著不同
（与现行分歧 40.0%）。判别采集瞄准 gap 5–10m 或 lane_diff
0.15–0.416 道宽持续 ≥1s 的贴身 episode：发动即支持宽松端，
不发动（lot 折算后）排除宽松端。

### A3 全力冲刺 is_run_at_full_speed（68 episode）

vel/冲刺速比 0.94..1.02 × extra 状态 × lastspurt 状态独立网格：
extra 状态与 vel≥0.98/0.99/1.00 覆盖 50.0%/52.9%/41.2%/29.4%，
但状态轴与速度轴在网格上分歧恒 50%（独立取值所致）——真实进程中
三者强相关，**网格只定位判别区**：判别样本是「已达冲刺速但未进
全开」或「全开中速度跌破阈值」的帧。Hachimi 译文「达到最高速度」
与现行 extra 绑定之间的张力（SKILL-4KEYS §3）只能靠这类帧分开。

### A4 绿计数 activate_count_param_skill（363 episode）

持有绿 0..10 × 已发动绿 0..10 × 额外被动 {0,2,4}：
owned_green 与 activated_green_log 覆盖同为 36.4% 但分歧 46.3%，
owned_passive 54.5%。判别构筑极干净：带 ≥7 绿但中盘前绿技未
「发动」过的马（被动绿本就不进发动日志）——分支1发动即排除
activated 口径；带 5 绿 + 3 其他被动的马分开 owned_green 与
owned_passive。两场定向构筑即可判别，不需大样本。

## 3. B：矩阵补格结果（608 行）

| 键/变体 | 单元-格 | 发动 seed | Δ中位(中位) | Δ中位 max |
|---|---:|---:|---:|---:|
| 外道 default(恒False) | 128 | 0/640 | 0 | 0 |
| 外道 any/符号 | 128 | 41/640 | 0 | 0.002 |
| 外道 overtaken/δ0.2/W2.5 | 128 | 0/640 | 0 | 0.001 |
| 外道 upper(always代入) | 128 | 76/640 | 0 | 0.002 |
| 前列 default(D5/L0.15) | 16 | 38/80 | 0 | 0.230 |
| 前列 strict(D2.5/L0.0556) | 16 | 36/80 | 0 | 0.194 |
| 前列 loose(D10/L0.416/any) | 16 | 62/80 | 0.008 | 0.230 |
| 全力 default(extra关) | 8 | 0/40 | 0 | 0 |
| 全力 extra开 | 8 | 40/40 | 0.099 | 0.143 |
| 全力 vel>=0.98 | 8 | 40/40 | 0.178 | 0.455 |
| 全力 vel>=1.00 | 8 | 40/40 | 0.101 | 0.276 |
| 绿 default(恒False,+7绿) | 4 | 0/20 | 0 | 0 |
| 绿 owned_green(+7绿) | 4 | 20/20 | 0.305 | 0.340 |
| 绿 owned_passive(+7绿) | 4 | 20/20 | 0.305 | 0.340 |
| 绿 activated_green_log(+7绿) | 4 | 0/20 | 0 | 0 |

逐键读法（模型内相对量）：

- **外道**：即使 upper 上界（is_behind_in 恒真代入），矩阵场构成下
  也只有 76/640 seed 发动、Δ中位恒 0（发动 seed 的 Δ>0.01 者
  68/640，单 seed 最大约 0.35s）。瓶颈不在 is_behind 阈值，
  在共现条件 `change_order_onetime<0` 的单 tick 窗口 + 最终弯
  名次几乎不动（同属性固定对手场）+ 引擎 lane 塌缩（最终弯多数马
  lane=0，符号假设 lane<焦点 几乎恒假，见 §4）。**矩阵场不是
  外道阈值的判别仪器**；补格的价值是给出上界：现行矩阵口径下
  这 14 技能对格结论的影响 ≤ 上界行，默认恒 False 不扭曲矩阵
  排序。overtaken/δ0.2/W2.5 严格端 0 发动，与 any/符号 41/640
  的差就是阈值区间在矩阵场内的敏感带宽度。
- **前列**：三档阈值发动 36/38/62（/80），strict 与 default 几乎
  同结果（与 A2 中段不敏感一致），loose 显著多发动且 Δ中位转正。
  长距离格收益最大（草长固有 Δ中位 0.230s）。现行推断实现可用，
  风险只在宽松端读法。
- **全力**：三假设全格全 seed 发动，差别在发动时刻与 Δ：
  vel≥0.98 在约 200m 就触发（序盘达速，Δ中位 0.178 但含
  泥英格 0.455 的异常大值、泥英 vel≥1.00 反为 −0.147），
  extra 开在 1018–1343m 触发（终盘，Δ中位 0.099）。若真实语义是
  「最高速度状态」，该分支是序盘加速技；若是全开状态，是终盘技
  ——**构筑结论方向相反**，这是四键中假设轴影响最大的一个，
  判别优先级应高于其 2 项的体量。
- **绿计数**：+7 绿构筑下 owned 两口径全发动 Δ中位 0.305s
  （分支1持续 5.4×距离/1000，约为兜底分支2的 3 倍），
  activated 口径与 default 同为 0。计数口径一错，整分支价值
  归零或拉满，无中间带。

## 4. C：合成引擎 episode（代表技）

- **C1 升龙 + 外道保持填充**（东京2400 差）：符号轴两读法各有
  1/5 seed 发动但触发点不同（现行符号 `chg<0` 在 1854m、字典符号
  `chg>0` 在 1818m）；`chg<0` 下 overtaken 对象 0/5（被超越身份
  与「刚被超越」方向矛盾，内部自洽性检查通过），`chg>0` 下
  overtaken/符号与 overtaken/δ0.2/W2.5 同为 1/5。
  即引擎 `change_order_onetime` 现符号（prev−current，<0=刚被超越）
  与字典说法（<0=刚超越）相反这一已知未决项（138 项，
  CONDITION-KEYS-UPDATE §4）**直接决定外道技能的发动方向**，
  须先于 is_behind 阈值定案；本线不翻符号（影响面远超本组）。
  无外道保持时最终弯 lane 普遍塌缩到 0（target lane 每 tick
  回内 0.02m 的物理桩），外道几何在引擎内近乎不存在——
  引擎合成 episode 只能做方向/自洽判别，阈值判别靠 A 网格设计
  + 真实包。
- **C2 煌星**（东京2400 先）：default/strict 同为 2/5、loose 3/5，
  与 B 一致。
- **C3 全力**（东京1600 先）：extra 开 5/5@1328m Δ0.123；
  vel≥0.98 5/5@202m Δ0.143；vel≥1.00 5/5@451m Δ0.276。
- **C4 绿计数**：填充 0/3/6 绿两口径均 0/5；7 绿 owned 5/5
  Δ0.317、activated 0/5；8 绿 owned 5/5 Δ0.334。阈值 7 的
  阶跃干净，口径判别如 A4 所述一场构筑即可。

## 5. 判别设计定案（真实采集瞄准）

合成只能定设计、定不了真值（`SYNTHETIC-SKILL-SEPARATION.md` §五）。
按敏感性排序的真实锚点需求（episode 口径与停止规则沿用
`validation/FOUR-KEYS-DISCRIMINATION-PREP.md` 的 eligible episode
框架；采集错开与文件分拆沿用 SYNTHETIC-SKILL-SEPARATION）：

1. **全力语义**（影响最大）：带 112102111/112102211 的马跑短/英，
   看分支1发动帧在序盘达速段还是终盘全开段。一场发动帧位置
   即可分开 vel 读法与 extra 读法。
2. **绿计数口径**：带 ≥7 绿的鲁道夫进化马跑草中/长中央场，
   分支1发动（持续约 3 倍于兜底）即排除 activated 口径；
   再以 5 绿+3 被动构筑分 owned_green/owned_passive。
3. **外道对象+符号**：先定 `change_order_onetime` 符号（真实包
   发动帧名次变化方向），再采「被超越马与名次后一名不是同一匹」
   的最终弯 episode 分对象；δ/W 窄带样本最后。需 HUD 10Hz
   补帧（最终弯在稀疏帧段）。
4. **前列宽松端**：gap 5–10m 或 lane_diff 0.15–0.416 道宽
   持续 ≥1s 的贴身样本；中段区间已不敏感，不必精测。

解锁门槛不变：假设集恰一可行 + 确认批无矛盾 + 阈值给区间界，
未满足维持恒 False/opt-in 标注（FOUR-KEYS 预备稿 §1.3）。

## 6. 文件与复现

- 报告：`MISSING-SYNTHETIC.md`（仓内 `track_model/MISSING-SYNTHETIC.md`）
- 脚本：`exhaustive/matrix/missing_synthetic.py`
  （断点缓存 `missing-synthetic-cache.jsonl`，引擎/脚本改动后删缓存重跑；
  依赖本地 data 体，仓内无 data 时不可跑，与矩阵同限制）
- 结果：`exhaustive/matrix/missing-synthetic-results.json`
  （A 网格 / B 608 行 / C 25 行 / 21 单元明细）
- 引擎：`engine/sim.py` opt-in 假设层（默认关）+ 单测一例
- 本轮耗时约 1506s（3 worker，1.5 核共享环境）
