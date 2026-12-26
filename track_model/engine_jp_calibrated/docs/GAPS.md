# 缺口登记
- 终盘机制群（全开 ExtraTargetSpeed / 贤さ WizLimitBreakBuff / 耐力
  StaminaLimitBreakBuff / 积蓄 ConservePower / 取位 CompeteBeforeSpurt /
  领先 SecureLead）：常数在 paramdefine，公式未接入，接入前逐项用日服1000包验证。
- 坡度：courses.json 无坡度数值（官方 slope-table 231 段未入包），下坡模式未启用。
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
