# 缺口登记
- 贤さ WizLimitBreakBuff：2026-12-27 已接入并升候选默认开（未定版，
  候选口径：入参原始侧 Raw×干劲+绿含绿不含适性、只放大固有/进化/金
  正值 27/22），见 docs/WIZ-LIMIT-BREAK-20261227.md；1000 场消融
  MAE 1.5812→1.4917、命中 407→415，用户批准候选默认开。
- 终盘机制群（全开 ExtraTargetSpeed / 耐力
  StaminaLimitBreakBuff / 积蓄 ConservePower / 领先 SecureLead）：
  常数在 paramdefine，公式未接入，接入前逐项用日服1000包验证。
- 取位 CompeteBeforeSpurt（type8）+ 持久力温存 StaminaKeep（type9）：
  2026-12-27 候选默认开（实验求解器，未定版），见
  docs/STAMINA-KEEP-20261227.md。type8 仍为已证伪旧候选公式
  （事件量约真实 1/3），新方向（far/near 分支概率）未实现；
  SK 两段式 need coef=1.09 候选、通知概率分段经验值、
  SK 活跃期直接作用量未量化；fast 求解器未接入两机制。
- 坡度：官方 slope-table 231 段/87 赛道已入 data/slopes.json，722 公式接入 enable_slope 开关（默认关），单位百分比为推断，1000 场消融判定启用。
- 技能条件键：只覆盖 phase/order/order_rate/distance_rate/running_style/
  ground_type/distance_type/corner/is_finalcorner/is_last_straight/
  is_lastspurt/remain_distance/course_distance/accumulatetime/
  distance_diff_top/always；其余登记 unknown_condition_keys 判不能发动。
- 变道：lane 静态闸位，超车变道轨迹未建模，封堵只做前方包络+限速。
- PM 标杆更换、技能解除放缓：候选口径，未定向验证。
- 追比 CompeteFight：已接入（2026-12-26，1000包2380条验证触发
  口径）；退出条件与效果量未逐帧定版，标候选。
- 整场校准：2026-12-26 已用日服1000包整场对账迭代，见
  docs/CALIBRATION-1000-20261226.md；面板拉满口径，胜率不可外推。
- 绿技能 8 项遗漏：2026-12-27 候选子集默认开（实验求解器；
  wiz_aptitude_order/mixed_green/ground_separate/extra_power，
  后两项未定版），见 docs/GREEN-FIX-20261227.md；lot_green
  （检定入参待核）/random_lot（语义推断）/team_course_bonus
  （队伍/赛道加成数值表未入仓、默认 0）保持关，重复绿双计未处理。
