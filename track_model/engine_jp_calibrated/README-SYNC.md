# 校准引擎同步说明（2026-12-27）

## 为什么同步
旧仓引擎（`track_model/engine/sim.py`）停在旧口径，最新校准模型只在新仓
`xf8410/uma-race-jp-sim` 实验分支，旧仓看结果、新仓跑模型，两边口径脱节。
2026-12-27 用户指出后，把校准引擎同步回本仓，旧引擎保留作对照，不删除。

## 来源与版本
- 来源：`xf8410/uma-race-jp-sim` 分支 `research/calibrated-20261226`，
  头提交 `6ea88be5f0abbacd3ef6708412fdbd76e17e167f`（变道迭代报告，开关默认关）。
- 含：三段式 tick 语义、追比/全力全开候选、积蓄脚力（type6）/耐力胜负（type7）
  候选、变道候选、魔法数字审计与全部回归测试。
- 同步时仅改三处：① 数据默认路径指向本仓已有 `track_model/data/`
  （courses.json / race-paramdefine.json / master-cdn/skill_data.json 与 jp-sim
  `data/` 三文件 git blob SHA 逐一相同，不重复入仓）；
  ② 校准求解器积蓄/耐力默认开（jp-sim 实验版默认关、四组 CI 显式打开，
  同步版把四组口径设为默认）；③ CLI 入口改走校准求解器。
  其余代码与来源分支逐文件一致。

## 默认开关口径【候选未升定版】
| 机制 | 默认 | 证据等级 |
|---|---|---|
| 追比 compete_fight | 开 | 候选：身份精确率约 41–45%，lane 静态为主要缺口 |
| 全力全开 extra | 开 | 候选：2001 门强支持，增益公式未定版 |
| 积蓄脚力 conserve_power | 开 | 候选：身份精确率 98.4%，停积口径为外部观测 |
| 耐力胜负 stamina_limit | 开 | 候选：身份精确率 99.97%，时机/随机表未定版 |
| 变道 lane_move | **关** | 打开后与封堵限速耦合净退化（MAE 1.806→1.892 秒起） |
| 贤さ突破 wiz_limit_break | 开 | 候选：原始侧含绿不含适性、只放大正值27/22，1000场 MAE 1.5812→1.4917、命中407→415，合成式未定版 |
| 绿修复 green_fixes | 候选子集开 | 候选：wiz_aptitude_order/mixed_green/ground_separate/extra_power 默认开（后两项未定版）；lot_green/random_lot/team_course_bonus 关（数值/语义缺口）；贤さ同开 MAE 1.4722/命中417，见 docs/GREEN-FIX-20261227.md |

## 四组数字来源（不在本仓重跑原始包）
1000 场同输入同种子、按真实时间戳对齐的消融在 jp-sim 实验分支 +
`xf8410/uma-race-data` 研究分支 CI 完成（原始包只存私有数据仓）。
积蓄+耐力同开：完赛 MAE 1.806 秒、冠军误差中位 +1.162 秒、冠军命中 38.8%、
名次 Spearman 0.600；样本为面板拉满练习赛，不可外推正常构筑胜率。
报告副本见 `docs/`（CALIBRATION / CALIBRATED-FOUR-GROUP /
CONSERVE-STAMINA-FOUR-GROUP / LANE-BLOCK-ITERATION / GAPS）。

## 怎么跑
```bash
cd track_model/engine_jp_calibrated
python3 tools_audit.py
python3 -m unittest discover tests
PYTHONPATH=src python3 -m uma_race_jp.cli --course 10602 --seed 42
```
旧引擎对照：`track_model/simulate.py` 与 `track_model/engine/` 保留原样，
两引擎数值不得混比；新结论以校准引擎口径为准并注明开关状态。

## 2026-12-27 提速版同步（main 合并后）

- 来源：`xf8410/uma-race-jp-sim` main `0aa1fc079fc3`（提速分支
  `perf/numba-20261227` @ `e00e99d1cf15` 经“结论合法才合并”判定合入，
  基底校准线 `011631a346bb`）。
- 同步范围：仅本镜像目录内提速相关文件（fast_solver.py 新增，
  solver/block/compete_fight/course/horse/params/physics/skills/__init__
  更新，tests/test_fast_solver.py 新增，tools_audit.py 豁免 fast_solver
  并注明理由）；旧仓门面、旧引擎、视觉与 CI 未动。
- 保留 lens 适配：数据路径指向 `track_model/data/`、校准求解器
  积蓄/耐力/坡度候选默认开、CLI 入口不变。
- 验证口径：黄金哈希 27 场 `e644462a…` 本地与 jp-sim CI 一致，
  CI run 52035687186 双 job 全绿（50 测试 skipped=3 如实、
  numba 4 测试 REQUIRE_NUMBA 防假绿）；无 numba 时 simulate_fast
  懒加载回退纯 Python simulate。CI 实测东京2400坡度开：
  1技能 2.00 / 28技能 4.32 / 无技能 1.36 ms/场。
- 默认开关：基础 solver 追比开、全开开、坡度关（计时显式坡度开）；
  候选机制未定版口径不变。

## 2026-12-27 贤さ突破候选默认开同步（main 合并后）

- 来源：`xf8410/uma-race-jp-sim` 分支 `research/wiz-limit-break-20261227`
  @ `e963759d159b`，经“结论合法才合并”判定合入 jp-sim main
  `419d8dddddef`（只带贤さ两提交内容，不带取位/领先候选线）。
- 同步范围：仅本镜像目录（wiz_limit_break.py 新增，skills/horse/
  experimental_conserve_solver 更新，tests/test_wiz_limit_break.py 新增，
  等价/同步守门测试与 docs/GAPS、WIZ 报告更新）；旧仓门面、旧引擎、
  视觉与 CI 未动。
- 保留 lens 适配：数据路径指向 `track_model/data/`、校准求解器
  积蓄/耐力/坡度/贤さ候选默认开、CLI 入口不变。基础 solver 与
  fast_solver 未接入贤さ（与积蓄/耐力同口径），黄金哈希不变。

## 2026-12-27 绿修复候选子集默认开同步（main 合并后）

- 来源：本仓分支 `research/green-stat-20261227` @ `a8c227d9642e`
  （守门测试+魔法数字审计修复后 CI 全绿）三方移植到 main 镜像
  （main 已含审计/courses/提速/贤さ，移植只带绿修复本体，
  缓存统一为 main 的 _stats/_mech_stats 口径）。
- 判定：逐项归因合法 + 贤さ交互近可加不退化（E 组 MAE 1.4722），
  候选子集默认开合入 main 并同步 jp-sim；lot_green/random_lot/
  team_course_bonus 保持关、缺口标注（见 docs/GREEN-FIX-20261227.md）。
- 基础 solver 默认空集、fast 路径未接入绿修复，黄金哈希不变；
  跑批/构筑走 fast 路径的结论不含绿修复与贤さ，引用须标注。

## 2026-12-27 fast 接入贤さ+绿候选子集同步

- 来源：jp-sim `perf/fast-wiz-green-20261227` 合并 main `3aa897057303`
  （本地全套测试 OK、等价 27 场逐场全等、69 技能 fuzz 30 场 0 差；
  分支 CI 在账单限额前 success，最终提交 CI 因 GitHub 账单/支出限额
  未启动，非代码失败，待恢复后复跑）。
- fast 默认口径与实验求解器一致：贤さ突破候选默认开 raw/floor +
  绿候选子集 wiz_aptitude_order/mixed_green/ground_separate/
  extra_power；积蓄/耐力/变道仍只在实验求解器（明示不一致面）。
- 黄金哈希默认口径更新为
  `2ff7224a542da2ba85defa8887dfb55d6870f617446401ded613f2cd5c5b9ba4`；
  关贤さ+绿空集逐位复现旧哈希 `e644462a…1777be`。
- 1000 场 CI 对账：E 组复现 MAE 1.4722/命中 417；fast vs 实验
  （积蓄/耐力关）977/1000 逐场全等，23 场差归因混合技能
  activate_lot 种子相关赛前结算被模板烘焙，已修为整场回退实验
  求解器（全表仅 2 个此类技能），fuzz 复验 0 差；修复后 1000 场
  CI 复跑被账单限额挡，待恢复补跑。

## 2026-12-27 fast 接入积蓄 type6+耐力 type7 同步（main 合并）

- 来源：jp-sim 分支 `perf/fast-conserve-stamina-20261227`
  （`ef90b0c`）三方移植到现 main 口径（含 SK 两段式+type8
  新候选默认开、type10 默认关、白技类型18/9/10 修复），
  等价 48+8 场全等（白技修复后 48 场复跑全等）、fuzz 30 场
  2 差为条件键既有不一致面、1000 场真实包 A 组复现
  MAE 1.4001/命中 412、C 组 fast 积蓄/耐力事件逐场全等
  （白技修复前口径，合并后复跑待 2027-01-01 CI 补跑）。
- fast 默认口径与本仓实验求解器一致：积蓄/耐力/坡度候选
  默认开（jp-sim 默认关适配保留），SK/type8 新候选默认开、
  type10 默认关；候选未定版口径不变。
- 不一致面明示保留：条件键实证组未进 fast kernel、
  `change_order_onetime` 恒 0（待条件键线修复）、变道只在
  实验求解器。黄金哈希默认口径
  `501048c469f3dab5dbf0b35890a8f8146b6049688b8f5a308db4f44441d7dc31`，
  高面板积蓄+耐力同开
  `86ef8bdbf2ce1e9e7603a25e58258c39c7ebae0ed790027b6142775f40ea8405`。
  详见 `docs/FAST-CONSERVE-STAMINA-20261227.md`。
## 2026-12-28 新口径+位置保持+type10 新触发同步（jp-sim main 0e623d3）

- 来源：`xf8410/uma-race-jp-sim` main `0e623d3`（含 SecureLead HP 单次定额
  HP 减半提交）。
- 同步范围：`constants.py`/`secure_lead.py`/`fast_solver.py` 同步新口径
  （条件键五组、位置保持纵向修正、type10/SecureLead 单次定额 HP、
  新触发结构）；新增 `tests/test_position_keep.py`、
  `tests/test_secure_lead_trigger_20261228.py`、
  `tests/test_secure_lead_hp_single_20261228.py`；适配更新
  fast/conserve/stamina/equivalence/lane_move/sync_defaults 测试；
  恢复 `skills.py` lens 数据路径并补齐 `courses.json` 的 `tight_track`
  实物字段（jp-sim 已有，lens 缺列导致条件键被动测试失败）。
- 保留 lens 适配：`params.py` 数据路径、`cli.py` 实验求解器入口、
  `experimental_conserve_solver.py` 积蓄/耐力/坡度候选默认开；
  `fast_solver.simulate_fast` 的 `enable_slope=True`、
  `enable_conserve_power=True`、`enable_stamina_limit=True` 保留，
  其余新开关默认与 jp-sim main `0e623d3` 一致（SecureLead/PM 默认开）。
- 验证：本机 106 tests OK（31.979s）；黄金哈希 27 场与新口径一致
  `30aefc471eee43d978c1d8a7202d18153cfbe1741287f288d157de9a9ec322a5`
  （lens 默认积蓄/耐力开在该 27 场未触发，哈希与 jp-sim main 同值）。

## 2026-12-29 长距离 type8 far0 经验候选同步（jp-sim main 2c66a43）

- 来源：`xf8410/uma-race-jp-sim` main `2c66a43`；相对上次同步仅包含
  `compete_before_spurt.py`、`fast_solver.py` 与
  `docs/TYPE8-LONG-FAR0-20261228.md` 的变更。
- `distance_m>2400` 时 far 阈值统一取0是经验拟合候选，不是官方公式；
  其他距离、概率、冷却、SK 与坡度口径不变。
- 保留 lens 适配：`params.py` 数据路径、`cli.py` 实验求解器入口、
  `experimental_conserve_solver.py` 以及 `fast_solver.simulate_fast` 的
  积蓄/耐力/坡度候选默认开均不变；诊断 trace 默认关闭。
- 验证：本机 106 tests OK（89.206s）。


## 2026-12-29 无逃子集关闭位置保持同步（jp-sim main 4f5138d）

- 来源：`xf8410/uma-race-jp-sim` main `4f5138d`；仅改
  `position_keep.py` 与 `fast_solver.py`：整场9匹均无逃马时关闭位置保持，
  有逃比赛逻辑不变。
- 1000场同种子配对验收（sl_on、enable_slope=True）：MAE
  `1.222776→1.210735`，改善95% CI `[+0.008080,+0.016283]`，冠军
  `427→431`（McNemar p=0.387695），rank MAE `1.637111→1.634444`；
  56场无逃子集零变化以外逐场恰好56场变化，944场有逃对照零变化。
- 保留 lens 适配不变；无逃子集关闭位置保持是经验候选，不是官方公式。
