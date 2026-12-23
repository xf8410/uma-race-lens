# 第五批矩阵/优化器重录（BASELINE5-MATRIX-OPTIMIZER-RERECORD，2026-12-22 夜）

口径 `batch5-patches01-06+gallop-2026-12-22`，与穷举基线（有效42/能发动但无效44/不能发动14，东京芝1600差100技能）同一冻结引擎。Δ/J/名次均为**模型内相对量，非真实胜率**；第四批及更早数值仅对照、不得混比。

## 状态：重录完成（2026-12-22 夜，隔离冻结树，已回拷主树，未推仓）

- 2026-12-22T14:13:01Z 在主树启动 `rerun_baseline_5.py --full --from matrix --workers 4`，启动时引擎/脚本哈希与 `BASELINE5-MANIFEST.json` 逐项一致，canonical 已备份 `.baseline5-backup-20261222T141301Z/`，日志 `baseline5-matrix-optimizer.log`。
- 并行任务于 14:14:05–14:14:12Z 修改主树 `engine/skills.py`/`engine/sim.py`（sim `e95ddbb7…→3b5b1f94…`、skills `4dd4e15a…→f1b5763a…`），14:46:01Z 修改 `optimizer/optimizer.py`（`30ad97c4…→eb42cda2…`）；runtime 于约 15:08Z 重启，主树重录进程终止，仅矩阵长距 4 格（g1-d4-s1..s4）落盘。因引擎在运行中被改、且 worker 导入时刻与改动仅差约 1 分钟，这 4 格**不作第五批证据**，全部作废重跑。
- 为不覆盖并行任务的主树改动、且保证第五批口径纯净，重录改在隔离树 `../uma-track-model-batch5-rerun/` 进行：代码取自 `repo-package/track_model/`（即已推送第五批备包），12 个冻结文件哈希与 `BASELINE5-MANIFEST.json` 逐项全等（实测），`data/` 软链主树只读数据，demo 东京芝1600 seed42 冠军逃A 76.385s 与 DELIVERY 第五批登记一致。
- 隔离树重录入口同为 `rerun_baseline_5.py --full --from matrix --workers 4`（冻结门禁+覆盖前备份），日志 `../uma-track-model-batch5-rerun/baseline5-matrix-optimizer.log`。完成后产物（矩阵 results/cells/报告、优化器 v3 两 JSON/报告）回拷主树并更新横幅；主树代码若采纳并行改动，则属新口径，穷举/验证/矩阵/优化器须整批重录，不得与本批数值混比。
- 未推送 GitHub（协调者统一推）。

## 完成记录（终版）

### 过程（含 runtime 重启与续跑偏差，明示）
- 隔离树首跑（15:09Z）与本任务重启跑（15:37Z，`rerun_baseline_5.py --full --from matrix --workers 4`）先后被 runtime 重启杀进程；第二次已落盘长距草 4 格（g1-d4-s1..s4，1362–1402s，与主树作废 4 格逐字节同尺寸、数值一致，确定性复现）。
- 续跑改用隔离树 `resume_rerun.sh`：每阶段前后 12 个冻结文件哈希门禁（与 `BASELINE5-MANIFEST.json` 全等才继续）；矩阵 `matrix.py --workers=4 --resume` 复用同引擎 cells 检查点（17:21Z 重启后 24/32 格再次续跑，17:39Z 32 格完成）；优化器未用 `--no-cache`，改用隔离树内**新建**评估缓存（启动前无旧缓存、指纹含引擎文件哈希、分块落盘，命中不改变确定性数值），仅为抗重启。两场景与报告 19:23Z 全部完成（日志 `baseline5-matrix-optimizer.log`，已回拷主树）。
- 产物回拷主树：`exhaustive/matrix/results.json`+`cells/`（32）+`MATRIX-REPORT.md`、`optimizer/results/tokyo-turf-mile-sashi-v3.json`+`dirt-short-nige-v3.json`+`OPTIMIZER-V3.md`，回拷前后 SHA-256 一致（matrix results `dd18b0b0…`、tokyo v3 `3ec329ec…`、dirt v3 `3b818134…`）；回拷前主树 canonical 备份 `.baseline5-backup-precopy-20261222T192413Z/`。评估缓存留在隔离树、未回拷（主树已是 mioX 新口径代码，避免旧缓存误读；指纹不符本会自动作废）。`repo-package/` 未同步、**未推 GitHub**（协调者统一推）。

### 数值（模型内相对量，非真实胜率；与第四批仅对照、不得混比）
- **矩阵 32 格×80 池**：有效 1129（1074+常驻 53+不稳定 2）/ 能发动但无效 968（933+常驻无收益 35）/ 不能发动 463，有效率 44.1%。跑法有效率逃 52.3%、先 40.9%、差 53.0%、追 30.2%（追不能发动 192/640 最高）；距离短 38.6%、英 45.5%、中 44.7%、长 47.7%；草 43.0%、泥 45.2%（泥长 2500m 与草长 3200m 不对齐，勿直比）。beam 组合 Δ中位跨格中位 0.503s（范围 -0.159–1.213s）。
- **优化器东京芝1600差**（池 104，6980 场，3194.3s）：单技有效 45（44+常驻 1）/ 能发动但无效 44（41+常驻无收益 3）/ 不能发动 15；拐点推荐 5 技成本 920，confirm J 0.4201、Δ中位 0.453s，holdout J 0.236（holdout 反转：低于矩阵 beam 0.2998，只能解读为低成本候选）。
- **优化器中山泥1200逃**（池 104，8780 场，3057.0s）：单技有效 47 / 能发动但无效 37（33+常驻无收益 4）/ 不能发动 20；拐点推荐 9 技成本 1470，confirm J 0.527、Δ中位 0.5315s，holdout J 0.5864——但见下条合法性警告。

### ⚠️ 与主树 mioX 新口径不得混比（本批为补丁前冻结口径）
- 主树已补购买层/消融新口径（`MIOX-PURCHASE-ABLATION.md`）；本批无背景/实际价/前置抵扣，审计 LOO 为整技删除，组合合法性仅预算+重复。
- 实测本批 **64 个矩阵组合中 8 个含进化技+原技同选**（g1-d1-s1 beam/greedy、g1-d1-s4 greedy、g2-d1-s1 beam、g2-d2-s2 greedy、g2-d2-s3 greedy、g2-d3-s1 beam、g2-d4-s1 beam；多为 102002121+200541），Δ 为叠加口径、不可作构筑结论；**泥短逃拐点推荐即其中 matrix-beam 组合（102002121+200541 同选），按 mioX 购买层为非法构筑**。东京拐点无此问题，但仍属旧价格/旧消融口径。
- 采纳 mioX 口径后穷举/验证/矩阵/优化器须整批重录，新旧数值不得混比或拼表。横幅已同步：`MATRIX-REPORT.md`、`OPTIMIZER-V3.md` 头部新增第五批+mioX 横幅，`OPTIMIZER-V2.md`/`OPTIMIZER-REPORT.md`/`optimizer/README.md`/`DELIVERY.md` 第五批 §3 已更新为已重录口径。

### 测试
- 隔离冻结树：`exhaustive/matrix/test_matrix.py` 4/4、`optimizer/test_optimizer.py` 9/9（含 smoke 小池、eval-cache 续跑），全过（2026-12-22T19:24Z 起，约 338s）。
- 主树（mioX 代码）：`exhaustive/matrix/test_matrix.py` 4/4 全过。引擎/穷举全量测试第五批时已全过（见 `DELIVERY.md`），本任务未重跑。
- 产物校验：32 格每格判定合计 =80、优化器两场景池 =104、matrix meta 与优化器 `engine_hashes` 与冻结清单一致。
