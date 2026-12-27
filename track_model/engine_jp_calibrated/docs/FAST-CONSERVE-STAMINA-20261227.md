# fast 求解器接入积蓄 type6 + 耐力 type7（2026-12-27）

## 机制版本与开关

- 积蓄脚力 ReleaseConservePower（type6）、耐力胜负
  StaminaLimitBreakBuff（type7）均为候选未定版，公式与证据等级
  不变（见 `conserve_power.py` / `stamina_limit.py` 头注与
  `docs/CONSERVE-STAMINA-FOUR-GROUP-CI-20261226.md`：积蓄+耐力
  同开旧口径 MAE 2.0294→1.8062；贤さ+绿候选子集同开 E 组
  MAE 1.4722/冠军命中 417）。
- fast 开关与实验求解器同名同默认：`enable_conserve_power=False`、
  `enable_stamina_limit=False`、`stamina_limit_trigger=
  "max_spurt_speed"`（jp-sim 口径；lens 镜像适配为默认开，与其
  实验求解器一致）。显式同开时 fast 与实验求解器逐场等价。
- 变道仍只在实验求解器（净退化默认关），fast 不含，明示不一致面
  仅剩变道。

## 接入方式

- 系数模板预计算：paramdefine 各系数表经原模块
  （`conserve_power._row_coef` / `_release_style_coef`、
  `stamina_limit.distance_coef`）同路径读取，停积位置、跑法系数、
  跑法×距离释放系数、耐力随机表累计概率/区间在 setup 模板构建期
  算好；kernel 只做状态机判定，公式与实验求解器同式同序。
- 积蓄台账在 kernel 第一段末（技能后、与实验求解器同位置）更新：
  区间记账、焦躁衰减、位置保持/焦躁暂停与冷却恢复、停积截断；
  冲刺起点当 tick 在第二段释放，加速度加成按
  技能→追比→积蓄→耐力→坡度顺序并入（与实验求解器浮点序一致）。
- 耐力在第二段冲刺规划后判定（两种 trigger 同口径），随机表抽取
  走 kernel 内 sha256 分流（purpose `stamina_limit_table` /
  `stamina_limit_coef`，counter 0），目标速度加成同序并入。
- 结果新增字段与事件与实验求解器同形：
  `conserve_release_count/duration_s/gauge`、
  `stamina_limit_count/add/input/random_coef`，事件
  `release_conserve_power` / `stamina_limit_break`（含
  formula_status/power_table_rule 候选标注）；顶层回显三个开关。
- 种子相关赛前结算整场回退实验求解器时透传三开关；无 numba
  保底回退实验求解器签名兼容。

## 等价对账（本地实跑，CI 被账单限额挡待 2027-01-01 补跑）

- 高力量/高耐力面板（焦点 power1750/stamina1700、对手
  1650/1600）东京2400+京都3200、2 种子、1/28/0 技能、四种开关
  组合（同开/单开积蓄/单开耐力/spurt_start trigger）48 场：
  results（含积蓄/耐力字段）/events/unknown 全等，积蓄释放事件
  324、耐力事件 324（真触发，非假绿）。
- 随机 fuzz：全技能表随机抽 40 技能/场、5 赛道、高面板、同开
  30 场 0 差（见仓库外报告 FAST-CONSERVE-20261227.md）。
- 1000 场真实包逐场对账：本地数据包处理被安全检查拦截待用户
  放行、CI 被账单限额挡，两路均待补跑；E 组 MAE 1.4722/命中
  417 为实验求解器既有 CI 数字，fast 同开复现待补跑确认，不
  冒充已复现。

## 黄金哈希

- 默认口径（积蓄/耐力关）27 场哈希不变：
  `2ff7224a542da2ba85defa8887dfb55d6870f617446401ded613f2cd5c5b9ba4`
  （开关默认关、结果字段新增不进哈希 blob，非回归）。
- 新口径哈希（高面板+积蓄/耐力/坡度同开，27 场，blob 含积蓄/
  耐力字段）：见报告 FAST-CONSERVE-20261227.md 记录。
