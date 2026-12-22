# 第五批线A：patches 01–03 合并核验 + paramdefine 白名单放开 63 键（2026-12-22）

> 任务：顺序合并 `engine/patches/01-03` 到主引擎；paramdefine 白名单放开
> 63 键喂 STUB（`il2cpp/RESTORE-PROGRESS.md` / `RESTORE-ENGINE-MAP.md` §1.1、P1）；
> 改前备份哈希，改后全量测试。

## 0. 结论先行

1. **patches 01–03 此前已合并进主引擎，本批未重复应用**（重复应用必然冲突）。
   正/反向顺序验证闭环，证据见 §1。`RESTORE-PROGRESS.md` 亦记「patches
   01-03 已合并、04-06 未合并」；04–06 不在本任务范围，未动。
2. **paramdefine 白名单已放开**：`load_params` 由「只合并 `k in DEFAULTS`
   的 56/119 顶层键」改为全量合并 **119/119**，被丢弃的 63 键全部可达；
   机制类 23 键同时登记进 `DEFAULTS`（paramdefine 实测值）作文件缺失回退，
   喂 S-06/S-15/S-21 等 STUB。仅登记数值、不猜公式——引擎尚无这 63 键的
   消费代码（grep 零命中），**轨迹/基线口径不变**，无需因本批重录基线
   （`param_source` 标签新增 `keys=119/119`，仅元数据字符串变化）。
3. 全量测试通过：引擎 25/25（含新增 1 个对账测试）+ 穷举/矩阵/优化器/
   回放解码四套件全过（§4）。

## 1. patches 01–03 已合并证明（顺序验证）

改前主引擎哈希与 `engine/STUB-CLEARANCE.md` §3「01–03 应用后」逐一相同：
course `618f41f9…`、params `7b4a961e…`、sim `bd9f155a…`、skills `5ee80fc8…`。

在 /tmp 副本上实测闭环：

- 反向：`git apply --reverse` 顺序 03 → 02 → 01 全部 `--check` 通过并应用，
  结果哈希与 `engine/patches/applied-backup-premerge/`（合并前备份）逐一相同
  （course `0726303c…`、params `bd64191f…`、sim `446f2fbf…`、
  skills `81fd53ab…`、test_engine `1b66c738…`）。
- 正向：自该状态顺序 `git apply` 01 → 02 → 03 全部 `--check` 通过，
  结果哈希回到改前主引擎（course `618f41f9…`、params `7b4a961e…`、
  sim `bd9f155a…`、skills `5ee80fc8…`、test_engine `e276fc5b…`）。

即主引擎 = 合并前备份 + 01 + 02 + 03，顺序合并状态已达成，无需再动。

## 2. 改前备份

`engine/patches/backup-premerge5/`：`engine/*.py` + `tests/test_engine.py`
副本，及 `SHA256SUMS.pre.txt`（含 patches 01–03 与
`data/race-paramdefine.json` 哈希）/ `SHA256SUMS.post.txt`（改后）。

改前哈希（节选，全量见备份文件）：

| 文件 | SHA-256（改前） | 改后 |
|---|---|---|
| engine/course.py | `618f41f9ec7d7a7f…` | 不变 |
| engine/params.py | `7b4a961e5f83fc26…` | `0e60525b4d8ec45c…` |
| engine/sim.py | `bd9f155adc284a54…` | 不变 |
| engine/skills.py | `5ee80fc81ab57c27…` | 不变 |
| tests/test_engine.py | `e276fc5b98de4591…` | `d921d7316aa1d5de…` |
| data/race-paramdefine.json | `f2a1bf8ca6f44e1d…` | 不变（只读） |

## 3. 白名单放开改动（仅 engine/params.py + 1 个测试）

`data/race-paramdefine.json` 实测：119 顶层键、`paramDefineVersion=20180828`
（版本对齐风险沿用 `RESTORE-ENGINE-MAP.md` §1.1 登记，未消除）。

- `load_params`：`_merge(params, {k: v for k, v in obj.items() if k in DEFAULTS})`
  → `_merge(params, obj)` 全量合并；`DEFAULTS` 仅作回退。未来 paramdefine
  新增键也不会再被静默丢弃。来源标签追加 `keys=119/119`。
- 63 键分类登记为模块常量（测试对账，防分类漂移）：
  - **机制类 23 键** `PARAMDEFINE_MECHANISM_KEYS`，已登记进 `DEFAULTS`
    （56 → 79 键，数值 = paramdefine 实物，含 float32 原始精度）：
    - S-15 冲刺：`LastSpurtTargetSpeedCoefSqrt=500`、
      `lastSpurtDistanceMaxFromGoal=100`、`lastSpurtStep2SpeedDelta≈0.1`、
      `lastSpurtBaseTargetSpeedAddCoef≈0.01`；
    - S-06 变道/封堵/外移：`overTakeDistPerSpeed=15`、
      `overTakeCoolDownTime=1.5`、`overTakeCountCoolDownTime=6`、
      `overTakeInLaneCoefEnd=1`、`overTakeOutLaneCoefEnd≈1.15`、
      `CongestionLaneGapAbs≈0.3`、`CongestionHorseCntThreshold=3`、
      `lastMoveOutLaneNormalizeVal≈0.1`、`lastMoveOutLaneCoef=0.5`、
      `lastMoveOutLaneAddRandom≈0.1`、`LastMoveOutStartFinalCornerRate=0`；
    - S-21 空间计时：`BehindPosCheckDistanceThresholdTop=12.5`、
      `BehindPosCheckDistanceThreshold=50`、
      `BehindPosCheckLaneDistanceMeterThreshold≈0.15`；
    - 语义未证实、只登记：`Global`（`FinishTimeCoef≈1.18`；
      `SingleModeAdd*` 各 400 疑育成侧）、`CourseSetAdjust`、
      `Popularity`、`Defeat`、`WaitStartDashSec≈0.075`。
  - **演出类 35 键** `PARAMDEFINE_PRESENTATION_KEYS`（runMotion*/laneMoveRot*/
    dirt*/Camera/Jikkyo/Sound 等）：全量载入、引擎不消费，丢弃与否无害，
    放开只为「不静默丢数据」。
  - **元数据 5 键** `PARAMDEFINE_META_KEYS`（`m_*`、`paramDefineVersion`）。
- **未做**（证据纪律）：没有为 overTake/Congestion/lastMoveOut/BehindPosCheck/
  lastSpurt* 新写任何公式——目标跑道、空间计时重置、冲刺候选选择的方法体
  仍在缺失的 106 类里（`RESTORE-ENGINE-MAP.md` §2/§4）。数值已就位，
  切片到手后直接「数值对公式」。S-06/S-15/S-21 状态不变（仍为 STUB，
  只是数值不再被截断）。

## 4. 测试结果（改后全量）

| 套件 | 结果 |
|---|---|
| `python3 tests/test_engine.py` | **25/25 PASS**（16.0s；含新增 `test_paramdefine_whitelist_open_63_keys`：119 键无一丢弃、63 键分类对账、机制 23 键 `P[k]==DEFAULTS[k]==文件实物`、S-06/15/21 关键值抽查） |
| `exhaustive/test_exhaustive.py` | all tests passed |
| `exhaustive/matrix/test_matrix.py` | all passed |
| `optimizer/test_optimizer.py` | all optimizer tests passed |
| `replay/test_decoder.py` | Ran 8 tests OK |

（`optimizer/backup/test_optimizer-v1/v2.py` 为旧版备份，未跑。）
改动文件仅 `engine/params.py`、`tests/test_engine.py`；sim/course/skills
哈希不变，demo 确定性测试通过，与「无消费代码、轨迹不变」一致。

## 5. 后续（不在本批范围，登记待协调）

- patches **04–06 仍未合并**（`RESTORE-ENGINE-MAP.md` P0，含 S-02 领头
  豁免 toggle 决策）；合并后须重录基线、不得与历史混比。
- 机制 23 键的公式接线等方法体切片（P2），或先做逐字段语义审计
  （`Global.SingleModeAdd*`、`Popularity`、`Defeat`、`CourseSetAdjust`）。
- `repo-package/track_model/engine/params.py` 仍是旧白名单版，备包刷新时同步。
