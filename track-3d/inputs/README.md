# 赛道逆向复跑输入包（2026-12-31）

本目录是 P9–P17 赛道逆向实验的原始输入与输出镜像，用于脱离原 Windows 工作区复跑/对账。

## 1. `skill_names_47.json`

P12/P13/P14 使用的技能 ID → 名称/说明映射（JSON 对象，共 2223 个技能条目；文件名沿用原实验命名），原始文件 397,742 字节。来源为原实验工作区 `replays_fetch/skill_names_47.json`，未改动。

## 2. `GlobalSim/course_geometry_ec90120.zip`

- 来源仓库：`xf8410/GlobalSim`
- 提交：`ec901206ac0cfb7fa9cf2b6131bc46fdad7b95e0`
- 路径：`data/course_geometry/`
- 内容：120 个 JSON（目录原始总大小 34,946,190 字节）；包含新潟 `10301.json`，不包含 `11703.json` / `11709.json`（与 P16 记录一致）。
- 在线目录：https://github.com/xf8410/GlobalSim/tree/ec901206ac0cfb7fa9cf2b6131bc46fdad7b95e0/data/course_geometry

> P17 已证实 GlobalSim `10301.json` 的 `lane_max=13500` 与 master `float_lane_max=23500` 不一致；复跑 P16 时应保留原文件以复现当时的越界现象。

## 3. 千场练习赛原始包

没有重复放进本包；原始数据已在 `xf8410/uma-race-data` 仓库：

- 提交：`4b344b4a7ef371265a12bb8383299afbf20b21ee`
- 路径：`jp-practice-1000-20261225/`
- 结构：`index.jsonl`、`packets/0001-*.msgpack` … `packets/1000-*.msgpack`、`README.md`、`README-ORIGINAL.md`、`MANIFEST.sha256`
- 文件数：1004；目录大小约 160MB
- 在线目录：https://github.com/xf8410/uma-race-data/tree/4b344b4a7ef371265a12bb8383299afbf20b21ee/jp-practice-1000-20261225

## 4. `replays/`

- `decoded/`：`race-1798034355.decoded.json`、`race-1798042889.decoded.json`、`race-1798042992.decoded.json`
  - 其中 `1798042889` 与 `1798042992` 的 scenario sha256 相同，是同一场的重复包；唯一对局为两场（1798034355、1798042889）。
- `raw/`：上述三场的原始 ZIP（每包内为 `race.json`）。

## 5. `results/`

历史 P12–P17 输出镜像：`practice1000_all.json`、`practice1000_unique.json`、`practice1000_phase_design.json`、`practice1000_lane.json`、`practice1000_lane_offset.json`、`p12_rerun.txt`。它们同时已归档在 `uma-race-lens/track-3d/results/`。

## 6. 校验

```bash
cd track-3d/inputs
sha256sum -c MANIFEST.sha256
```

解压 `GlobalSim/course_geometry_ec90120.zip` 后得到 `course_geometry/` 目录，可直接传给：

```bash
python track-3d/practice_lane_probe.py --index <jp-practice-1000-20261225/index.jsonl> --geom-dir <course_geometry>
python track-3d/practice_lane_offset_probe.py --index <.../index.jsonl> --master-race-course-set track_model/data/master-cdn/race_course_set.json --geom-dir <course_geometry> --course 10301
```
