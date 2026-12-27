# 贤さ突破 WizLimitBreakBuff 接入（2026-12-27，候选默认开、未定版）

口径：日服练习赛 v5 高面板 1000 场真实包，只校准机制，不外推正常构筑胜率。
实验分支 research/wiz-limit-break-20261227（基底
research/stamina-keep-1000-20261227 d6ffa63），不进 main。

## 机制与证据分级

- [实物] paramdefine `WizLimitBreakBuff` 全表：PhaseParamArray
  （阶段 0..3 × 跑法 1..4 系数，逃 0.26/0.23/0.19/0.16、先恒 0.21、
  差 0.19/0.18/0.23/0.24、追 0.15/0.17/0.25/0.27，大逃同逃）、
  TargetAbilityTypeArray=[27,22]、SkillSelectionRuleArray
  （rarity 2..6，rarity6 排除继承）、WizCoefArray 53 档
  （阈值 1→0 … 801→1.0 … 1901→1.11、9999→1.12）、
  CourseDistanceCoefArray 现行全 1.0。
- [已证实·阴性] 公式本体不在客户端：722 只有接口 + Null 空壳，
  入参字段读不到（validation/WIZ-STAMINA-HALF-INPUT.md §2）。
- [候选] 增幅合成 = 效果值 × (1 + 阶段跑法系数 × 智力倍率 × 距离系数)，
  只放大正值 27（目标速度）/22（当前速度·自然减速）；负值红技能不放大、
  白技能（rarity1）与继承进化（rarity6 且 id 以 9 开头）不放大。
  合成式为理论明文 + 旧引擎 wizbuff 同形推断，未定版。
- [候选] 入参含绿技能修正与干劲、不含跑法适性。原始侧
  Raw×干劲+绿（mode=raw，默认）vs 折半侧 Base+绿（mode=base）未排除；
  队伍加成/赛道类型加成是否计入未知，引擎无此两项。
  注意 stat_bonus["wisdom"] 只有绿增量（地面修正只加速度/力量），
  原始侧拼装不混地面修正。
- [未知] 档位对齐：floor（超出量+1 向下取档，1700→0.85）vs
  ceil（理论例 1325 超出 125→141 档 0.14）；整百智力两读法一致。

## 实现

- `src/uma_race_jp/wiz_limit_break.py`：全表从 paramdefine 读取
  （缺键报错、不写裸数值表），入参/查表/资格/增幅纯函数。
- `skills.check_and_fire(..., wiz_limit_break=None)` 默认不走本机制，
  事件不加字段，行为与旧版逐项一致；传 dict(mode, alignment) 才放大。
- 实验求解器开关 `enable_wiz_limit_break=False`（默认关）+
  `wiz_limit_break_mode="raw"` + `wiz_limit_break_alignment="floor"`；
  结果含 wiz_limit_break_count / boost_total / input。
- 测试 `tests/test_wiz_limit_break.py` 7 项：全表、两对齐、入参含绿
  不含适性、资格、阶段系数、只放大合格正值 27/22、默认关等价。

## 1000 场消融

同输入同种子（seed=场次序号），基准组 slope_base（积蓄+耐力+坡度开、
取位/领先/贤さ关）须复现 MAE 1.5812 / 命中 407；
对照 wiz_raw / wiz_base / wiz_raw_ceil 三组。结果见本文件末尾更新与
data 仓 research/wiz-limit-break-ablation-20261227 CI。

## 消融结果（CI run 52032488341，八分片全成功）

| 组 | 冠军误差中位 | 完赛 MAE | Spearman 中位 | 冠军命中 | pos MAE | hp MAE |
|---|---|---|---|---|---|---|
| slope_base | +0.9019s | 1.5812s | 0.6167 | 407 | 18.076 | 125.48 |
| wiz_raw（原始侧/floor） | +0.7458s | 1.4917s | 0.6333 | 415 | 16.849 | 121.85 |
| wiz_base（折半侧/floor） | +0.8205s | 1.5286s | 0.6333 | 415 | 17.383 | 123.49 |
| wiz_raw_ceil（原始侧/ceil） | +0.7396s | 1.4902s | 0.6167 | 417 | 16.829 | 121.75 |

- 基准组精确复现 MAE 1.5812 / 命中 407 / 冠军中位 +0.9019，同口径可比
  （pos/hp 与旧记录差 0.004/0.01 为分片 raw 舍入）。
- 配对（vs 基准，1000 场）：wiz_raw 完赛 MAE 均值 -0.0895s
  （改善 853 / 变差 147）；wiz_base -0.0526s（792/208）；
  wiz_raw_ceil -0.0910s（860/140）。
- 增幅实况：每场约 104.8 次合格发动被放大、覆盖 8.5/9 匹，
  增幅比例合计 raw 17.85 / base 9.58 / ceil 18.16（每场求和口径）。

## 判定

- 机制方向与量级成立：三组 MAE/冠军误差/pos/hp 全改善且幅度远超
  近期其他单机制（取位/领先约 -0.003~-0.006s），贤さ突破是此前
  整场偏慢（冠军中位 +0.90s）的重要缺项之一；开后仍偏慢 +0.74s，
  尚有其他缺项。
- 入参原始侧明显优于折半侧（MAE 差 0.037s、冠军误差中位差 0.075s），
  候选 A（Raw×干劲+绿）由弱证据升为强候选；折半侧基本可排除为
  主口径（其改善只是同方向半量增幅）。
- 对齐 ceil 与 floor 难分：ceil MAE/命中微优（-0.0015s/+2），
  floor Spearman 中位/rank MAE 微优；理论例支持 ceil，暂保留
  floor 为默认参数、ceil 为对照，待效果量级样本定版。
- 开关原默认关；2026-12-27 用户批准升候选默认开（同坡度待遇），
  实验求解器 `enable_wiz_limit_break=True` 为默认（raw/floor），
  合并 main 判定见 WIZ-MERGE-RECORD-20261227.md（项目计划目录）。
  合成式细节（负值不放大、阶段映射、继承判定）仍为候选，
  矩阵/优化器结论引用时须标注。
