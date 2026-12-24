# 模型迭代第三轮：1200 折半翻默认 + 基线/矩阵整批重录

> 2026-12-24。口径 `stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24`。
> 全部数字为**模型内相对量，非真实胜率**；折半前 42.1% 及更早基线仅对照、不得混比。
> 不单场调参：本轮只翻有代码实物+确定性对账证据的机制默认，不回调数值。

## 1. 折半翻默认

- `engine/sim.py`：`stat_half_over1200` 默认关 → **默认开**（显式 `False` 可关，
  meta 如实记录）。依据：722 `RaceParameter.STATUS_THRESHOLD=1200` +
  AdjustRawStatus 0.5 结构、第一份真实包 HP 初值 9/9 精确复现（误差 ≤0.6，
  `validation/STAT-HALF-EVIDENCE.md`、`ENGINE-CALIB-SECOND.md`）。
- 三机制（积蓄脚力/全开冲刺/冲刺前取位）维持 opt-in 默认关，未混翻：
  公式为 C 级近似，half_mech 胜者偏快 -0.33s 与机制误差未分离。
- 测试 `test_stat_half_over1200_hp` 更新为默认开断言 + 显式 False 旧口径，单测过。

## 2. 引擎同构成复跑对账（东京2400、9匹、20 seed、523技能事件样本）

脚本 `validation/engine_calib_second.py`（base 改显式 False、新增 default 变体），
汇总 `validation/engine-calib-second-summary.json`，日志 `validation/engine-calib-third.log`。

| 变体 | 胜者分布 | 胜者用时 | 差 vs 真实110.251 | HP冲线均值(真实348.1) | recall |
|---|---|---|---|---|---|
| base(折半关) | 3:18,6:1,4:1 | 109.205±0.166 | -1.05 | 670.9 | 0.879 |
| **default(新默认)** | 3:18,6:1,4:1 | 110.367±0.184 | **+0.12** | 507.5 | 0.870 |
| half(显式开) | 同 default 逐项一致 | 110.367±0.184 | +0.12 | 507.5 | 0.870 |
| half_mech | 3:15,4:4,0:1 | 109.925±0.305 | -0.33 | 327.6 | 0.889 |
| half_mech_wizraw | 3:10,4:5,6:3,0:1,8:1 | 109.677±0.324 | -0.57 | 315.8 | 0.889 |

新默认与 half 变体逐项一致（胜者分布/用时/leader检查点全同），翻默认等价性成立；
base 精确复现第二轮头条数。逃收益偏高、技能时刻≤2s占比约0.29未解，不调参。

## 3. 矩阵 32 格整批重录（新基线）

规格不变：草/泥×短/英/中/长×逃/先/差/追 32 格×80 池=2560，5 seed CRN，
焦点速2200/耐1700/力1700/根1300/智1700，预算1500。旧 cells/results 备份
`exhaustive/matrix/.cells-pre-half-20261224/`、`results-pre-half-20261224.json`；
运行中 runtime 重启一次，20 格检查点同引擎哈希 `--resume` 续完 32/32，
日志 `matrix-half-rerecord.log`+`matrix-half-resume.log`。
产物 `exhaustive/matrix/results.json` SHA-256
`141c1d7049595c1448d402a8314d1e0e0e5529639b2aaa49d6f7620b0597136c`
（>512KiB 按打包政策不入仓，哈希钉死于此），报告 `exhaustive/matrix/MATRIX-REPORT.md`。

| 判定 | 数量 | 占比 | 折半前(仅对照) |
|---|---:|---:|---:|
| **有效** | **1153**（普通1098+常驻55） | **45.0%** | 1079（42.1%） |
| 能发动但无效 | 913（880+常驻无收益33） | 35.7% | 999（39.0%） |
| 不能发动 | 494 | 19.3% | 482（18.8%） |

分组有效率（模型内相对量）：跑法逃44.4%/先51.7%/差45.3%/追38.8%；
距离短37.7%/英42.5%/中46.1%/长53.9%；草46.6%/泥43.4%
（泥长2500与草长3200不对齐，勿直比）。
组合 Δ中位跨格中位 beam 0.715s（0.386–2.020）、greedy 0.839s（0.398–1.936），
模型内相对量非胜率。逐技能-格换桶 705/2560（27.5%）：无效→有效361、
有效→无效288、无效→不能34、不能→无效21、不能→有效1；
净差+74 是双向迁移残差，不得读作技能变强/变弱，不得跨口径拼构筑结论。

## 4. 智力突破/耐力胜负折半入参定案（代码实物）

详见 `validation/WIZ-STAMINA-HALF-INPUT.md`。结论分级：

- **已证实（阴性）**：两公式本体与入参读取不在客户端。722 接口
  `IHorseWizLimitBreakBuffCalculator`/`IHorseStaminaLimitBreakBuffCalculator`
  签名不携带属性入参，唯一具体实现 Null 空壳，入参在服务端取，本地读不到。
- **已证实排除**：智力突破入参不是含跑法适性的最终属性 Wiz。
- **候选·强：耐力胜负折半**，入参=BaseStamina+技能修正，`sqrt(入参-1200)`。
- **候选：智力突破不折半**，入参=RawWiz×干劲+技能修正（引擎 wiz_mech 口径，
  `wiz_buff_raw_wiz` 开关保留默认关）；反方 BaseWiz 口径未排除。
- 定标须多场效果量反推（面板1800智力两口径倍率差近一倍、耐力 sqrt 差约36%，可分），
  定标前不得当已证实。

## 5. 4 键 21 项判别准备

详见 `validation/FOUR-KEYS-DISCRIMINATION-PREP.md`。master-cdn 2255 行复算
4 键 21 项一致；引擎 ctx 不含 4 键、缺键记 stub_hits 恒 False；
首包 523 事件 4 键持有 0 命中。逐键设计：is_behind_in（16项/14技能，P0，
≥30 episode、阈值只报区间界、禁用镜头参数）、popularity（P1约10场）、
activate_count_param_skill（P2，分支2兜底对照）、remain_distance_viewer_id
（P3先过可得性门）。未解锁维持恒 False，不猜阈值。

## 6. 未做/待办

- 穷举单格/优化器未随本批重录，仍旧口径，与本矩阵不得混比。
- 三机制翻默认、wizraw 定案、逃收益：待多场样本（10把混距离+未知键定向+
  红技能定向），不单场调参。
- 推仓 `xf8410/uma-race-lens`：回滚点 `5d84af6`，矩阵原始 results.json
  超限排除、哈希见 §3。
