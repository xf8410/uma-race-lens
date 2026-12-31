# 赛马娘日服赛道逆向研究档案

本目录汇总 2026-12-30 至 2026-12-31 的赛道逆向研究产物。目标是：**用《赛马娘》日服真实回放与官方赛道几何，验证/修正弯道几何、速度阶段、技能/体力、横向位置标定，并保留可复现的算法、算式、数据口径与工作历程。**

> 结论口径：这里的“官方公式”只指从本地 master / 客户端资产 / 反编译常数直接读到的定义；经验拟合、推断、合成验证都会显式标注，不能把校准结果表述为官方公式。

## 1. 档案入口

| 文件 | 内容 |
|---|---|
| [`ALGORITHMS-TRACK-REVERSE.md`](ALGORITHMS-TRACK-REVERSE.md) | 主报告：10 类算法试验 + P1–P17 后续验证与修正 |
| [`CALCULUS-TRACK-REVERSE.md`](CALCULUS-TRACK-REVERSE.md) | 微积分探针：速度积分、中心线曲率、3D 高度与机制坡度边界 |
| [`ALGORITHMS-AND-FORMULAS.md`](ALGORITHMS-AND-FORMULAS.md) | 所有算法、公式、参数、验证指标与经验口径汇总 |
| [`WORK-HISTORY.md`](WORK-HISTORY.md) | 工作历程：按阶段记录做了什么、发现什么、如何修正、对应脚本与提交 |
| [`results/`](results/) | P12–P17 生成的轻量结果 JSON / 文本证据 |
| `track-3d/*_probe.py` | 可直接在本地 Python 标准库运行的探针脚本（无 numpy/scipy 依赖） |

## 2. 核心结论速览

1. **赛道中心线表示**：开放赛道不是闭合曲线；周期傅里叶被三项独立检验证伪，推荐 `64 控制点三次 clamped B 样条`（121 条赛道留出点水平 RMSE 中位 0.034m，高度 RMSE 中位 0.0035m，官方弯道半径相对误差中位 1.05%）。
2. **弯道几何**：HMM/Viterbi 二状态分段最稳（5 折 IoU 中位 0.903）；LM 圆拟合 422 个官方弯道段半径中位 129.2m / RMS 中位 0.34m；官方 `corners` 是粗粒度区段，不能当精确几何边界。
3. **真实回放运动学**：两场唯一京都 2400m 草地回放（第三包重复）`Δpos ≈ ∫v dt`，中位绝对误差 0.0156–0.0246m；真实回放不是等间隔 30fps，时间间隔约 0.0666s 与 1.0656s 混合。
4. **P10 的 C2 “9/9 弯道减速”被 P12 撤回**：1600m 是 `last_spurt_start` 冲刺台阶，200m 滑动残差把加速台阶前段判负、后段判正；按官方单弯拆开后只有 corner 3（1500–1600m）为负、corner 4 为正。P13 在 1000 场/32 条赛道复现并确认：仅 `|k|` 回归的负系数在控制冲刺后翻正或不稳定；P14 同距离组 M2 0/8 为负；P15 证明 137/137 官方弯道内 |κ| 高于弯外，因此不是几何标签问题。
5. **横向标定**：`lane_raw` 尺度 = `10000` 单位/道宽、`LANE_SCALE=11.25m`，即 `lane_m = lane_raw × 0.001125`；32 条练习赛赛道首帧闸位间距均为 555.5 raw，与 `10000/18` 一致。
6. **P16/P17 异常闭环**：10301 新潟 1000m 草地 `lane_raw` 首帧 18500..22944、大量超过 GlobalSim `lane_max=13500`，根因是 **GlobalSim `10301.json` 与 master 不一致**：master `float_lane_max=23500` 且 `run_outside=1`（外侧起跑），按 `CalcInitialLane(is_outer_place=True)` 预测闸位与实测逐闸误差 ≤1 raw；master 边界下 0 越界。11703/11709 的 master `float_lane_max=135000` 疑似多写一个 0，仍需 Del Mar 资产复核。

## 3. 数据与证据等级

| 数据 | 位置/来源 | 用途 | 限制 |
|---|---|---|---|
| `track-3d/curves.json.gz`、`mapping.json` | 本仓库 | 121 条唯一赛道 + 17 对变体；P1–P8 几何/压缩/分段 | 256 点重采样网格；变体只取候选曲线 |
| `track_model/data/course-official/course-segments.json` | 本仓库 | 官方 `corners` / 粗弯道标签 | 粗粒度区段，含过渡/直道，不是精确边界真值 |
| `track_model/engine/sim.py` | 本仓库 | `LANE_SCALE=11.25`、`CalcInitialLane` 等本地引擎常数 | 引擎实现是本地复刻，需与客户端资产区分 |
| `track_model/data/master-cdn/race_course_set.json` | 本仓库 | 赛道 `float_lane_max`、`run_outside` 等 master 字段 | 个别 Del Mar 字段疑似 10× 异常 |
| `uma-race-data/jp-practice-1000-20261225` | 本地 `uma-race-data` 仓库 | 1000 场练习赛、32 条赛道、每场 9 匹、810,738 帧样本 | 练习赛面板技能/属性拉满；不代表正常构筑 |
| 两场唯一京都 2400 回放 | `uma-race-data` 远端 `uploads/2026-12/` 三个 zip；解码后 `decoded/*.decoded.json` | P9–P12 真实回放验证 | 只有 2 场唯一对局、同一赛道；第三包重复 |
| `GlobalSim/data/course_geometry/*.json` | 本地 `GlobalSim` 仓库 | 候选曲线/ lane_max 对照 | 来自 Global 客户端；10301 单条 lane_max 与 master 不一致；11703/11709 缺失 |
| `master.mdb` 技能文本导出 `skill_names_47.json` | 用户上传 master；本地导出 | 技能中文名/描述映射 | 技能分类只做粗分（speed/other/stamina_other/debuff） |

## 4. 复现方式

脚本均只用 Python 标准库；Windows 本地可直接 PowerShell 运行，Linux 路径同理：

```bash
cd track-3d
python algorithms_probe.py --sim-json <uma_demo_10606.json>
python fourier_crosscheck.py
python calculus_probe.py
python replay_lane_probe.py
python track_bundle_probe.py --seeds 20261230,20261231,20270101,20270102,20270103
python track_boundary_probe.py --seeds 20261230,20261231,20270101,20270102,20270103
python course_id_probe.py
python bspline_compression_probe.py
python bspline_curvature_probe.py
python bspline_corner_probe.py
python bspline_height_probe.py
python replay_real_probe.py --replays <decoded1.json> <decoded2.json> <decoded3.json>
python replay_corner_probe.py --replays <decoded1.json> <decoded2.json>
python lane_calibration_probe.py --replays <decoded1.json> <decoded2.json>
python replay_phase_probe.py --replays <decoded1.json> <decoded2.json> --names <skill_names_47.json>
python practice_batch_probe.py --index <jp-practice-1000-20261225/index.jsonl> --names <skill_names_47.json> [--all-courses] [--limit N]
python practice_phase_design_probe.py --index <jp-practice-1000-20261225/index.jsonl> --names <skill_names_47.json> [--all-courses] [--limit N]
python corner_geometry_audit.py
python practice_lane_probe.py --index <jp-practice-1000-20261225/index.jsonl> --geom-dir <GlobalSim/data/course_geometry>
python practice_lane_offset_probe.py --index <jp-practice-1000-20261225/index.jsonl> --master-race-course-set track_model/data/master-cdn/race_course_set.json --geom-dir <GlobalSim/data/course_geometry> --course 10301
```

更完整的每个脚本参数、输出与指标见主报告和 `ALGORITHMS-AND-FORMULAS.md`。

## 5. 未决问题与下一步

- **弯道对速度的因果效应**：现有真实回放/练习赛未识别出跨赛道稳定的“曲率越大速度越低”；需要分阶段物理模型、技能/体力显式控制，或能区分同里程不同曲率布局的外部回放。
- **P15/P17 资产一致性**：GlobalSim 来自 Global 客户端，日服 JP 是否逐字段一致尚未完全核对；10301 已证实 GlobalSim 单条 lane_max 错误；11703/11709 的 master `float_lane_max=135000` 需 Del Mar/JP 资产复核。
- **真实回放的 `e_raw` / `blocked_by_raw` 语义**尚未确认；`last_spurt_start_distance_m=-1` 的 58 匹练习赛马需单独处理。
- **DMM/网络排障**：DMM 120000 错误与日本低倍节点问题未解决，不属于赛道研究主线；代理节点已关闭，不应为赛道任务额外产生流量。
