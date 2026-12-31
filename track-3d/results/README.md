# 结果文件说明

本目录保存 P12–P17 的轻量证据文件，均为对应探针脚本的真实输出（Windows 本地运行时生成后同步）。大型逐帧样本与 decoded 回放 JSON 未提交到本仓库，路径与复现方法见 `../README-RESEARCH.md`。

| 文件 | 生成脚本 | 内容 |
|---|---|---|
| `p12_rerun.txt` | `replay_phase_probe.py` | 两场京都 2400 回放的 P12 复跑文本输出 |
| `practice1000_all.json` | `practice_batch_probe.py` | P13 1000 场 / 32 赛道 within-horse OLS 全量统计 |
| `practice1000_unique.json` | `practice_batch_probe.py` | P13 unique-only 592 场 / 19 赛道敏感性统计 |
| `practice1000_phase_design.json` | `practice_phase_design_probe.py` | P14 同距离同地面组 + phase bins 复核 |
| `practice1000_lane.json` | `practice_lane_probe.py` | P16 1000 场 lane_raw 与 GlobalSim lane_max 对照 |
| `practice1000_lane_offset.json` | `practice_lane_offset_probe.py` | P17 10301 外侧起跑与 master float_lane_max 复核 |

字段与数值解释以 `ALGORITHMS-TRACK-REVERSE.md` 的 P12–P17 章节和 `ALGORITHMS-AND-FORMULAS.md` 为准。
