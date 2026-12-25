# uma-track-model 逐帧赛道模拟器

Python 零依赖。15 tick/秒固定步长逐帧模拟：阶段划分、目标速度、位置意识6模式
（含官方拼写 PaseDown 0.915/0.945）、加减速、体力与最终冲刺判定、焦躁、封堵、
技能条件求值与效果、智力突破Buff、地面/距离/跑法限制、技能有效性三层记录。

数据已随仓打包在 `data/`，克隆后可直接跑，不需要另找数据（清单见 `data/README-DATA.md`）：
- `data/race-paramdefine.json`（CDN 解密参数）
- `data/courses.json`（140 赛道几何）+ `data/course-official/slope-table.json`（官方坡度）
- `data/master-cdn/skill_data.json`（2255 技能）及同目录 master 表、`data/master-cdn-extra/`、`data/ura/`、`data/succession/`
- 优化器可习得性：`master-cdn.mdb` 本体太大未入仓，所需表已导出为 JSON，优化器自动回退读 JSON
- 公式：《大赛理论 5.1》+ POSITION-KEEP-OFFICIAL.md；未知机制见 `STUBS.md`

## 用法

```bash
python3 simulate.py --demo                 # 9人演示（东京芝1600, seed=42）
python3 simulate.py --demo --seed 7 --course-id 10611 --json out.json
python3 -m pytest tests/ -q                # 或 python3 tests/test_engine.py
```

```python
from engine import simulate
result = simulate(
    {"course_id": 10602, "ground_condition": 1},   # 1良2稍重3重4不良
    [{"name": "A", "style": 1,                      # 1逃2先3差4追（或"大逃"）
      "stats": {"speed": 1300, "stamina": 900, "power": 1000, "guts": 600, "wiz": 1700},
      "distance_aptitude": "S",                     # 或 {2: "S"} 按距离类
      "skills": [{"id": 10091},                     # masterdb 技能 id
                 {"name": "内联", "condition": "phase>=2&corner==0", "duration": 3.0,
                  "effects": [{"type": 22, "value": 4000}]}]}],
    seed=42)                                        # 显式随机种子，同种子可复现
```

## 输出

- `meta`：赛道/参数/技能库来源、基准速度、ground_type、distance_type、命中的 STUB
- `rankings`：名次、用时、差距（秒/马身）、剩余HP、冲刺速度与起点、焦躁、技能发动数
- `samples`：逐帧抽样（默认1s/个，`sample_every_ticks` 可调）：位置/速度/名次/HP/模式/封堵
- `skill_events`：技能与焦躁事件（时间/位置/名次），技能含三层字段
  `triggered`（能发动）/ `effective`（效果生效）/ `benefit_m`（估算收益米数）
  与 `ineffective_reasons`（放缓稀释、匀速段加速度无效、回复溢出、冲线截断等）
- `skill_report`：每技能汇总，未发动给出原因（智力判定/地面/距离/跑法不满足/条件未满足）

## 配置项（race_config）

`course_id` / `distance`+`venue` / `course`(内联几何)、`ground_type`(1芝2泥)、
`ground_condition`(1-4)、`sample_every_ticks`、`temptation`(bool)、`start_delay`(bool)、
`wiz_buff`(bool)、`wiz_buff_types`(默认 [27,22])、`paramdefine_path`、`max_time`

---

## Validation summary (generated)

Validation status: **ok** (engine strategy: package:engine.simulate(race_config,horses,seed)).
- 100 seeded races; 1388 skill-activation events (mean 13.88/race).
- Paired CRN with/without skills for field9-1-逃げ: 100 pairs, mean rank gain 0.73, mean time gain 0.2263s (positive = skills helped in-simulator).
- Effectiveness verdicts (能发动/效果生效/产生收益): `{"有效:发动/生效/有收益": 16, "无效:不能发动(限制不满足:跑法)": 13, "无效:不能发动(限制不满足:距离)": 9, "生效:回复类(收益以体力计,不折米)": 3, "无效:能发动但效果不生效": 1, "未发动:条件未满足": 3}`
- Invalid example: field9-1-逃げ / 200612:外差し準備 — 无效:不能发动(限制不满足:跑法)
- Invalid example: field9-1-逃げ / 200732:食い下がり — 无效:不能发动(限制不满足:距离)
- Invalid example: field9-1-逃げ / 201351:食いしん坊 — 无效:不能发动(限制不满足:跑法)
- Source grades: 代码实物 (paramdefine/courses/skill_data actually loaded) > 社区参考 (theory formulas) > 推断 (benefit estimate, STUBs); conflicts resolve to code.
Full numbers: validation/VALIDATION.md + results.json. Simulator-internal only; not measured in-game rates.
