# 条件键补全：50 未实装键接入（2026-12-27，阶段版）

依据审计报告 CONDITION-KEYS-AUDIT-20261227（138 键、88 已实装、
50 未实装、2 值域已死）。本分支把 50 键 + 2 值域键全部接入引擎，
按开关组分层：语义实证组默认开、推断未核实组候选默认关。
CI 被账单挡，本地同口径实跑，待 2027-01-01 补 CI。

## 开关组与默认口径

`skills.CONDITION_KEY_GROUPS` 共 12 组，`condition_keys` 参数
（基础/实验求解器同名）控制；空集复现旧口径（键未知判假、
change_order 旧符号）供消融对照。

默认开（语义实证）：change_order_sign、slope_keys、counters、
spatial_keys、course_meta。
候选默认关（推断未核实）：is_behind_in、lastspurt_full、
other_advantage、start_flags、order_rate_continue、lane_vision、
overtake_no_up。

## 关键修复

1. **change_order_onetime 符号**：游戏内 = order − prev_order
   （负=超越），旧引擎反了（1000 局：负值组发动时名次前进
   10946/后退 63）。连带发现 Python 求解器 tick 末重复写 order
   使该值恒 0，一并修复（fast 只在 tick 开始赋值，无此问题；
   fast 符号同步取反）。
2. **坡道三键**：slope 0平/1上/2下（primary 实测 99.6%/96.3%）；
   down/up_slope_random 按官方坡段表抽 10m 随机区（真实发动
   落段 99.91%/100%）；later_half = 距离率≥50% 的上坡段。
3. **计数类**：change_order_up_middle/end_after/
   finalcorner_after 累计超越、activate_count_end_after、
   activate_count_param_skill（持有属性类数，候选口径）、
   activate_count_all_team（team_id=0 恒 0）、
   is_used_skill_id(_with_detail_one)、is_exist_skill_id。
4. **空间类**：furlong=floor(pos/200)（实证）、
   is_last_straight_onetime（入口 tick，99.1% 在 10m 内）、
   is_run_at_full_speed（全开近似，强候选）、is_temptation 与
   焦躁对手计数、running_style_count_same_rate。
5. **元数据类**：grade/is_dirtgrade 比赛级输入（默认 0 未知
   不猜；1000 局练习赛地方泥四道 grade=100/is_dirtgrade=1）、
   is_abroad（track_id≥10201）、is_tight_track（master
   race_course_set.tight_track 并入 courses.json，72/140）、
   fan_count/chara_id/team_id/is_player 新 HorseSpec 字段、
   is_exist_chara_id、remain_distance_viewer_id（玩家马剩余
   距离候选，无标记哨兵恒假）。
6. **候选组**：is_behind_in（后一名 lane 差>0）、lastspurt==2
   （已进冲刺且起点率≤72%，强候选）、他马优势技能（上一 tick
   他马发动含 9/22/27/31 正值效果，实证 1 tick 锐度；
   人气1 通配含自己）、is_badstart（延迟≥0.08s 实证）/
   is_goodstart（<0.04s 强候选）、order_rate_*_continue
   （连续满足 2s 锁存，强候选）、lane_type==0（lane≤0.2
   强候选）、is_move_lane（变道方向，1/2 符号不可识别）、
   visiblehorse（前方 30m，反推不出占位）、
   straight_front_type==2（直線2 实证）、
   overtake_target_no_order_up_time（字面候选，证据弱）。

语义验证明细：SEMANTICS-VALIDATION.md（1000 局逐项）与
COURSE-META-KEYS.md（元数据 11 键），在工作目录
condition-keys-impl-20261227/。

## 消融（本地，200 场 stride5 子集，同种子配对）

基准 = 现默认（积蓄+耐力+坡度+贤さ+绿候选子集+SK+type8，
condition_keys 空集）。子集基准 MAE 1.5184（全量口径 1.4470，
子集偏难，只看配对差）。

| 组 | MAE | 配对差 | 改善/变差 | 冠军命中 | 技能事件精确率/召回 |
|---|---:|---:|---:|---:|---|
| base | 1.5184 | — | — | 90/200 | 0.8958/0.7296 |
| +sign | 1.4773 | −0.0411 | — | 97 | 0.8907/0.7540 |
| +sign+behind | 1.4772 | −0.0412 | — | 97 | 0.8904/0.7541 |
| default（实证组） | 1.4323 | −0.0862 | — | 97 | 0.8907/0.7801 |
| all（含候选） | 1.4131 | −0.1053 | — | 101 | 0.8906/0.7827 |

候选组逐组消融（100 场 stride10）进行中，判定后更新本表；
全量 1000 场复跑与 CI 待 2027-01-01。

## 全死/部分死技能量化（静态口径，同审计方法）

接入前全死 199/部分死 76；默认开组后全死 86/部分死 40
（剩余为候选组键）；全组开 + random_lot 后全死 0/部分死 0。

## 未接/缺样本

- 效果 41（同调/宇宙共鸣强制发动全员同理心）引擎无处理，
  键已接、效果未接。
- ability_value_usage=35 缩放（灰之光迹分支1）未接。
- lastspurt 1/2 分界、is_move_lane 方向符号、visiblehorse
  窗口、order_rate_continue 时长、overtake 读法：缺定向样本，
  清单见 SEMANTICS-VALIDATION.md 未核实节。
- fast 求解器：仅同步 change_order 符号，新键未进 kernel，
  不一致面明示（同 SK/type8 先例）；黄金哈希待更新。
