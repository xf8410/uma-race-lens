# STUB 登记表

> 2026-12-22 引擎 P0 修复（依据 `research/CONDITION-KEYS.md` §4/§5#1、`research/OPTIMIZATION-LOOP.md` §3.1）：
> ①随机改时间一致 CRN 子流 `(seed, slot, stream, counter)` 哈希派生（`engine/rng.py`），加技能不扰动他人随机流；
> ②条件编码错位修复：`track_id`=race_track_id、`slope` 下坡=2、`phase_firsthalf/laterhalf/firstquarter`=阶段号、
> 随机点按条件值选区间且跨点 tick 暴露实际值（其余 tick 哨兵 -1）；
> ③`is_activate_other_skill_detail` 分支历史实现（冷却/precondition 锁存/发动次数均每分支一份）。
> 修复改变全部随机抽取与部分技能发动，历史配对 Δ/黄金快照须重录，不得与修复前结果混比。
> 仍属推断、待代码复核者登记为 S-18/S-19。
>
> 2026-12-22 条件键补齐批次（详见 `engine/CONDITION-KEYS-UPDATE.md`）：
> 未支持 76 键/410 项中补齐 65 键/350 项（技能/名次历史、空间计时、静态/构成、
> 随机区/概率门），剩余 11 键/60 项语义未知保持 stub（S-24）；
> 恒定桩 6 键（season/is_move_lane/blocked_side_continuetime/
> infront/behind_near_lane_time/overtake_target_time）改真实现或配置输入；
> `order_rate` 改名次取整口径（S-20）。推断口径登记 S-20~S-23。
> 历史穷举/验证/配对结果因 order_rate 与新键发动变化须重录，不得混比。
>
> 2026-12-22 变道速度对账（详见 `engine/LANE-SPEED-RECONCILE.md`）：0.6 是
> IL2CPP `LANE_MOVE_SPEED_MAX` 的 clamp 上限（道宽/s，现行数据永不触顶），
> 与引擎旧恒定 0.35m/s 非同一量；变道速度改 paramdefine 公式三段式，
> type28 改速度补正。demo 全场平均 −0.725s（seed42），主导项为向内方向
> 补正与 S-06 目标跑道简化的交互，非 0.6 上限。历史结果须重录、不得混比。

> 2026-12-22 STUB 逐项清零（详见 `engine/STUB-CLEARANCE.md`）：主引擎未改
> （子任务 A 冻结哈希重跑基线），清零项写成独立补丁 `engine/patches/01..03-*.patch`
> 待协调者顺序合并后重跑基线。S-05/S-08/S-16 补丁清零；S-07/S-09/S-14/S-17
> 部分（残余见报告）；S-24 的 11 键无证据未猜实现。各行状态已标注日期。

> 2026-12-22 第五批合并（详见 `engine/PATCH-MERGE-5-04-06.md`、`DELIVERY.md` 第五批）：
> patches01-06 已全部合并进主引擎（01-03 此前、04-06 本批），paramdefine 白名单
> 119/119 放开。S-10 随机10m区、S-15 冲刺起点、S-24 子集4键默认清零；
> S-02 领头豁免默认开（toggle 可恢复旧口径）；S-13 反事实、积蓄/全开为 opt-in
> 默认关；S-24 仍阻塞5键/33项未猜实现。第五批口径 `batch5-patches01-06-2026-12-22`，
> 历史基线不得混比。

> 2026-12-22 第五批 Gallop 实物修正（`il2cpp/gallop-slice/`，冲突以 Gallop 为准）：
> 效果映射 21=当前速度/22=当前速度(自然减速)/31=加速度（旧三处全错）；
> 封堵上限随 gap 线性 0.988→1.0（CalcMaxSpeedBlock）；减速度 hp 地板最后施加
> （CalcDeclPerSec）；初始跑道每闸 1/18 道宽（CalcInitialLane，赛场 extra 经 cfg）。
> 口径 `batch5-patches01-06+gallop-2026-12-22`，历史基线不得混比。

## 来源等级（2026-12-22 用户证据纪律：以游戏代码/资源实物为准，社区理论只参考，冲突以代码为准）

- **A 代码实物**：paramdefine / master / CDN 资源直接数值（引擎运行时优先读 data/ 实物文件）
- **B 理论公式+代码常数吻合**：公式结构来自《大赛理论5.1》，常数在 paramdefine 找到对应字段
- **C 理论 only**：仅社区理论，无代码实物佐证
- **D 自创估算/STUB**：无来源占位，见下表

已按 A/B 级实物校准：基准速度20/2000/1000、跑法阶段系数、加速度系数、减速度、位置意识全部数值
（PaseDown 0.915/0.945、区间、成功率PerVal 20/20/15）、焦躁区间/退出/跑法概率、HP系数与消耗常数、
冲刺常数、技能发动率(100/9000/保底20)、持续/冷却距离缩放(/1000)、地面修正、智力Buff
PhaseCoef+WizCoefArray+目标类型[27,22]、下坡模式常数、变道加成常数(0.0002/0.5)、变道速度公式(laneMoveSpeedBase/Add/PowCoef/OutCoef、
laneMoveAccelMoveSpeedBaseCoef + IL2CPP LANE_MOVE_SPEED_MAX=0.6 道宽/s clamp，
定案见 engine/LANE-SPEED-RECONCILE.md)。
**冲突修正**：智力系数用户表 1900:1.0/2000:1.01 与 paramdefine WizCoefArray（0.95/1.0）冲突，
已改以代码表为准；其余档位两表一致。
C 级（理论 only，待代码确认）：距离适性系数表、焦躁率公式结构、赛段随机公式结构、冲刺候选选择法、
最小速度公式结构、技能效果类型映射中除 27/22 外的部分。

未知/简化机制统一登记：占位值 / 来源 / 替换条件。运行时命中的 STUB 会出现在结果 `meta.stub_hits`。

| 编号 | 机制 | 当前占位 | 来源 | 替换条件 |
|---|---|---|---|---|
| S-01 | 无赛道几何兜底 | 内置东京芝1600简化分段，非1600按比例缩放，`course_stub=true` | 手写近似 courses.json 10602 | data/courses.json 到位后自动优先（已到位140条，兜底仅在查不到时触发） 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-02 | 位置意识标杆 | 当前领头=标杆；判定冷却简化为2s间隔、退出后1s | 理论5.1 §14（1.5周年后动态标杆规则未完全公开） | 还原代码确认 PaseMakerChange* 字段语义后替换 【2026-12-22 状态：仍阻塞，见 engine/STUB-CLEARANCE.md】 |
| S-03 | 放缓时体力消耗倍率0.6 | 直接乘入 hp 消耗 | paramdefine HpDecRateBasePositionKeepPaseDown=0.6，语义待确认（POSITION-KEEP-OFFICIAL.md） | 代码还原确认语义 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-04 | 先行距离区间下限3.0不乘距离系数、上限5.0乘 | 按理论表字面实现 | 理论5.1 §14 表格（差/追上下限均乘） | 代码确认 PositionKeepPaseUpDownDistanceDiffMaxCoef=0.5 语义 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-05 | 坡度数值/下坡模式 | 坡度恒定1.5%；下坡模式已按代码常数实现判定/退出/hp×0.4，仅坡度数值缺实物 | courses.json 只有坡段位置无坡度；公式来自理论5.1 | race-courseparam.json 解析出坡度后接入 【2026-12-22 状态：补丁清零(01,待合并)，见 engine/STUB-CLEARANCE.md】 |
| S-06 | 变道/封堵/外道距离损失 | 横向1维 lane(m)；前方2m+横向<0.97m 封堵、速度上限取前马×0.994；弯道外道损失0.15%/m lane；目标跑道简化（封堵±1m、无封堵每tick内移0.02m）、初始lane=闸位-1m。**变道速度已定案修正（2026-12-22，engine/LANE-SPEED-RECONCILE.md）**：目标=0.02×(0.3+0.001×力量)×补正 道宽/s（paramdefine laneMoveSpeed*）、当前速度以0.03道宽/s²爬升、实际=clamp(当前+type28技能补正,0,0.6)×方向补正（向内1+道宽位置）×11.25；旧恒定0.35m/s弃用，0.6为IL2CPP LANE_MOVE_SPEED_MAX（道宽/s，现行数据永不触顶）。残余近似：起步补正以phase<2代首个变道检查点、最大道宽以18m代理、名次补正0.01为C级 | Block/laneMoveSpeed* 参数 + IL2CPP常数 + 理论5.1 §11；目标跑道部分为简化 | 还原目标跑道三模式+MoveLanePoint数据后替换残余近似，并重测成绩影响；历史结果与修正后不得混比 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-07 | 技能效果类型映射 | 1-5属性、9回复、21/27目标速度、22加速度、28变道、31即时速度，值/10000；其余 no-op 记 stub_hits | 本地报告无现成表，按 skill_data 数值分布推断；27/22 已被 paramdefine WizLimitBreakBuff.TargetAbilityTypeArray=[27,22] 实证 | 技能描述文本或代码枚举确认其余类型（8/10/13/14/29/32/35/37/38/41/42/48-50/501-503） 【2026-12-22 状态：部分(02)，见 engine/STUB-CLEARANCE.md】 |
| S-08 | 即时速度(31) | 发动瞬间 vel+=value | 理论5.1：实际为持续期内的当前速度补正 | 确认持续语义后改为 modifier 【2026-12-22 状态：补丁清零(02,待合并)，见 engine/STUB-CLEARANCE.md】 |
| S-09 | 技能目标类型 target_type≠1 | 一律作用于全体对手 | target_type 枚举未确认（1=自身占绝大多数） | 主数据/代码确认枚举 【2026-12-22 状态：部分(02)，见 engine/STUB-CLEARANCE.md】 |
| S-10 | 随机位置条件 | 开赛按(技能,分支,变量,条件值)预抽触发点：值选区间（phase_*_random 值=阶段号、corner_random 值=弯道号[推断]、distance_rate_after_random 值=距离率下限[推断]），跨点一帧暴露实际值、其余帧哨兵 -1；对应段缺失时全程均匀并记 `stub_hits:random-point-fallback:*`。2026-12-22 扩表：up_slope_random(_later_half)/last_straight_random/phase_{first,latter}_half_straight_random（值=阶段号[推断]，依赖 segments 直线粒度，如东京 phase1 后半无直线段则 fallback） | 理论5.1 §5 + master-cdn 全量值分布（CONDITION-KEYS §4.1） | 逐帧数据/代码确认区间与值语义 【2026-12-22 状态：仍阻塞，见 engine/STUB-CLEARANCE.md】 |
| S-11 | 1马身 | 2.5m | 社区惯例 | 代码确认 bashin 换算 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-12 | 智力突破Buff | 增幅=PhaseCoef(跑法,阶段)×WizMultiply(智力)；PhaseCoef/目标类型[27,22]取 paramdefine WizLimitBreakBuff；WizMultiply 用 paramdefine WizCoefArray 阶梯表（阈值按 wiz-1199 对齐，推断）；用户档位表1900/2000与代码冲突已弃用该两档；阶段映射 前期/中期/末期/最终=phase0/1/2/3；用户称"3大类技能"与参数表2类不一致，默认[27,22]可配 `wiz_buff_types`；继承固有排除（SkillSelectionRule）未实现 | paramdefine 实测 + 用户表（1700逃22.1%等逐项吻合） | 协调者完整表/图标类别确认后校准；注意 paramdefine WizCoefArray 阈值表与用户档位不完全一致（1900档），以用户表为准待核 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-13 | 技能收益估算 benefit_m | 目标速度:value×持续×利用率（放缓稀释0.3/加速未完成0.6/封堵0.5）；加速度:min(½at²,速度余量×持续)；回复不折米 | 自创估算模型，目的区分能发动/有效/有收益三层 | 逐帧验证数据校准，或改反事实重跑（关技能对比） 【2026-12-22 状态：仍阻塞，见 engine/STUB-CLEARANCE.md】 |
| S-14 | 未实现机制 | 取位争夺/取位调整/持久力温存/领先确保/耐力比拼/同位竞争效果（计数 compete_fight_count 已按 CompeteFight 参数实现，速度/体力效果未接入）/积蓄脚力/全开冲刺、并道加成、场地适性、跑法适性、干劲修正、技能等级数值缩放（ability_value_level_usage） | 理论5.1 有公式但本版未接入 | 按优先级逐个接入（paramdefine 均有对应参数组） 【2026-12-22 状态：部分(03)，见 engine/STUB-CLEARANCE.md】 |
| S-15 | 冲刺规划 | 按理论候选档位法；hp 估算忽略加速过程、按终点前60m耗尽 | 理论5.1 §4.2 | 逐帧验证数据校准 【2026-12-22 状态：仍阻塞，见 engine/STUB-CLEARANCE.md】 |
| S-16 | 绿技能/被动 | 属性类效果开赛直接结算，不查条件（2026-12-22 补齐的 rotation/weather/post_number/running_style_count_* 等静态键多出现在绿技能上，ctx 已可求值但被动结算仍不查条件，故对绿技能尚不生效） | 简化 | 条件型绿技能需查 ground/distance/style 后结算 【2026-12-22 状态：补丁清零(02,待合并)，见 engine/STUB-CLEARANCE.md】 |
| S-17 | 距离适性默认值 | 未提供时 A；场地适性未实现（默认A等效） | 理论5.1 适性系数表 | 输入补齐后自动生效 【2026-12-22 状态：部分(03)，见 engine/STUB-CLEARANCE.md】 |
| S-18 | 分支历史/阶段号区外值[推断] | `is_activate_other_skill_detail==n` = 本技能分支 n 已发动（174 次全在 condition_2 值1、2 次全在 condition_3 值2 的对应关系）；`phase_firsthalf/laterhalf/firstquarter` 区外返回 -1；集合值条件 `==` 为成员判定 | master-cdn skill_data 全量分布（CONDITION-KEYS §4.4/§5#1），强证据但非代码实证 | IL2CPP 条件枚举/求值代码复核后转正或修正 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-19 | CRN 子流键控 | 随机量按 (seed, 出场槽位 slot, stream, counter) 哈希派生；slot=horses 列表下标，配对臂间对手槽位须恒定；技能抽签/触发点按 skill_id 键控（内联无 id 按 name，同名内联技能共享抽签）。CRN 服务于配对评估方差削减，不声称复刻游戏 RNG 序列 | OPTIMIZATION-LOOP §3.1 设计（借 island 时间一致 CRN） | 对手池/评估协议落地时登记 slot 约定；游戏 RNG 还原后另议 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-20 | order_rate 取整 | 条件百分比 V 先四舍五入（.5 向上）转名次阈值 R=⌊V/100×N+0.5⌋，再以 order 与 R 按原运算符比较（skills.OrderRate）；cfg `order_rate_mode="continuous"` 可切回旧连续口径。order_rate_{in,out}XX_continue 共用同一阈值 | 《大赛理论5.1》经 SKILL-CONDITION-DICTIONARY 转述（9人 >50 即 ≥6名，字典标 high）；paramdefine 全字段检索无 OrderRate 相关参数，游戏代码未证实（C 级） | IL2CPP 条件求值代码/逐帧数据复核；若证伪切 continuous 并重录结果 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-21 | 名次/空间历史计数口径 | change_order_up_*=区段入口名次−区段内最佳名次（净提升，单调）；order_rate_*_continue=开赛5秒宽限后始终在内/外（out 类对称推断）；activate_count_* 分桶 start=phase0/middle=phase1/end_after=phase≥2/later_half=distance_rate≥50/heal=含type9；空间计时阈值取 paramdefine Block/Near/Surrounded/CompeteFight/Skill 组，横向归一化值×11.25 换算 lane(m)（Near 0.1667→1.875m、InfrontNearLane 0.0556→0.625m 与理论马宽吻合）；compete_fight_count 只计数不施效果；is_surrounded 三方向映射、visiblehorse 前方20m（visibleDistance 实物）、is_move_lane 方向编码与0.1m阈值均为推断 | paramdefine 实物数值（A）+ 键名/共现推断（C）；continue 前5秒不计为理论5.1 转述 | 代码枚举/逐帧数据逐项复核 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-22 | 静态键推断定义 | is_basis_distance=距离为400m倍数；is_abroad=track_id≥10101；furlong=已跑浪数段⌊pos/200⌋+1（技能链 203061→203071→101201 共现证据，段号偏移待核）；rotation=race_course_set.turn（1右/2左）；corner_count=弯道段数；running_style_count_same 含自身、same_rate 含自身占比；same_skill_horse_count 含自身；is_goodstart=start_delay≤GoodStartTime(0.05)；running_style_equal_popularity_one 按字面。weather/season/time/grade/is_dirtgrade/fan_count/is_exist_chara_id/activate_count_all_team 无输入时不提供键（stub_hits 暴露，不猜默认；grade/is_dirtgrade 可由 cfg.race_id 查 race.json，草地 is_dirtgrade=0） | master 实物字段（race_course_set/race/race_track）+ 共现推断 | 代码/赛道数据复核；配置输入由调用方补齐 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-23 | random_lot(_shared) 概率门 | roll∈[0,100) 开赛预抽（CRN 子流按 skill_key 键控，shared 全分支共享、lot 每分支独立），roll<条件值时 == 项成立（集合成员判定暴露通过阈值）；值域仅 ==15/30/50/60 | master-cdn 值分布 + popularity 分支共现推断（C） | 代码复核抽选时机与比较方向 【2026-12-22 状态：部分，见 engine/STUB-CLEARANCE.md】 |
| S-24 | 剩余未支持条件键（11键/60项） | 求值恒 False + `stub_hits:cond-var:*`：is_behind_in(16)、lane_type(12)、run_at_full_speed_random(11)、distance_diff_top_float(5，单位未知)、straight_front_type(4)、is_used_skill_id_with_detail_one(3)、behind_near_lane_time_set1(2，paramdefine BehindNearParamArray 为候选线索)、remain_distance_viewer_id(2)、is_run_at_full_speed(2)、is_popularity_top_character_activate_advantage_skill(2，==-1 编码未知)、activate_count_param_skill(1)。禁止猜实现 | research/CONDITION-KEYS.md §5 待代码清单 | IL2CPP 条件枚举/求值代码到手后逐个实现 【2026-12-22 状态：仍阻塞(未猜实现)，见 engine/STUB-CLEARANCE.md】 |
