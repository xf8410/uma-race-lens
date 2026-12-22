# 条件键补齐与 order_rate 取整修正（2026-12-22）

证据纪律：以游戏代码/参数表/master 实物为准，社区理论只参考并标注，冲突以代码为准。
推断口径统一登记 `../STUBS.md` S-20~S-24，未证实者不冒充实物。

## 0. 口径核对（先纠正任务数字）

- 条件语言实物：`data/master-cdn/skill_data.json`（2,255 行）全量解析
  `precondition_1..3`+`condition_1..3`，共 **138 键 / 9,959 项**（与
  `research/CONDITION-KEYS.md` 一致；`SKILL-CONDITION-DICTIONARY.md` 的
  137 键/77 未提供为旧 master 口径）。
- DELIVERY 的「未支持 79 键/607 项」为 P0 修复前口径。P0 已补
  `is_activate_other_skill_detail`(176)、`phase_laterhalf`(14)、
  `phase_firstquarter`(7)，本批次开始时实测未支持 **76 键 / 410 项**，
  已支持 62 键（含 6 个恒定桩键，见 §3）。
- 本批次补齐 **65 键 / 350 项**，剩余未支持 **11 键 / 60 项**（§4）。
  补齐后名义覆盖 **127/138 键、9,899/9,959 项（99.4%）**；其中 8 键
  （59 项）为配置/输入依赖键，无输入时不提供并以 stub_hits 暴露（§2.4）。
- 分支级影响（仅 condition 分支口径）：含未支持键的分支由 P0 前 500 个
  降至 50 个；全部分支含未支持键的技能由 256 个降至 24 个。

## 1. order_rate 取整修正

### 依据

- 旧实现：连续百分比 `order/N*100` 直接与条件值比较。
- 《大赛理论 5.1》经 `SKILL-CONDITION-DICTIONARY.md` 转述（字典置信 high）：
  「order_rate 不是连续百分比：先四舍五入转名次再判定（9 人 `>50` 即 ≥6 名）」。
  `research/CONDITION-KEYS.md` §4.6 将其列为待代码核对项，未复核原文。
- 游戏实物核查：`data/race-paramdefine.json` 全字段检索无 OrderRate 相关
  参数（条件求值逻辑不在参数表内）；IL2CPP 公式层仍阻塞（DELIVERY 未完成项 3），
  无代码实证。按证据纪律登记为 C 级推断（STUBS S-20），可一键切回旧口径。

### 实现（`engine/skills.py: OrderRate`，`engine/sim.py: rank_threshold`）

条件百分比 V 先四舍五入（.5 向上，非银行家舍入）转名次阈值
`R = floor(V/100*N + 0.5)`，再以当前名次 `order` 与 R 按原运算符比较：

| 条件（9 人） | 阈值名次 R | 成立名次 | 旧连续口径 |
|---|---|---|---|
| `order_rate>50` | 5 | ≥6 | ≥5 |
| `order_rate<=50` | 5 | ≤5 | ≤4 |
| `order_rate<=40` | 4 | ≤4 | ≤3 |
| `order_rate>=40` | 4 | ≥4 | ≥4（同） |
| `order_rate>=70&<=80` | 6..7 | 6-7 | 7（70%→6.3） |

- ctx 中 `order_rate` 放 `OrderRate(order, field_size)` 对象，`eval_condition`
  特殊比较；ctx 放普通数值时退回连续比较（兼容旧调用方）。
- cfg `order_rate_mode="continuous"` 切回旧口径（结果 meta 记录口径），
  默认 `"rank_round"`。`order_rate_{in,out}XX_continue` 共用同一阈值转换。
- 影响面：`order_rate` 共 1,496 项（最高频键），凡阈值名次与连续口径
  临界名次不同者发动判定改变。demo 实证：差E 的 skill10081
  （`order>=3&order_rate<=50&remain_distance<=200&...`）在 5 位时新发动
  （旧口径 5/9=55.6>50 不发），名次 6→3；冠军先B 78.218s 不变。
- **历史穷举/验证/配对结果须重录**，不得与修正前结果混比。

## 2. 补齐的键（65 键 / 350 项，按族）

频次为 master-cdn 全量项数。语义标注：[实物]=master/paramdefine 字段直接
对应；[推断]=键名/共现/理论推断，登记 STUBS S-21~S-23，待代码复核。

### 2.1 技能历史（13 键 / 93 项，`engine/sim.py` activation_log/集合）

`is_other_character_activate_advantage_skill`(19)[推断·强：值域{9,22,27,31}
与 ability_type 重合，他人已发动效果类型集合]、`is_used_skill_id`(15)[集合]、
`is_activate_any_skill`(12)、`activate_count_middle`(11)、
`activate_count_start`(10)、`activate_count_heal`(9)、
`is_activate_heal_skill`(4)、`activate_count_later_half`(4)、
`activate_count_end_after`(1)、`succession_skill_count`(1)[输入侧
`succession/inherited` 标记]、`same_skill_horse_count`(3)[推断含自身]、
`is_exist_skill_id`(2)、`activate_count_all_team`(2)[输入侧 `team` 标记，
无标记不提供]。
分桶口径[推断]：start=phase0、middle=phase1、end_after=phase≥2、
later_half=distance_rate≥50、heal=含 type9 效果的发动次数。

### 2.2 名次历史（11 键 / 78 项，`engine/sim.py: _OrderHistory`）

`change_order_up_end_after`(20)、`change_order_up_middle`(12)、
`change_order_up_finalcorner_after`(2)：[推断]区段入口名次−区段内最佳名次
（净提升位数，单调、抗逐帧抖动；逐次事件计数与否待核）。
`order_rate_out40_continue`(11)、`out50`(8)、`in50`(7)、`in20`(5)、
`out20`(4)、`in40`(4)、`out70`(3)、`in80`(2)：[推断]开赛 5 秒宽限
（理论 5.1 转述）后始终在前 XX% 内/外，中断永久失效，阈值名次取整。

### 2.3 空间/计时（10 键 / 48 项，`engine/sim.py: _spatial_state`）

`compete_fight_count`(16)[paramdefine CompeteFight 组实物阈值：前后<3m、
横向 LaneGap、持续 2s、前 50%、速度差<0.6、体力<15% 不触发/<5% 结束；
只计数，速度/体力效果仍 STUB S-14]、`blocked_front_continuetime`(10)、
`blocked_front`(3)[与物理封堵同口径]、`temptation_opponent_count_behind`(4)、
`temptation_opponent_count_infront`(1)、`is_temptation`(4)、
`near_infront_count`(4)、`visiblehorse`(2)[推断前方 visibleDistance=20m
内马数，距离为 paramdefine 实物]、`overtake_target_no_order_up_time`(2)、
`is_goodstart`(2)[paramdefine Skill.GoodStartTime=0.05，方向推断]。
横向归一化参数×11.25 换算 lane(m)[推断]：Near.LaneDistanceThreshold
0.1667→1.875m、InfrontHorseNearLaneDistance 0.0556→0.625m，与理论
「3 马宽/1 马宽」及引擎既有阈值吻合。`near_count/is_surrounded` 同步改用
Near/Surrounded 参数组（is_surrounded 由旧 `h.blocked` 近似改三方向判定[推断]）。

### 2.4 静态/构成（24 键 / 105 项）

实物字段：`rotation`(12)[race_course_set.turn，1右/2左，东京 10602 turn=2
与 courses.json 左回り吻合]、`is_tight_track`(3)[tight_track 同名字段]、
`grade`(3)/`is_dirtgrade`(6)[cfg 或 cfg.race_id 查 race.json；草地
is_dirtgrade=0]、`post_number`(11)[spec 或 gate]、`corner_count`(3)[弯道段数]。
推断定义：`is_basis_distance`(12)[距离为 400m 倍数]、`is_abroad`(5)
[track_id≥10101，国内 10001-10010]、`furlong`(7)[已跑浪数段
floor(pos/200)+1；依据技能链 203061(furlong==1)→203071(==2)→
101201(==3 且两技已发动)，剩余浪数解释下 101201 分支 1 不可能成立；
段号偏移待核]、`running_style_count_same`(2)/`same_rate`(3)[含自身]、
`running_style_count_{nige,senko,sashi,oikomi}_otherself`(各3)、
`running_style_equal_popularity_one`(2)[字面]、
`running_style_temptation_opponent_count_*`(各1)。
配置/输入依赖（无输入不提供键、stub_hits 暴露，不猜默认）：
`weather`(12)/`season`(28，见 §3)/`time`(3)[cfg]、`is_exist_chara_id`(4)
[spec.chara_id]、`fan_count`(1)[spec.fan_count]，及 §2.1 的
`activate_count_all_team`、`grade/is_dirtgrade`（无 cfg/race_id 且泥地时）。

### 2.5 随机区/概率门（7 键 / 26 项，`engine/skills.py: RANDOM_VARS/lot_terms`）

随机区（开赛预抽、跨点暴露实际值，同 S-10 机制）：`up_slope_random`(11)、
`phase_latter_half_straight_random`(3)、`phase_first_half_straight_random`(2)
[值=阶段号推断；依赖 segments 直线粒度，对应段缺失时 fallback+stub_hits]、
`last_straight_random`(1)、`up_slope_random_later_half`(1)。
概率门[推断 S-23]：`random_lot_shared`(6)、`random_lot`(2)：roll∈[0,100)
开赛预抽（CRN 子流按 skill_key 键控，shared 全分支共享、lot 每分支独立），
roll<条件值时 `==` 项成立（值域仅 15/30/50/60，与 popularity 分支共现
支持「概率门」解释）。

## 3. 恒定桩 6 键真实现（232 项）

旧版 ctx 恒定值造成的假阴性/假阳性一并修复：
`blocked_side_continuetime`(93)、`overtake_target_time`(46)、
`infront_near_lane_time`(29)、`behind_near_lane_time`(16) 改真计时器
（阈值 paramdefine Block/Skill 组，名次变更重置近邻计时）；
`is_move_lane`(20) 改 target_lane 方向判定（1内/2外[推断]，0.1m 阈值
排除回内道漂移）；`season`(28) 由恒 1 改 cfg 输入（无输入不提供，
旧版 season==1 恒真、==2..5 恒假均消除）。

## 4. 剩余未支持（11 键 / 60 项，STUBS S-24）

语义未知、禁止猜实现，保持求值 False + `stub_hits:cond-var:*` 显式暴露，
待 IL2CPP 条件枚举/求值代码：

| 键 | 项数 | 原因 |
|---|---|---|
| `is_behind_in` | 16 | 内侧后方相关状态推测，全与 change_order_onetime<0 共现，定义未知 |
| `lane_type` | 12 | 仅见 ==0，跑道区域枚举未知（race_track.initial_lane_type 值 1-4 非同一字段） |
| `run_at_full_speed_random` | 11 | 全速状态定义未知（下坡模式/冲刺/目标速度达成均无证据） |
| `distance_diff_top_float` | 5 | 仅见 <=25，单位未知（0.1m/马身×10 均猜测） |
| `straight_front_type` | 4 | 仅见 ==2，枚举未知 |
| `is_used_skill_id_with_detail_one` | 3 | 与 is_used_skill_id 区别未知 |
| `behind_near_lane_time_set1` | 2 | set1 变体区别未知（paramdefine BehindNearParamArray 为候选线索，未采用） |
| `remain_distance_viewer_id` | 2 | viewer_id 指向未知 |
| `is_run_at_full_speed` | 2 | 同 run_at_full_speed_random |
| `is_popularity_top_character_activate_advantage_skill` | 2 | 仅见 ==-1，编码未知 |
| `activate_count_param_skill` | 1 | param 指代未知 |

另有已知未动项（不在本批次范围，防误读为已解决）：
`change_order_onetime` 符号与字典说法相反（138 项，CONDITION-KEYS §4.6
待代码核）；绿技能/被动不查条件（S-16，本批次静态键对绿技能尚不生效）；
多分支技能两分支可连续 tick 各发动一次（既有分支冷却设计，真实技能链
203061/203071/101201 实测每技发动 2 次，是否与游戏一致待核）；
`distance_diff_rate` 基准未知（19 项，既有近似保留）。

## 5. 改动文件

- `engine/skills.py`：`OrderRate` 名次取整比较、`RANDOM_VARS` 扩 5 键、
  `lot_terms`、`normalize_skill` 保留 succession 标记。
- `engine/sim.py`：`_OrderHistory`、`_spatial_state`（计时/同位竞争计数/
  包围/可见马数）、ctx 全面扩键、技能历史记录、random_lot 预抽、
  新随机区抽点、race.json 查询、meta 记录 order_rate_mode。
- `engine/course.py`：race_course_set 带入 turn/tight_track。
- `engine/params.py`：DEFAULTS 补 Near/Surrounded/CompeteFight/
  visibleDistance/Skill 近邻与 GoodStartTime（paramdefine 实测值，
  使合并白名单带入实物参数）。
- `tests/test_engine.py`：新增 7 个测试（见 §6）。
- `STUBS.md`：S-10/S-14/S-16 更新，新增 S-20~S-24。
- 本文件 `engine/CONDITION-KEYS-UPDATE.md`。

## 6. 回归结果

- `python3 tests/test_engine.py`：**17/17 PASS**（原 10 + 新增 7：
  order_rate 取整、技能历史、名次历史/continue、静态/构成、空间计时、
  新随机区、random_lot 概率门）。CRN 两项验收（加永不发动技能全场逐帧
  全等、加终盘技能发动前轨迹全等）仍通过——新状态均为只读计数/计时，
  不扰动随机流与物理。
- `python3 exhaustive/test_exhaustive.py`：5/5 PASS；
  `python3 exhaustive/matrix/test_matrix.py`：4/4 PASS（未改 exhaustive，
  其历史结果数值因 order_rate 修正须重录，见 §1）。
- demo（东京芝1600 seed42）：冠军先B **78.218s 不变**；差E 因 order_rate
  取整新发动 skill10081（t=70.4s，5位），名次 6→3，其余技能事件不变。
- 真实技能链冒烟：东京1400 单马带 203061/203071/101201（force），
  furlong 段 1→2→3 依次发动，101201 分支 1（is_used_skill_id 双条件）
  于 pos=400.4m 成立，stub_hits 为空。
