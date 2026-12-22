# 基线重跑汇总（BASELINE-RERUN，2026-12-22 第四批子任务A）

证据纪律：以游戏代码/参数/master 实物为准，社区理论只参考标注；以下 Δ/J/名次/发动次数均为**模型内相对量，非真实胜率/发动率**。本报告把第三批并行口径警告（重录时 `sim.py` 哈希与批末不同、矩阵旧翻译待核）收口：在冻结的最终引擎上统一重跑 exhaustive / validation / matrix / optimizer，数值自此为统一基线，旧值仅作对照、不得混比。

## 1. 冻结引擎哈希（重跑全程未变，2026-12-22 04:36 UTC 冻结、06:18 UTC 复核一致）

| 文件 | sha256 |
|---|---|
| `engine/__init__.py` | `6096820c724cc4428b7b7d79b8ec1d0049b653a1d83ce517d75a6ed5c54ab9b6` |
| `engine/course.py` | `0726303cd1d558a2fb827c5db399064d23b4d118f640628ab291cdb5c3056f80` |
| `engine/params.py` | `bd64191f5ca451516ee40f6c835f377785c8a053f4f8d50df4baa83bf174eb21` |
| `engine/rng.py` | `dedd98c184734637a120e397870fa534f69bee6b19d5590255c99e4ab3be63c0` |
| `engine/sim.py` | `446f2fbfc6bf90314fe57e4b4bcbe05d49c46302dff39c9713c689b074b21a5c` |
| `engine/skills.py` | `81fd53ab03e461f15f4159cafe47c19004615ed9c13f53799c5e393cf865b6e4` |
| `engine/wizbuff.py` | `da7d21839cd991659ce56f64a28c0eeef183a4441989009736481c614238857b` |
| `simulate.py` | `2e5d4f16bb4bdca4851c34b05d5b7fbc28bfeb008e8f57cbcdb407c868622101` |

脚本哈希：`exhaustive/exhaustive.py` `b731b9fc…`、`exhaustive/matrix/matrix.py` `42fe19dd…`（含本次翻译修复）、`validation/validate.py` `7d296cc6…`、`optimizer/optimizer.py` `51b58e65…`（子任务B V2 版，见 §6）。口径 = `condkeys-v2-2026-12-22`（127/138 键、order_rate 名次取整 C 级推断 S-20、CRN 子流）+ 变道速度三段式（`engine/LANE-SPEED-RECONCILE.md`）。

并行期旧值来源说明：exhaustive 重录版（`*-rerecord-2026-12-22`）进程启动于变道修正落盘（04:09 UTC）之前、内存中为旧 `sim.py`（`503a5b5a…`），但其 meta 哈希在写盘时（04:19 UTC）计算、已是新哈希——**meta 哈希不能证明模拟所用引擎**，这正是本次统一重跑的必要性。validation 重录版启动于变道修正之后，数值与本次逐项全等（见 §4）。矩阵旧版（04:07 UTC）为变道修正前 + 旧翻译。optimizer V1（04:20/04:28 UTC）为变道修正后、矩阵翻译修复前；V2 为子任务B 本批成果（见 §6）。

## 2. 矩阵旧翻译修复（rotation / up_slope_random）

旧 `exhaustive/matrix/matrix.py:engine_condition` 把 master 条件改写后再喂引擎：`rotation==本场值→always==1`、`rotation==异值→always==0`、`up_slope_random(_later_half)==1→slope==1`。核查结论：

- **正确口径（证据）**：引擎已原生支持两键。`rotation`：`engine/course.py` 以 `race_course_set.turn`（1右/2左，东京 10602 turn=2 与 `courses.json` 左回り吻合；turn=4 的 2 条赛道原样暴露）装载，`engine/sim.py` 写入 ctx（推断定义 STUB S-22，`engine/CONDITION-KEYS-UPDATE.md` §2.4）。`up_slope_random(_later_half)`：`engine/sim.py` 随机点机制在上坡段内开赛预抽触发点（later_half 限后半程 `pos≥dist/2` 的坡段）、跨点一帧暴露实际值（STUB S-10，§2.5）。`exhaustive.py` 第三批已改原样透传，矩阵未跟上。
- **旧翻译错处**：① `rotation` 仅在 `==1/==2` 时与原生恰好等价（master 全量仅此两形：`==1`×6、`==2`×6），turn=4 赛道或非 `==` 运算符会被误译，且绕过原生 ctx 使 stub 暴露失效——原则错误、当前数据数值中性（矩阵池内含 rotation 条件者仅 1 个技能-格：g1-d2-s4 的 100201311）。② `up_slope_random→slope==1` 把「坡段内预抽随机点、跨点一帧」改成整段窗口：入坡即满足、可在坡内重复满足（冷却后），且 `later_half` 的后半程限制被丢弃——语义实质不同。矩阵池内含该键者 34 个技能-格（plain 26 + later_half 8）；新基线下其判定：plain 有效 15 / 能发动但无效 11，later_half 有效 1 / 能发动但无效 7。
- **修复**：`engine_condition` 改为原样透传（与 `exhaustive.py` 同口径，`rotation` 参数保留兼容不再使用），头注/报告 STUB 段/复现命令同步更新，报告解读段写死百分比改为由 cells 动态计算，`results.json` meta 新增口径/生成时间/引擎哈希。`test_matrix.py` 断言改为透传（含 turn=4/None）；matrix 4/4、exhaustive 5/5、engine 18/18 测试全过。optimizer 经 `matrix.inline_skill` 共用此函数，修复自动生效（其报告生成器内「rotation 恒真/恒假翻译、up_slope_random 坡段近似」为残留旧文案，属子任务B 文件、未代改，协调者留意）。

## 3. exhaustive 穷举（东京芝1600/差/智1700/预算1500，100 技能，seeds 0-8）

命令：`python3 exhaustive/exhaustive.py`（覆盖 canonical `results.json`/`EXHAUSTIVE.md`；旧口径 OBSOLETE 侧车已删除，重录版文件保留对照）。

| 判定 | 并行期重录（旧引擎） | **新基线** |
|---|---:|---:|
| 有效（含常驻） | 20 | **28**（有效 26 + 有效(常驻) 2） |
| 能发动但无效（含常驻无收益） | 64（62+2） | **61** |
| 不能发动 | 16 | **11** |

- 判定迁移 25 个：无效→有效 12、有效→无效 6、不能发动→无效 5、常驻无收益→常驻有效 2。变道修正改变比赛进程耦合，迁移双向存在，非单调改善；如 200681 マイルの支配者 有效→无效（发动 7/9→4/9、Δ中位 0.099→0），203041 トキメキハート 无效→有效（Δ中位 0.004→0.070s）。
- 无技能基线 9 seed：75.768–76.259s → 75.808–76.069s（逐 seed 变化 −0.253…+0.239s）。
- 组合（预算 1500）：beam 9 技成本 1500、配对Δ中位 0.227→**0.491s**（ids 201033/201071/201393/202611/203041/204111/204462/901361/105302111）；greedy 9 技成本 1450→1500、Δ中位 0.203→**0.500s**。9 seed 样本小、含进程耦合，勿作胜率解读。
- 单技期望Δ Top5：204462（0.0852s/160点）、201033 豪風一閃（0.0796/150）、201071 姉御肌（0.0682/120）、203041 トキメキハート（0.0663/180）、901361（0.0653/200）。
- 无效原因（按技能数）：加速未完成 19→20、封堵稀释 24→21、持续期错位 17→20、用时无改善 20→17、窗口不存在 16→11、PaseDown 稀释 8→8、目标速度上限 7→4。

## 4. validation 验证（field9 东京芝1600，100 场 + 配对 100 对）

命令：`python3 validation/validate.py --races 100 --paired-races 100 --seed-base 20261222`（覆盖 canonical `results.json`/`VALIDATION.md`）。

**数值与并行期重录版逐项全等**（全 JSON diff 仅口径注记与生成时间）：技能事件 1,368 次（13.68/场；200511 全身全霊 863、201351 食いしん坊 289 等分布不变）；有效性三层 有效 16 / 回复生效 3 / 未发动 4 / 限制不满足 22（跑法 13+距离 9）；配对去技能（field9-1-逃げ，100 对 CRN）用时收益均值 **+0.1180s**、中位 +0.1175s、标准差 0.1031s，名次收益均值 0.68，更好/相同/更差 52/41/7。原因见 §1：validation 重录进程本就运行于变道修正后的引擎，本次重跑为同引擎同种子确定性复现——这同时验证了管线确定性。逃占优格局（逃1 均名次 3.20/胜率 33%、逃2 3.70/27%，模型内）不变。

## 5. matrix 矩阵（32 格 × 80 技能 = 2,560 次单技能评估，seeds 0-4）

命令：`python3 exhaustive/matrix/matrix.py --workers=4`（全量重算覆盖 `cells/` 检查点，禁止跨引擎 `--resume`；耗时 4,229s，含并行任务 CPU 竞争）。

| 判定 | 旧版（变道前+旧翻译） | **新基线** |
|---|---:|---:|
| 有效（含常驻） | 900（35.2%） | **918（35.9%）**（859+59） |
| 能发动但无效（含常驻无收益） | 1,201（46.9%） | **1,184（46.3%）**（1,155+29） |
| 不能发动 | 459（17.9%） | **458（17.9%）** |

- 分组有效率新基线：跑法 逃 47.8% > 先 40.2% > 差 32.0% > 追 23.4%（旧 47.7/37.0/35.9/20.0，梯度保留、先/追升、差降）；距离 短 26.1%、英 26.4%、中 45.5%、长 45.5%（旧约 24/24/46/46）；地面 草 36.8%、泥 34.9%（旧 37.8/32.5，差距收窄至 1.9 个百分点）。
- 组合：32 格 beam（预算 1500）配对Δ中位的中位数 0.575→**0.657s**，范围 −0.009…1.551 → **0.029…1.976s**；旧最弱格泥短差（Δ中位 −0.009s、推荐不可靠）新基线 g2-d1-s3 为 0.221s，全矩阵无负 Δ 组合；新最弱格 g2-d1-s4（泥短追）0.029s/成本 380，仍属噪声量级、慎用。
- 无效原因 Top（按技能-格）：窗口不存在 459→458、用时无改善 417→445、持续期错位 286→298、加速未完成 281→228、封堵稀释 257→207、PaseDown 稀释 147→123。变道修正后封堵/加速类稀释减少，与 §3 同向。
- 差异归因不可拆分：变道修正与翻译修复同批生效（旧版两者皆无），单键归因需另跑消融，未做、不猜。

## 6. optimizer 优化器（子任务B V2：可习得性 + screen20/confirm30/holdout50）

并行情况：本任务开始时 optimizer 为 V1（`20085c3c…`，04:23 UTC）；子任务B 于 04:37 UTC 升级 V2 并完成两场景运行（东京 05:06、泥短 05:52 UTC，`OPTIMIZER-V2.md`），其运行已用冻结引擎 + 修复后 `matrix.inline_skill`，但 `matrix_comparison` 读的是旧矩阵 cells。本任务在矩阵基线落盘、B 空闲后以当前版 `51b58e65…`（05:52 UTC 版）统一重跑两场景并重生成报告，命令：

```bash
python3 optimizer/optimizer.py run --ground turf --distance-type mile --style sashi \
    --stats 2200,1700,1700,1300,1700 --budget 1500 --workers 4 \
    --out optimizer/results/tokyo-turf-mile-sashi-v2.json
python3 optimizer/optimizer.py run --ground dirt --distance-type short --style nige \
    --stats 2200,1700,1700,1300,1700 --budget 1500 --workers 4 \
    --out optimizer/results/dirt-short-nige-v2.json
python3 optimizer/optimizer.py report optimizer/results/tokyo-turf-mile-sashi-v2.json \
    optimizer/results/dirt-short-nige-v2.json --out optimizer/OPTIMIZER-V2.md
```

数值见 §6.1（重跑后填）。V1 数值（东京拐点 770 点 confirm J0.518/holdout 0.328 反转；泥短拐点 1250 点 J0.478）为旧种子块+旧翻译口径，已被 V2 取代、不得混比。**若子任务B 后续再改 optimizer，协调者须以其完成版哈希再跑一轮**（本节哈希为据）。

### 6.1 重跑数值

与子任务B 首跑对比：两场景单技判定、拐点推荐、holdout 拐点 J 逐项全等（同引擎同种子确定性）；差异仅在矩阵组合候选更新后 confirm 前沿构成（东京 confirm 最优由 B 首跑的 1500 点变为 1110 点）与 `matrix_comparison` 改读新矩阵 cells。

- **东京芝1600 差**（池 104，4,680 场）：判定 有效 23（21+常驻2）/ 能发动但无效 66（64+2）/ 不能发动 15。拐点推荐成本 **940**、confirm J **0.3973**、ids [203591, 204171, 204911, 901361, 113101111]，holdout J **0.2731**（收缩明显，低成本候选定位不变）；confirm 最优 1110 点 J0.4309、holdout 0.321；新矩阵 beam（1400 点、矩阵Δ中位 0.177s）holdout J0.2402。
- **中山泥1200 逃**（池 104，7,660 场）：判定 有效 41（38+常驻3）/ 能发动但无效 45（44+1）/ 不能发动 18。拐点=confirm 最优，成本 **1420**、confirm J **0.4853**、ids [200973, 202041, 202261, 203041, 203181, 203461, 102002121, 113101111]，holdout J **0.4979**（未反转）；新矩阵 beam（1430 点、矩阵Δ中位 0.292s）holdout J0.3923。
- 明细 `optimizer/results/*-v2.json`，报告 `optimizer/OPTIMIZER-V2.md`（已由重跑结果重生成）。

## 7. repo-package 重打包

见 §7.1（打包后填）。原则：无密钥、无数据本体（data 仅 `MANIFEST.md` + 哈希清单 `DATA_FILES.md`），`PACKAGE_MANIFEST.json`/`SUBMIT.md` 更新，推送仍待用户批准。

### 7.1 打包结果

命令：`python3 validation/build_package.py`（白名单本批扩展：新增 `BASELINE-RERUN-2026-12-22.md`、`exhaustive/matrix/*.py|md`、`optimizer/*.py|md`+`optimizer/results/*.json`、`replay/*.py|md`、`validation/RERECORD-REPORT.md`；`engine/*.md` 现含 CONDITION-KEYS-UPDATE/LANE-SPEED-RECONCILE/STUB-CLEARANCE）。

- 结果：**packaged=47、excluded=1、missing=[]、data_inventory=1145、validation=ok**，包体 2.7MB。唯一排除：`exhaustive/matrix/results.json`（2,893,762 B，超 512KB 上限，manifest 登记原因；矩阵代码+报告入包，明细 JSON 本地保留）。
- 校验：manifest 47 项 path/size/sha256 与包内文件逐项复核全等；包内无 secret/token/credential/.env/.pem/race-manifest 命名文件（唯一含 key 字样者为 `engine/CONDITION-KEYS-UPDATE.md`，系技能条件键文档、非凭据）；全包凭据形态字符串扫描（ghp_/github_pat_/sk-/AKIA/PRIVATE KEY/Bearer）零命中；`track_model/data/` 仅 `MANIFEST.md`+`DATA_FILES.md`（哈希清单），无数据本体（无 .mdb/.db/大 JSON）。
- `SUBMIT.md` 已更新：生成时间、47 文件清单、.gitignore 例外新增 `!track_model/optimizer/results/*.json`、commit 草稿数值更新为新基线（100 场/1,368 事件/配对名次收益 0.68/用时收益 0.118s）。**未推送，待用户批准**（SUBMIT.md 明示）。
- 注意：打包时点之后若 optimizer/engine 再有改动，须重打包并以新 manifest 哈希为准。

## 8. 未尽与提醒

- `DELIVERY.md` 未改（协调者追加）；其中穷举/矩阵/优化器旧数字已被本基线取代。
- order_rate 取整仍为 C 级推断（S-20）；rotation=turn 为推断（S-22）；up_slope 随机点区间为推断（S-10）——代码/逐帧数据证伪任一，相关结论须重录。
- 真实逐帧验证数据仍为最大缺口；本基线全部为模型内相对量。
- 运行时备注：validation/matrix 首轮重跑曾被 runtime 重启中断（无文件落盘、cells 未更新），已全量重跑完成；CPU 配额 1.5 核且与子任务B 并行竞争，墙钟耗时不代表引擎性能。
