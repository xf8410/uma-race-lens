# STUB 剩余阻塞项推进报告（第五批子任务 B，2026-12-22）

> 协调约束：主引擎刚合并 patches 01–03 且基线重录并行中，本批**未改
> 主引擎任何 `engine/*.py`**（合并后哈希与开工/收工逐一相同，见 §5）。
> 推进项写成顺序补丁 `engine/patches/04..06-*.patch`（含新增测试），
> 已在 /tmp 干净副本 `git apply --check` 逐个通过、顺序应用后全量
> 测试 31/31 通过。协调者合并后**必须重跑基线**，历史结果不得混比。
> 证据纪律：A=代码/paramdefine/master 实物，B=理论公式+代码常数吻合，
> C=社区理论 only，D=自创/STUB。无证据不猜实现（尤其 S-24 剩余键）；
> 证据不足但公式骨架齐全者只做 **opt-in（默认关）**，不污染默认口径。

状态口径：**补丁清零/推进**=补丁合并后默认生效；**opt-in**=cfg 启用才
生效、默认结果不变；**部分**=残余明确；**仍阻塞**=缺代码/数据证据。

本批新证据来源（此前未交叉使用者）：master-cdn.mdb `text_data`
category47/48 技能名/描述对 S-24 全部 11 键逐项核对；理论文本
`race-theory-5.1.txt` 随机发动区/并道/视野/固定模式章节细读。

## 1. 优先阻塞项逐项

### S-02 位置意识标杆 — 部分推进（04，领头豁免）

- 旧实现缺陷：标杆=当前领头，但非逃领头（先/差/追）对自身 gap=0
  小于距离带下限，必进 pasedown 自我放缓；无逃时先行领头同理，
  与理论「幸运先不会进入放缓」「先马超越逃马成为新标杆后不立刻
  放缓」（理论5.1 §14）直接冲突。
- 补丁：领头自身不判定 paceup/pasedown、成为领头时退出该两模式。
  `cfg leader_pasedown_exempt=False` 可恢复旧口径做敏感性对照。
- **影响量级警告**：demo（东京1600 seed42，先行全程领头）平均用时
  77.613→76.674s（−0.939s）；消融归因：领头豁免 −0.860s、并道
  −0.077s、冲刺起点修正/随机区等合计约 −0.002s。豁免是本批最大
  影响项，其正确性取决于标杆更换时机——若真实规则要求领头领先
  标杆达某距离/计数才更换，豁免生效过早。合并前建议协调者用
  toggle 跑一轮对照再定默认。
- 仍阻塞：`PaseMakerChangeForwardRunningStyleRange=10` /
  `MostForwardStyleRange=10` / `TopHorseNotMostForwardStyleCount=2`
  【A 数值】语义未定案（候选读法：更换需非最前跑法马在标杆前方
  达 2 匹、或领先距离达 10m，均无代码体佐证，IL2CPP 切片仅
  `HorsePaseMakerCalculatorNull`）。参数已登记进 params 合并表
  备查，引擎未使用。幸运先初始选定随机性亦未建模（现为领头者）。

### S-10 随机位置条件 — 补丁推进（04，10m 发动区）

- 理论5.1 §技能5 明言：随机发动类在要求范围内选**一段 10m 区间**
  为发动区，区内且满足其他条件可发动。旧实现为单点跨帧暴露，
  复合条件（如随机区+名次）窗口被压到 1 tick，系统性低估发动。
- 补丁 `_draw_random_zones`：区长 10m、区内暴露实际值；
  straight/corner/slope 先**等概率选段**（与长度无关，坡段理论称
  已验证）再段内选区；`corner_random==N` 多圈只取最后一圈同号
  弯道；`all_corner_random` 按理论算法至多 4 区（逐区等概率选
  候选弯道→选区→剩余段保留、之前弯道排除）；`phase_corner_random`
  弯道视为整体、选段概率与段长成正比（与 all_corner 区别为理论
  明言）。CRN 键控不变（counter 0 选段/1 区始/10+ 逐区）。
- 残余：理论为 C 级（无代码体）；`up_slope_random_later_half` 的
  后半程截段选段口径、`phase_corner` 区跨段溢出处理为近似；
  `distance_rate_after_random` 值=距离率下限仍为推断。

### S-13 benefit 估算 — opt-in 反事实口径（05）

- 补丁：`cfg benefit_mode="counterfactual"` 时对每匹马每个技能做
  去技能重跑（同 seed/配置，CRN 子流使其他随机量不变），
  `counterfactual_benefit_sec`=无技能用时−有技能用时，
  附 `counterfactual_rank_gain`。默认 estimate 口径与结果不变
  （测试断言 rankings 全等）。成本 1+Σ技能数 次全场重跑。
- 模型内校准实验（demo seed42，触发技能 n=5）：benefit_m 与反事实
  秒相关 0.73；1 例 benefit_m>0 但反事实=0（终盘加速未完成型，
  估算打折仍给正值）；逃A 技能 10091 反事实 +2.781s 远超
  benefit_m 2.32m 折算，系放缓解除等进程耦合估算未计入。
  结论：benefit_m 只宜做粗筛，定量比较应使用反事实口径；
  反事实仍是模型内真值，非真实比赛校准。

### S-15 冲刺规划 — 补丁推进（04，60m 错位修正）

- 旧实现内部不一致：候选方程按 budget=remain−60 解冲刺长 L，
  起点却取 dist−L，使最大冲刺被人为延迟 60m（demo 全场 start
  ≈1127m=终盘入口+60），且实际体力消耗比方程多 60×c_pre。
  理论明言体力足够时**立刻**最大冲刺。
- 补丁自洽口径：budget 内冲刺长 Lsp 满足
  c_pre·(budget−Lsp)+c_spurt·Lsp=hp，起点=pos+(budget−Lsp)，
  总长 L=Lsp+60（末 60m 为耗尽滑行段，估计用时按冲刺速度计）；
  hp 足够以 vmax 跑完 budget 时起点=pos、max_spurt=True。
  「忽略加速、终点前 60m 耗尽」是游戏自身口径（理论+paramdefine
  `LastSpurtDistanceGoalBuffer=60`），非引擎近似，保留。
- 残余：候选估计用时公式细节（末 60m 速度口径）无代码证实；
  `lastSpurtDistanceMaxFromGoal=100` 语义未知未使用；
  hp 消耗模型本身的逐帧校准仍缺。

### S-24 未支持 11 键/60 项 — 4 键清零 + 2 键 opt-in + 5 键仍阻塞

逐项以技能描述（text_data）+数值分布+paramdefine 交叉核对后：

| 键（项） | 状态 | 依据 |
|---|---|---|
| `distance_diff_top_float<=25`（5） | **清零（04）** | 描述全为「先頭か先頭から1バ身以内」；1马身=2.5m（S-11）⇒ 单位 0.1m、ctx=(领头差)×10【A/B】 |
| `straight_front_type==2`（4） | **清零（04）** | 描述全为「向正面」；courses.json 直線2=对侧直线、直線1=正面（含跨圈），ctx=当前直线编号、非直线 0。IL2CPP `CourseStraight.frontType` 字段存在、枚举体不在切片，编号映射强推断【B/C】 |
| `behind_near_lane_time_set1>=1`（2） | **清零（04）** | paramdefine `BehindNearParamArray=[{Distance:5, LaneDistance:0.15}]`【A】；set1=首项、对象取名前后1名与 behind_near 同构计时【推断】 |
| `is_used_skill_id_with_detail_one==204452`（3） | **清零（04）** | 204452「聖女の試練」分支1=速度+0.35/分支2=速度−0.15，描述「速度を上げている」指向分支1；ctx=已发动 detail==1 的技能 id 集合。注：204452 中盘发动、条件多在终盘，故为「曾发动」非「效果持续中」【A/B】 |
| `run_at_full_speed_random==1`（11） | **opt-in（06）** | 描述全为「全開スパート中どこかで」；依赖全开机制，`cfg extra_spurt=True` 时进入全开抽 10m 区暴露，默认关时永不发动（同旧 stub） |
| `is_run_at_full_speed==1`（2） | **opt-in（06）** | 描述「全開スパート発動時」；ctx=全开状态布尔，默认关恒 0 |
| `is_behind_in==1`（16） | 仍阻塞 | 描述全为「外から追い抜いて」且全与 `change_order_onetime<0` 共现：语义收窄为「自外侧超越」状态，但横向差阈值/判定对象（被超越马）无参数或代码证据，不猜阈值 |
| `lane_type==0`（12） | 仍阻塞 | 描述全为「内ラチ側」：0=内侧区域已定性，`CalcLane(laneDistance)` 仅 extern 声明、区域阈值（道宽分数）未知，不猜 |
| `remain_distance_viewer_id` 800–850（2） | 仍阻塞 | 与 `is_exist_chara_id==1002` 联用、目标为指定角色；viewer_id 指向（指定角色/镜头焦点）未证实，1 技能 |
| `is_popularity_top_character_activate_advantage_skill==-1`（2） | 仍阻塞 | 描述「1番人気がスキルを発動すると」；==-1 编码（事件哨兵/帧计数）未知 |
| `activate_count_param_skill>=7`（1） | 仍阻塞 | 描述「能力を引き出すスキルを7回以上」；master 中 skill_category=0 与属性类（绿）技能高度重合（204/229），但计数口径（所持数/发动数/生效数）未证实 |

合计：默认清零 14 项、opt-in 13 项、仍阻塞 33 项（5 键）。

## 2. 部分项残余推进

### S-06 变道/封堵/外道 — 部分推进（04 并道 + 06 视野）

- **并道加成清零（04）**：理论明言随机量「只在比赛开始时随机
  1 次」（纠正上一批「刷新时机未证实」），参数与 paramdefine
  逐值吻合（阈值 0.12 道宽、跑法加成 0.02/0.01/0.01/0.03、
  Random(0.1)）【B】。仅序盘、lane>0.12 道宽且内侧开放时计入
  目标速度；「内侧开放」操作化为前后 3m 内无马在内侧 1马宽以外
  【推断，待代码复核】。demo 消融贡献 −0.077s 平均。
- **视野锥（06）**：`visiblehorse` 改理论视野公式（前后距离≤视野
  距离且横向≤((距离/视野)×11.5+2)/2 马宽，双向），旧版仅前方
  20m 计数。视野距离=visibleDistance 20m+type8 补正【B/C】。
- 仍残余：目标跑道三模式（通常/固定/超越候选评分，理论有详细
  规则但与封堵/变道速度强耦合，本批未动以免与基线重录叠加
  不可归因变化）、MoveLanePoint/最大道宽实物、封堵横向收窄、
  弯道外道损失 0.15%/m 简化、初始 lane=闸位−1m。

### S-07 效果类型 — 部分推进（04 type35 + 06 type48 opt-in）

- type35（危険回避/シックスセンス，值 0.5）：固定目标跑道至
  0.5 道宽=5.625m（理论固定模式明言，描述「バ場の真ん中」）【B/C】。
- type48（伸見，0.1–0.4）：opt-in 全开时作为专用加速，抑制比按
  理论两点拟合 0.15×(2000/距离)^0.85（2000m 约15%/2400m 约
  12.5%），`cfg extra_skill_accel_ratio` 可覆盖【C 拟合】。
- 仍未实现：14 出闸延迟增（850/1000，量级与 startDelayMax 0.1s
  相容但缩放未证实）、37 强制发动稀有技能（需技能池抽选规则）、
  41 强制全场シンパシー、49 固有再发动、50 人气条件无视
  （需条件改写层）。均保持 stub_hits 暴露。

### S-09 target_type — 部分推进（06 target4）

- target4「目を付けた」（tv 恒 18）：定为视野锥内马（上限 18）。
  依据：八方にらみ射程随视野绿技能提升（理论 §视野），与独占力
  target9「前方最近 18 人」的区别正在于此【B/C】。妨害不作用
  队友的既有过滤保留。
- 残余：11 团队含/除自身（描述两种并存、字段结构全同，无区分
  字段）、23 已发动回复者选择规则（现最近近似+stub 标注）。

### S-14 未实现机制 — 并道清零，积蓄/全开 opt-in（06）

- **积蓄脚力（opt-in `conserve_power`）**：力量（机制属性）>1200、
  每 1.5s 检查，放缓+6.7/通常+4.2（×跑法系数 1/0.75/1/0.7）、
  领头竞争×0.95/焦躁×0.8 且活动系数 0.98/0.8，冲刺开始释放
  加速度 0.001·sqrt((力量−1200)·130)·跑法距离系数·活动系数，
  常数全 paramdefine 实物【B】。未定案：积蓄量标度与释放持续
  （理论观察约 3s；实现以 % 封顶 100、持续=3s×量%×距离系数、
  阈值 0.2s 不释放），故默认关。
- **全开冲刺（opt-in `extra_spurt`）**：速度>2000、终盘达最大
  冲刺后进入，解放上限=冲刺速度+foundation（2001→1.0、
  3000→2.0 线性插值【推断】，与理论「2100 速无人达上限」相容）；
  加速抑制 0.068×力量加速度/(距离/1000)^1.5【B】，普通加速/
  积蓄脚力在全开段不生效（理论明言独立系统）。体力额外消耗
  无公式，仅经速度升高自然增加。默认关。
- 仍残余：取位调整触发概率（默认关的确定性近似不变）、
  持久力温存「完赛所需体力」粗估、耐力比拼随机系数与力量关系。

## 3. 其余逐项状态（S-01~S-24 全表更新）

| 编号 | 状态（2026-12-22 本批后） | 变化/残余 |
|---|---|---|
| S-01 无几何兜底 | 部分 | 不变（11202 无官方分段） |
| S-02 标杆 | **部分推进（04）** | 领头豁免+toggle；更换规则 10/10/2 仍阻塞，影响量级见 §1 |
| S-03 放缓体力倍率 0.6 | 部分 | 不变 |
| S-04 先行距离带 | 部分 | 不变 |
| S-05 坡度数值 | 已合并清零（01） | 不变 |
| S-06 变道/封堵/外道 | **部分推进（04/06）** | 并道清零、视野锥；目标跑道三模式等残余 |
| S-07 效果类型 | **部分推进（04/06）** | type35 清零、48 opt-in；14/37/41/49/50 残余 |
| S-08 即时速度 | 已合并清零（02） | 不变 |
| S-09 target_type | **部分推进（06）** | target4=视野内；11/23 残余 |
| S-10 随机位置 | **补丁推进（04）** | 10m 区/all_corner 4区/最后一圈/phase_corner 加权；C 级残余 |
| S-11 1马身=2.5m | 部分 | 不变（distance_diff_top_float 单位与之互证） |
| S-12 智力突破 Buff | 部分 | 不变 |
| S-13 benefit | **opt-in 反事实（05）** | 默认估算不变；定量比较用反事实，校准实验见 §1 |
| S-14 未实现机制 | **部分推进（04/06）** | 并道清零；积蓄/全开 opt-in；取位调整概率残余 |
| S-15 冲刺规划 | **补丁推进（04）** | 60m 错位修正、立刻最大冲刺；估计细节残余 |
| S-16 绿技能条件 | 已合并清零（02） | 不变 |
| S-17 适性默认值 | 部分 | 不变 |
| S-18 分支历史/阶段号 | 部分 | 不变 |
| S-19 CRN 子流 | 部分 | 不变（新随机量均独立子流键控） |
| S-20 order_rate 取整 | 部分 | 不变 |
| S-21 名次/空间口径 | 部分推进（06） | visiblehorse 视野锥公式；其余推断口径不变 |
| S-22 静态键推断 | 部分 | 不变 |
| S-23 random_lot | 部分 | 不变 |
| S-24 未支持键 | **部分推进（04/06）** | 4键清零+2键opt-in+5键/33项仍阻塞（未猜实现） |

## 4. 补丁清单、合并顺序与影响

| 补丁 | 内容 | 改动文件 |
|---|---|---|
| `04-random-zones-s24subset-forcein-fixedlane-spurt-leader-*.patch` | S-10/S-24子集/S-14并道/S-07 type35/S-15/S-02 | course/params/skills/sim/tests |
| `05-counterfactual-benefit-S13.patch` | S-13 opt-in 反事实 | sim/tests |
| `06-extra-conserve-optin-vision-target4-*.patch` | S-14积蓄/全开opt-in、S-24全开两键、S-09 target4、视野锥 | params/skills/sim/tests |

顺序应用 04→05→06。应用后哈希：course.py `3a6ebfa9…`、
params.py `e7e006c0…`、sim.py `f3cbfba4…`、skills.py `6a621d4a…`、
tests `833334a0…`（rng/wizbuff/__init__ 不变）。
默认口径变化（04+06 的 target4/视野）：随机区发动窗口、4 个新
条件键、并道、type35、冲刺起点、领头豁免、视野计数/target4——
**基线与全部历史配对/穷举/矩阵结果须重录，不得混比**。
05 与 06 的 opt-in 部分默认不改变结果（05 有测试断言；06 默认关
时全开两键不发动、同旧 stub，rankings 新增 extra_spurt/
conserve_released 布尔字段恒 False）。

## 5. 主引擎未改证明与测试

开工与收工主引擎哈希一致：sim.py
`bd9f155adc284a543017330ae103e83229890e29cd83279780f5c837660a5e66`、
skills.py `5ee80fc8…`、course.py `618f41f9…`、params.py
`7b4a961e…`（即 patches 01–03 合并后状态）。本批仅新增
`engine/STUB-CLEARANCE2.md` 与 `engine/patches/04..06-*.patch`；
未改 STUBS.md/DELIVERY.md（状态更新以本文件为准，协调者合并时
同步 STUBS 行）。

测试：/tmp 干净副本顺序应用 04+05+06 后
`python3 tests/test_engine.py` 全过（31 个，含新增 8 个：
test_random_zones_10m_and_all_corner、test_s24_subset_keys、
test_force_in_move_and_fixed_lane、test_spurt_immediate_max_and_buffer、
test_leader_never_pasedown、test_counterfactual_benefit_mode、
test_extra_spurt_and_conserve_optin、test_vision_cone_and_target4）。
