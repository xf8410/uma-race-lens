# Validation · uma-track-model

- Generated (UTC): 2026-12-22T11:18:47.546018+00:00
- Status: **ok**
- Caliber: **batch5-patches01-06+gallop-2026-12-22** order_rate_mode=rank_round
> 口径 batch5-patches01-06+gallop-2026-12-22：patches01-06 全合并+Gallop实物修正（效果映射21当前/22当前自然减速/31加速、封堵上限随gap线性、减速度hp地板最后、初始跑道1/18道宽/闸；见 il2cpp/gallop-slice/）（含随机10m发动区/领头豁免/冲刺起点修正/S-24子集4键清零；S-13反事实与积蓄/全开为opt-in默认关）+ paramdefine白名单119/119放开。本文件（results.json/VALIDATION.md）为第五批统一重录；第四批及更早基线（有效28/无效61/不能11等）仅对照、不得混比。矩阵/优化器第五批重录见 DELIVERY.md 第五批章节登记状态。模型内相对量，非真实胜率。
- Engine strategy: package:engine.simulate(race_config,horses,seed)

## Inputs (provenance)

| input | path | bytes | sha256 |
|---|---|---|---|
| field9 | `generator/horses/field9.json` | 37449 | `e2061fb0a3c378fa8dd14d2738c89b19b2dc85ad0df4a66e5900c633450cec3e` |
| engine | `simulate.py` | 3987 | `2e5d4f16bb4bdca4851c34b05d5b7fbc28bfeb008e8f57cbcdb407c868622101` |
| data_manifest | `data/MANIFEST.md` | 12805 | `83c33aa4ddf4ef55aaffe4b769fdace4555743a394f5282721a481c39c702fd1` |
| engine_sim | `engine/sim.py` | 120202 | `e95ddbb7e9edb5f58fc81bac6a2ff586e205c28cdb7eabd336472ed3e4e3183a` |
| engine_skills | `engine/skills.py` | 13864 | `4dd4e15a277c02886da4a9551c5659f6945fc6a1397f135532da43f9e53f7d17` |

Field: 9 runners, course hint: `None`

Skills per runner: field9-1-逃げ=5, field9-2-逃げ=5, field9-3-先行=5, field9-4-先行=5, field9-5-先行=5, field9-6-差し=5, field9-7-差し=5, field9-8-追込=5, field9-9-追込=5

## Rank distribution (100 races, seeds 20261222..20261321)

| runner | mean rank | win% | top3% | mean time | rank counts 1..N |
|---|---|---|---|---|---|
| field9-1-逃げ | 2.46 | 54.0 | 73.0 | 74.4344 | 54 12 7 11 9 1 0 2 4 |
| field9-2-逃げ | 3.1 | 28.0 | 61.0 | 74.6398 | 28 14 19 24 7 0 1 4 3 |
| field9-3-先行 | 4.3 | 9.0 | 37.0 | 74.8189 | 9 12 16 19 21 11 1 4 7 |
| field9-4-先行 | 3.75 | 3.0 | 54.0 | 74.7454 | 3 29 22 17 17 1 4 2 5 |
| field9-5-先行 | 4.03 | 5.0 | 50.0 | 74.8041 | 5 20 25 12 24 1 3 2 8 |
| field9-6-差し | 5.94 | 1.0 | 13.0 | 75.0079 | 1 7 5 3 7 42 18 14 3 |
| field9-7-差し | 6.25 | 0.0 | 8.0 | 75.0574 | 0 5 3 7 5 28 34 15 3 |
| field9-8-追込 | 7.37 | 0.0 | 2.0 | 75.1419 | 0 1 1 6 4 8 25 30 25 |
| field9-9-追込 | 7.8 | 0.0 | 2.0 | 75.1804 | 0 0 2 1 6 8 14 27 42 |

## Skill activation events

- Total events: 1388 (mean 13.88/race; 100 races with >=1 event)
- By horse: `{"field9-4-先行": 268, "field9-5-先行": 249, "field9-3-先行": 211, "field9-1-逃げ": 156, "field9-7-差し": 110, "field9-2-逃げ": 105, "field9-6-差し": 98, "field9-8-追込": 98, "field9-9-追込": 93}`
- By skill: `{"200511:全身全霊": 863, "201351:食いしん坊": 289, "100501:Nemesis": 76, "101001:Never Say Never": 57, "100201:アングリング×スキーミング": 57, "100301:ブルーローズチェイサー": 21, "100601:きっとその先へ…！": 12, "100401:KEEP IT REAL.": 9, "100701:セイリオス": 2, "100101:ヴィクトリーショット！": 2}`

## 有效性三层:能发动 / 效果生效 / 产生收益

- 赛道: 東京レース場 1600m（芝） (course_id=10602, distance=1600.0m, ground_type=1, distance_type=2) [代码实物: courses.json:10602]
- 参数源 [代码实物]: `paramdefine:race-paramdefine.json (version=20180828, keys=119/119)`
- 技能库源 [代码实物]: `skill_data:skill_data.json(2255 rows)`
- STUB 命中(全场汇总) [推断]: `{"cond-var:is_behind_in": 100}`
- 判定分布: `{"有效:发动/生效/有收益": 16, "无效:不能发动(限制不满足:跑法)": 13, "无效:不能发动(限制不满足:距离)": 9, "生效:回复类(收益以体力计,不折米)": 3, "无效:能发动但效果不生效": 1, "未发动:条件未满足": 3}`
- 能发动=triggered; 效果生效=effective; 产生收益=benefit_m 估算(引擎 STUB S-13,推断级),配对 CRN 差为模拟内反事实校验

| 马 | 技能 | 发动率 | 发动次数 | 生效次数 | 收益m/生效次 | 判定 |
|---|---|---|---|---|---|---|
| field9-1-逃げ | 100201:アングリング×スキーミング | 0.57 | 57 | 57 | 8.192 | 有效:发动/生效/有收益 |
| field9-1-逃げ | 200511:全身全霊 | 0.99 | 99 | 99 | 1.4405 | 有效:发动/生效/有收益 |
| field9-1-逃げ | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-1-逃げ | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-1-逃げ | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-2-逃げ | 100401:KEEP IT REAL. | 0.09 | 9 | 9 | 0.7288 | 有效:发动/生效/有收益 |
| field9-2-逃げ | 200511:全身全霊 | 0.96 | 96 | 96 | 1.3425 | 有效:发动/生效/有收益 |
| field9-2-逃げ | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-2-逃げ | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-2-逃げ | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-3-先行 | 100301:ブルーローズチェイサー | 0.21 | 21 | 20 | 1.4377 | 有效:发动/生效/有收益 |
| field9-3-先行 | 200511:全身全霊 | 0.96 | 96 | 96 | 1.2568 | 有效:发动/生效/有收益 |
| field9-3-先行 | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-3-先行 | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-3-先行 | 201351:食いしん坊 | 0.94 | 94 | 94 | 0.0 | 生效:回复类(收益以体力计,不折米) |
| field9-4-先行 | 100501:Nemesis | 0.76 | 76 | 76 | 2.9066 | 有效:发动/生效/有收益 |
| field9-4-先行 | 200511:全身全霊 | 0.94 | 94 | 94 | 1.2952 | 有效:发动/生效/有收益 |
| field9-4-先行 | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-4-先行 | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-4-先行 | 201351:食いしん坊 | 0.98 | 98 | 98 | 0.0 | 生效:回复类(收益以体力计,不折米) |
| field9-5-先行 | 101001:Never Say Never | 0.57 | 57 | 57 | 1.3487 | 有效:发动/生效/有收益 |
| field9-5-先行 | 200511:全身全霊 | 0.95 | 95 | 95 | 1.2031 | 有效:发动/生效/有收益 |
| field9-5-先行 | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-5-先行 | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-5-先行 | 201351:食いしん坊 | 0.97 | 97 | 97 | 0.0 | 生效:回复类(收益以体力计,不折米) |
| field9-6-差し | 100101:ヴィクトリーショット！ | 0.02 | 2 | 0 | None | 无效:能发动但效果不生效 |
| field9-6-差し | 200511:全身全霊 | 0.96 | 96 | 96 | 1.4601 | 有效:发动/生效/有收益 |
| field9-6-差し | 200612:外差し準備 | 0.0 | 0 | 0 | None | 未发动:条件未满足 |
| field9-6-差し | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-6-差し | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-7-差し | 100601:きっとその先へ…！ | 0.12 | 12 | 12 | 1.0833 | 有效:发动/生效/有收益 |
| field9-7-差し | 200511:全身全霊 | 0.98 | 98 | 98 | 1.4392 | 有效:发动/生效/有收益 |
| field9-7-差し | 200612:外差し準備 | 0.0 | 0 | 0 | None | 未发动:条件未满足 |
| field9-7-差し | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-7-差し | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-8-追込 | 100701:セイリオス | 0.02 | 2 | 1 | 2.048 | 有效:发动/生效/有收益 |
| field9-8-追込 | 200511:全身全霊 | 0.96 | 96 | 96 | 1.4829 | 有效:发动/生效/有收益 |
| field9-8-追込 | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-8-追込 | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-8-追込 | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-9-追込 | 101201:無二無三なる一条の路 | 0.0 | 0 | 0 | None | 未发动:条件未满足 |
| field9-9-追込 | 200511:全身全霊 | 0.93 | 93 | 93 | 1.4592 | 有效:发动/生效/有收益 |
| field9-9-追込 | 200612:外差し準備 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |
| field9-9-追込 | 200732:食い下がり | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:距离) |
| field9-9-追込 | 201351:食いしん坊 | 0.0 | 0 | 0 | None | 无效:不能发动(限制不满足:跑法) |

### 无效技能清单示例

- field9-1-逃げ / 200612:外差し準備: 无效:不能发动(限制不满足:跑法); 发动率 0.0, 生效 0/0 次, 总收益 0.0m; 原因计数 `{"限制不满足:跑法": 97, "智力判定未通过": 3}`
- field9-1-逃げ / 200732:食い下がり: 无效:不能发动(限制不满足:距离); 发动率 0.0, 生效 0/0 次, 总收益 0.0m; 原因计数 `{"限制不满足:距离": 97, "智力判定未通过": 3}`
- field9-1-逃げ / 201351:食いしん坊: 无效:不能发动(限制不满足:跑法); 发动率 0.0, 生效 0/0 次, 总收益 0.0m; 原因计数 `{"限制不满足:跑法": 97, "智力判定未通过": 3}`
- field9-6-差し / 100101:ヴィクトリーショット！: 无效:能发动但效果不生效; 发动率 0.02, 生效 0/2 次, 总收益 0.0m; 原因计数 `{"条件未满足": 98, "持续期错位": 2}`
- 无效技能全表共 23 条(马×技能),见同后缀 results*.json effectiveness.invalid_skills。

## 来源等级

| 等级 | 内容 |
|---|---|
| 代码实物 | race-paramdefine 数值、courses 赛道几何、skill_data 条件/效果数值、master 表字段;以引擎 meta 的 param_source/course_source/skill_db_source 实际加载路径为准 |
| 社区参考 | 《大赛理论 5.1》公式、POSITION-KEEP 文档、1马身=2.5m 等惯例;与代码/参数表冲突时以代码为准 |
| 推断 | benefit_m 收益估算模型(STUB S-13)、未映射效果类型、STUBS.md 登记的占位机制、meta.stub_hits 命中的简化;结论仅作模拟内比较 |

冲突裁决:代码实物 > 社区参考 > 推断。

## Paired with-skills vs skills-stripped (CRN)

- Target: field9-1-逃げ (removed skills: ['100201', '200511', '201351', '200732', '200612'])
- Pairs: 100
- Mean rank gain (without - with, >0 = skills helped): 0.73
- Rank better/same/worse with skills: 34/66/0
- Mean time gain s (without - with, >0 = faster with skills): 0.2263 (median 0.134, stdev 0.2105)
- Common random numbers: identical seed in both arms. Pairing only cancels shared randomness to the extent the engine consumes its RNG stream identically in both arms.

## Caveats

- Simulator-internal numbers only; not measured in-game activation or win rates. [推断级结论]
- 能发动 != 效果生效 != 产生收益; benefit_m is an in-simulator estimate (engine STUB S-13), cross-checked by paired CRN. [推断]
- Mechanism formulas from community theory are [社区参考]; parameter/course/skill values actually loaded are [代码实物] per engine meta sources; conflicts resolve to code.
