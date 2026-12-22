# 合法技能池穷举与有效性判定（EXHAUSTIVE）

目标：東京レース場 1600m（芝）（course_id=10602，距离类=マイル/英里 distance_type=2，地面 ground_type=1 芝），跑法=差，智力=1700（系数 0.85，差马各阶段增幅% [16.15, 15.3, 19.55, 20.4]，发动率期望 0.9471），技能点预算 1500。

> **口径标注**：口径 batch5-patches01-06+gallop-2026-12-22：patches01-06 全合并+Gallop实物修正（效果映射21当前/22当前自然减速/31加速、封堵上限随gap线性、减速度hp地板最后、初始跑道1/18道宽/闸；见 il2cpp/gallop-slice/）（含随机10m发动区/领头豁免/冲刺起点修正/S-24子集4键清零；S-13反事实与积蓄/全开为opt-in默认关）+ paramdefine白名单119/119放开、CRN子流配对。本文件（results.json/EXHAUSTIVE.md）为第五批统一重录；第四批基线（有效28/无效61/不能11）仅对照、不得混比。矩阵/优化器第五批重录状态见 DELIVERY.md 第五批章节。

## 证据口径

- 技能条件/效果/持续/冷却以 `data/master-cdn/skill_data.json` 实物为准；成本以 `single_mode_skill_need_point.json` 为准；赛道以 `courses.json` 10602 与 `race_course_set` 对账；增幅 PhaseCoef 与对象类型以 `race-paramdefine.json` `WizLimitBreakBuff` 为准（TargetAbilityTypeArray=[27, 22]，即目标速度27+加速度22两类，与用户转述“3大类”不一致，以实物为准标注；若按“默认仅目标速度类”口径，加速度技收益应再除以约1.15~1.20）。
- 智力系数档位用用户表并与图片复核一致；paramdefine `WizCoefArray` 在1900/2000档与用户表有出入（版本缺口），未混用。技能名取 ura 旧表，无名者标注 id，不编造。
- 社区理论仅作参考并标注 STUB：发动率公式、持续=基础×距离/1000、组合代理叠加。

## 四类距离过滤统计（地面=芝、跑法=差、赛场=东京，仅变 distance_type/代表距离）

| distance_type | 类别 | 代表距离 | 静态相容 | 主要排除 |
|---|---|---:|---:|---|
| 1 | 短距離 | 1200m | 532 | 稀有度非白/金(固有/继承/进化等,不可普通习得) 1005；静态条件不满足:distance_type 205；静态条件不满足:running_style 161；紫技/负面(自身负效果) 94 |
| 2 | マイル/英里 | 1600m | 538 | 稀有度非白/金(固有/继承/进化等,不可普通习得) 1005；静态条件不满足:distance_type 199；静态条件不满足:running_style 158；紫技/负面(自身负效果) 94 |
| 3 | 中距離 | 2000m | 608 | 稀有度非白/金(固有/继承/进化等,不可普通习得) 1005；静态条件不满足:running_style 183；静态条件不满足:distance_type 130；紫技/负面(自身负效果) 94 |
| 4 | 長距離 | 3200m | 562 | 稀有度非白/金(固有/继承/进化等,不可普通习得) 1005；静态条件不满足:running_style 179；静态条件不满足:distance_type 178；紫技/负面(自身负效果) 94 |

默认目标为英里类（distance_type=2，东京芝1600）。静态相容候选经同 group 去重（389 组）后，取含跑法/距离/地面/赛场专项条件者为专项池 **100 个**（稀有度分布 {2: 57, 1: 33, 6: 10}）；通用技 299 组不在本池范围，明示不冒充全集。

## 有效性判定分布

- 能发动但无效：43
- 有效：41
- 不能发动(条件窗口不存在/未满足)：14
- 有效(常驻)：1
- 能发动但无效(常驻无收益)：1

无效/不能发动原因分布（按技能数）：
- 加速未完成打折：16
- 封堵稀释：14
- 条件窗口不存在或本场进程未满足：14
- 发动后用时无改善(位置/封堵/进程稀释)：14
- 放缓PaseDown稀释：8
- 持续期与冲刺错位：7
- 目标速度已达上限：3
- 放缓PaseDown中发动：1
- 常驻属性未转化为用时收益(体力/属性非瓶颈)：1
- 回复溢出：1

## 有效技能 Top15（单技能配对模拟，9 seed 中位，期望值含发动率）

| id | 技能 | 成本 | 发动场次/9 | 触发位置m | Δ用时中位s | 期望Δs | 判定 |
|---|---|---:|---:|---:|---:|---:|---|
| 201033 | 豪風一閃 | 150 | 9 | 355.0 | 0.393 | 0.3722 | 有效 |
| 200681 | マイルの支配者 | 160 | 9 | 210.4 | 0.316 | 0.2993 | 有效 |
| 203791 | (ura无名 id=203791) | 180 | 9 | 671.3 | 0.143 | 0.1354 | 有效 |
| 203041 | トキメキハート | 180 | 9 | 1118.5 | 0.125 | 0.1184 | 有效 |
| 204051 | (ura无名 id=204051) | 180 | 9 | 1103.0 | 0.123 | 0.1165 | 有效 |
| 104001221 | フィナーレの先頭へ | 180 | 9 | 1111.5 | 0.11 | 0.1042 | 有效 |
| 105302111 | 熱血進化ライディング！ | 180 | 9 | 1144.0 | 0.11 | 0.1042 | 有效 |
| 200601 | 乗り換え上手 | 180 | 9 | 1122.2 | 0.092 | 0.0871 | 有效 |
| 204442 | (ura无名 id=204442) | 190 | 9 | 393.0 | 0.085 | 0.0805 | 有效 |
| 204921 | (ura无名 id=204921) | 180 | 9 | 1121.5 | 0.082 | 0.0777 | 有效 |
| 901361 | (ura无名 id=901361) | 200 | 9 | 1067.1 | 0.073 | 0.0691 | 有效 |
| 210321 | 私たちの走る道程 | 200 | 9 | 1449.0 | 0.067 | 0.0635 | 有效 |
| 203591 | (ura无名 id=203591) | 180 | 9 | 1425.4 | 0.063 | 0.0597 | 有效 |
| 200701 | 豪脚 | 160 | 8 | 1247.5 | 0.059 | 0.0559 | 有效 |
| 203541 | (ura无名 id=203541) | 160 | 9 | 1109.1 | 0.059 | 0.0559 | 有效 |

## 无效/不能发动示例（能发动≠有效）

- 203331 (ura无名 id=203331)（成本160，发动9/9，Δ=0.009s）：能发动但无效；原因 ['放缓PaseDown稀释', '封堵稀释']；条件 `running_style==3&phase_firsthalf_random==1&order_rate>=40`
- 901351 (ura无名 id=901351)（成本200，发动9/9，Δ=0.009s）：能发动但无效；原因 ['加速未完成打折', '封堵稀释']；条件 `distance_rate>=50`
- 203552 (ura无名 id=203552)（成本160，发动9/9，Δ=0.007s）：能发动但无效；原因 ['目标速度已达上限']；条件 `distance_type==2&phase_random==1&order_rate>=40`
- 204462 (ura无名 id=204462)（成本160，发动9/9，Δ=0.007s）：能发动但无效；原因 ['放缓PaseDown稀释', '加速未完成打折']；条件 `distance_type==2&phase_laterhalf_random==0&order_rate>=40`
- 201541 差しのコツ◎（成本130，发动9/9，Δ=0.004s）：能发动但无效；原因 ['放缓PaseDown中发动']；条件 `running_style==3`
- 202611 (ura无名 id=202611)（成本180，发动9/9，Δ=0.004s）：能发动但无效；原因 ['放缓PaseDown稀释', '加速未完成打折']；条件 `running_style==3&phase_laterhalf_random==0&order_rate>=40`
- 204431 (ura无名 id=204431)（成本180，发动9/9，Δ=0.004s）：能发动但无效；原因 ['封堵稀释']；条件 `running_style==3&is_lastspurt==1&corner==0`
- 202651 雲蒸竜変（成本180，发动0/9，Δ=0.001s）：能发动但无效(常驻无收益)；原因 ['常驻属性未转化为用时收益(体力/属性非瓶颈)']；条件 `base_speed>=1000&base_power>=1000&distance_type==2@base_speed>=1000&base_power>=1000&distance_type==3`
- 202451 トップギア（成本180，发动9/9，Δ=0.001s）：能发动但无效；原因 ['持续期与冲刺错位', '加速未完成打折', '封堵稀释']；条件 `running_style==3&is_last_straight==1&order>=2&distance_diff_top<=10`
- 204111 (ura无名 id=204111)（成本180，发动9/9，Δ=0.001s）：能发动但无效；原因 ['封堵稀释', '加速未完成打折']；条件 `running_style==2&phase_random==1@running_style==3&phase_random==1`
- 100802211 最速のトップギア（成本180，发动9/9，Δ=0.001s）：能发动但无效；原因 ['持续期与冲刺错位', '加速未完成打折', '封堵稀释']；条件 `running_style==3&is_last_straight==1&order>=2&distance_diff_top<=10`
- 103902111 トップ・オブ・ザ・姫！（成本180，发动9/9，Δ=0.001s）：能发动但无效；原因 ['持续期与冲刺错位', '加速未完成打折', '封堵稀释']；条件 `running_style==3&is_last_straight==1&order>=2&distance_diff_top<=10`
- 200611 昇り龍（成本180，发动0/9，Δ=0.0s）：不能发动(条件窗口不存在/未满足)；原因 ['条件窗口不存在或本场进程未满足']；条件 `running_style==3&is_finalcorner==1&corner!=0&is_behind_in==1&change_order_onetime<0`
- 201051 ギアチェンジ（成本160，发动4/9，Δ=0.0s）：能发动但无效；原因 ['放缓PaseDown稀释']；条件 `distance_type==2&phase_random==1&order_rate<=50`
- 201061 アクセル全開！（成本160，发动5/9，Δ=0.0s）：能发动但无效；原因 ['持续期与冲刺错位', '封堵稀释']；条件 `distance_type==2&distance_rate>=50&change_order_onetime<0`

## 组合搜索（预算1500，代理目标束搜索/贪心 + 引擎配对复核）

- **beam**：成本 1500，代理Δ 1.2038s，引擎配对Δ中位 0.573s（各seed [-1.601, 1.257, 0.852, 0.64, 0.603, 0.573, -1.452, -0.539, -0.389]）；技能：マイルの支配者、豪脚、豪風一閃、姉御肌、トキメキハート、(ura无名 id=203591)、(ura无名 id=203791)、(ura无名 id=204051)、(ura无名 id=204442)
- **greedy**：成本 1390，代理Δ 1.1146s，引擎配对Δ中位 0.686s（各seed [1.199, 0.506, 0.686, 1.012, 0.347, -0.353, -1.618, 0.741, 0.759]）；技能：乗り換え上手、マイルの支配者、豪風一閃、トキメキハート、(ura无名 id=203791)、(ura无名 id=204051)、フィナーレの先頭へ、熱血進化ライディング！

## 继承固有与进化固有

- 池内继承固有 25 个（9xxxxx，成本统一200，原固有配对/持续与效果折扣见 results.json 各技能 inherited_from；全表核对：300/302 原固有有继承版，同条件249/300，持续比中位0.6、效果值比中位0.43）。
- 进化技（rarity=6）专项相容共 143 个，抽样纳入 10 个（优先原技在池/有名/效果量大）；进化条件表 skill_upgrade_condition/description 实物存在（647个进化技能登记），但 upgrade_type/timing_type 语义无代码证据，标注推断；成本无 need_point 记录，用原技成本或推断200并逐项标注 cost_source。

## 按类归纳（同类条件/效果通用规则）

- **随机相位型** ×43：判定分布 {'有效': 24, '能发动但无效': 18, '不能发动(条件窗口不存在/未满足)': 1}
- **顺序/位置型** ×16：判定分布 {'有效': 4, '能发动但无效': 8, '不能发动(条件窗口不存在/未满足)': 4}
- **弯道随机型** ×15：判定分布 {'有效': 5, '不能发动(条件窗口不存在/未满足)': 6, '能发动但无效': 4}
- **距离率型** ×7：判定分布 {'有效': 2, '能发动但无效': 3, '不能发动(条件窗口不存在/未满足)': 2}
- **直线/终直型** ×5：判定分布 {'有效': 2, '能发动但无效': 3}
- **冲刺型** ×3：判定分布 {'有效': 1, '能发动但无效': 1, '不能发动(条件窗口不存在/未满足)': 1}
- **目标速度型** ×3：判定分布 {'有效': 1, '能发动但无效': 2}
- **常驻绿技型** ×3：判定分布 {'有效(常驻)': 1, '能发动但无效': 1, '能发动但无效(常驻无收益)': 1}
- **坡道型** ×3：判定分布 {'有效': 1, '能发动但无效': 2}
- **其他** ×1：判定分布 {'有效': 1}
- **回复型** ×1：判定分布 {'能发动但无效': 1}

## 抽样深度解析（四问：哪里触发/为何可触发/代码判定/同类通用）

### [有效代表] 201033 豪風一閃（普通白/金，直线/终直型，成本150）
- 条件：precondition=`` condition=`distance_type==2&straight_random==1`；效果 [{'type': 27, 'kind': '目标速度', 'value': 0.35, 'wiz_boost_eligible': True}]；判定 有效
- 哪里触发：中位触发位置 355.0m（phase=1，发动9/9场）
- 为何可触发（condition分支 `distance_type==2&straight_random==1`）：distance_type==2→真(静态=2)；straight_random==1→动态判定
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「直线/终直型」类，同类规则见 class_summary
### [能发动但无效代表] 203331 (ura无名 id=203331)（普通白/金，随机相位型，成本160）
- 条件：precondition=`` condition=`running_style==3&phase_firsthalf_random==1&order_rate>=40`；效果 [{'type': 27, 'kind': '目标速度', 'value': 0.35, 'wiz_boost_eligible': True}]；判定 能发动但无效
- 哪里触发：中位触发位置 483.9m（phase=1，发动9/9场）
- 为何可触发（condition分支 `running_style==3&phase_firsthalf_random==1&order_rate>=40`）：running_style==3→真(静态=3)；phase_firsthalf_random==1→动态判定；order_rate>=40→动态判定
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「随机相位型」类，同类规则见 class_summary
### [不能发动代表] 200611 昇り龍（普通白/金，弯道随机型，成本180）
- 条件：precondition=`` condition=`running_style==3&is_finalcorner==1&corner!=0&is_behind_in==1&change_order_onetime<0`；效果 [{'type': 27, 'kind': '目标速度', 'value': 0.35, 'wiz_boost_eligible': True}]；判定 不能发动(条件窗口不存在/未满足)
- 哪里触发：本场进程未触发（窗口不存在或动态条件未满足）
- 为何可触发（condition分支 `running_style==3&is_finalcorner==1&corner!=0&is_behind_in==1&change_order_onetime<0`）：running_style==3→真(静态=3)；is_finalcorner==1→动态判定；corner!=0→动态判定；is_behind_in==1→动态判定；change_order_onetime<0→动态判定
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「弯道随机型」类，同类规则见 class_summary
### [继承固有代表] 901361 (ura无名 id=901361)（继承固有，冲刺型，成本200）
- 条件：precondition=`distance_type==2@distance_type==3` condition=`phase==2&lastspurt==2&order_rate>=40`；效果 [{'type': 22, 'kind': '加速度', 'value': 0.15, 'wiz_boost_eligible': True}]；判定 有效
- 哪里触发：中位触发位置 1067.1m（phase=2，发动9/9场）
- 为何可触发（precondition分支 `distance_type==2`）：distance_type==2→真(静态=2)
- 为何可触发（precondition分支 `distance_type==3`）：distance_type==3→假(静态=2)
- 为何可触发（condition分支 `phase==2&lastspurt==2&order_rate>=40`）：phase==2→动态判定；lastspurt==2→动态判定；order_rate>=40→动态判定
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「冲刺型」类，同类规则见 class_summary
- 继承折扣实物：{'original_id': 101361, 'original_name': None, 'same_condition': True, 'duration_ratio': 0.6, 'effect_values_original': [0.35], 'effect_values_inherited': [0.15]}
### [进化代表] 104001221 フィナーレの先頭へ（进化固有/进化技，随机相位型，成本180）
- 条件：precondition=`` condition=`running_style==3&phase_firsthalf_random==2&order_rate>=40`；效果 [{'type': 31, 'kind': '即时速度', 'value': 0.4, 'wiz_boost_eligible': False}]；判定 有效
- 哪里触发：中位触发位置 1111.5m（phase=2，发动9/9场）
- 为何可触发（condition分支 `running_style==3&phase_firsthalf_random==2&order_rate>=40`）：running_style==3→真(静态=3)；phase_firsthalf_random==2→动态判定；order_rate>=40→动态判定
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「随机相位型」类，同类规则见 class_summary
### [常驻绿技代表] 200034 府中の申し子（普通白/金，常驻绿技型，成本130）
- 条件：precondition=`` condition=`track_id==10006`；效果 [{'type': 2, 'kind': '耐力属性', 'value': 60.0, 'wiz_boost_eligible': False}, {'type': 5, 'kind': '智力属性', 'value': 60.0, 'wiz_boost_eligible': False}, {'type': 1, 'kind': '速度属性', 'value': 60.0, 'wiz_boost_eligible': False}]；判定 有效(常驻)
- 哪里触发：本场进程未触发（窗口不存在或动态条件未满足）
- 为何可触发（condition分支 `track_id==10006`）：track_id==10006→真(静态=10006)
- 代码判定：master实物条件串为判定依据；本地还原判定链（engine/sim.py _check_skills + engine/skills.py eval_condition，非游戏源码）：每tick先查precondition锁存→condition逐项求值(@=OR,&=AND,!=NOT)→发动率抽签(本评估force关闭,期望另乘)→冷却→效果施加；随机位置变量开赛预抽触发点。无IL2CPP代码证据处标注推断。
- 同类通用：属「常驻绿技型」类，同类规则见 class_summary

## 方法与 STUB

- 单技能评估：9人场（逃1先3差3追2）同 seed 配对，焦点差马智力1700，技能以 master-cdn 条件/效果内联注入引擎（绕开引擎旧技能库路径），force 关抽签、期望值乘发动率；判定分能发动/效果生效/产生收益三层。
- STUB：track_id/slope/rotation/up_slope_random(_later_half) 均引擎原生求值（condkeys-v2，exhaustive 不再翻译）；多分支只注入一支；封堵/位置意识/冲刺规划为引擎简化模型，Δ用时为模型内相对量，非真实胜率；组合代理叠加含窗口重叠0.7折扣，终局以引擎配对复核为准；妨害类与通用技不在本池；名称缺失者仅标 id。
- 复现：`python3 exhaustive/exhaustive.py --out-suffix `；自测 `python3 exhaustive/test_exhaustive.py`。明细见 results.json。
