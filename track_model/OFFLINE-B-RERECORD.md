# 离线迭代线 B：穷举单格 / 优化器重录盘点与小样本验证

> 2026-12-25 凌晨。本地 `uma-track-model` 离线盘点，未进入 `uma-race-lens`、未推送、未改引擎/脚本代码。
> 背景：`MODEL-ITERATION-THIRD.md` §3/§6——折半翻默认后矩阵 32 格已整批重录
> （有效 1153/2560=45.0%，口径 `stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24`），
> 穷举单格与优化器未随批重录、仍旧口径，与矩阵**不得混比**。
> 本文全部 Δ/用时为**模型内相对量，非真实胜率**。

## 1. 结论先行

1. **现有单格/优化器结果全部是第五批旧口径**（`batch5-patches01-06+gallop-2026-12-22`，
   2026-12-22 生成），既无折半，也无其后落地的 lane_type 真求值、封堵梯形、mioX 购买层/消融。
   所以下一次重录不是「只差折半」，而是整批口径跃迁，数值与旧文件只能对照、不得混比，
   也不能把新旧差归因于折半单机制（见 §4 样本：同引擎内关折半的基线也已偏离旧文件）。
2. **两条路径都已自动继承新默认**：`exhaustive.py` 与 `optimizer.py` 构造 cfg 时均不写
   `stat_half_over1200`，引擎 `cfg.get("stat_half_over1200", True)` 默认开。
   小样本 CRN 实测：省略（default）与显式 `True` 逐 seed 完全一致，`meta.stat_half_over1200=true`。
3. **但现在直接跑全量会产出「新数值、旧标签」的污染文件**：`exhaustive.py` 的
   `CALIBER_VERSION/CALIBER_NOTE` 仍写第五批，`optimizer.py` 报告生成器标题/文案仍写
   patches01-03/第五批且结果 JSON 无 caliber 字段。重录前必须先修标签（§6 规格第 1 步），
   这是本次未直接全量重录的原因，不是算力原因。
4. 成本可控：单格约 9–15 分钟（单线程），优化器每场景约 50–60 分钟（workers=4），
   两场景串行约 1.7–2 小时。规格见 §6，可直接执行。

## 2. 现有结果口径盘点

### 2.1 穷举单格 `exhaustive/`

| 文件 | 口径 | 规格 | 结果头条（旧口径，仅对照） |
|---|---|---|---|
| `results.json` + `EXHAUSTIVE.md`（2026-12-22 11:18 UTC） | `batch5-patches01-06+gallop-2026-12-22`（meta.caliber_version 实读） | 东京芝1600（10602）差，9 人场逃1先3差3追2，焦点速1700级/耐1100/力1200/根800/智1700，池 100（专项+进化抽样），9 seed（0–8）CRN，预算1500 | 有效41+常驻1 / 能发动但无效43+常驻无收益1 / 不能发动14；基线中位约75.8s |
| `results-rerecord-2026-12-22.json` + `EXHAUSTIVE-rerecord-2026-12-22.md` | `condkeys-v2-2026-12-22`（更旧） | 同上 | 仅历史对照 |
| `matrix/results.json` + `matrix/cells/` 32 格（2026-12-24） | **`stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24`（新口径，已重录）** | 草/泥×短/英/中/长×逃/先/差/追，焦点速2200/耐1700/力1700/根1300/智1700，对手8匹同属性±20，池80/格，5 seed（0–4）CRN | 有效1153/2560=45.0%（模型内相对量） |
| `matrix/results-pre-half-20261224.json` | 折半前梯形口径 | 同矩阵 | 有效1079=42.1%，仅对照 |

注意单格与矩阵本就不可直比（属性、场构成、seed 数、池大小全不同，`matrix.py` 头注明示）；
重录单格时应**保持其原协议不变、只换引擎口径**，否则变成新实验、失去与旧单格的对照意义。
是否把单格属性对齐到 2200 档是另一个决策，不应混进本次重录。

### 2.2 优化器 `optimizer/`

| 文件 | 口径 | 规格 | 成本实录 |
|---|---|---|---|
| `results/tokyo-turf-mile-sashi-v3.json` + `OPTIMIZER-V3.md` 东京节 | 第五批冻结引擎（engine/sim.py 哈希 `e95ddbb7…`，与现行 `7f47a39a…` 不同）；无 mioX 购买层，LOO 为整技删除 | 东京芝1600差，速2200/耐1700/力1700/根1300/智1700，池104（专项72+通用24+进化8），screen20/confirm30/holdout50 seed（3000–3249），预算1500 | 6980 场，3194.3s（workers=4） |
| `results/dirt-short-nige-v3.json` + `OPTIMIZER-V3.md` 泥短节 | 同上；**拐点含进化技102002121与其原技200541同选，按现行购买层非法，J 不可作构筑结论**（报告横幅已标注） | 中山泥1200逃，其余同上 | 8780 场，3057.0s（workers=4） |
| `results/*-v2.json`、`*-nige.json` 等、`OPTIMIZER-V2.md`/`OPTIMIZER-REPORT.md` | 更旧引擎 | — | 仅历史对照 |

现行 `optimizer.py` 代码已含 mioX 购买层（背景/实际价/前置抵扣/进化原技互斥）与 inert 消融，
但 v3 结果是补丁前冻结口径——**代码与结果口径已脱节**，重录后泥短拐点必然变化（非法组合被排除），
这与折半无关，报告时须分开归因。

### 2.3 引擎哈希漂移（实读）

- 第五批冻结：`engine/sim.py e95ddbb7…`、`engine/skills.py 4dd4e15a…`。
- 现行：`engine/sim.py 7f47a39a…`、`engine/skills.py f1b5763a…`；
  `__init__/course/params/rng/wizbuff` 与第五批一致。
- 即漂移集中在 sim/skills（折半默认、lane_type、梯形等），与口径跃迁叙述一致。

## 3. 脚本入口

```bash
# 穷举单格（无 workers 参数，单线程；默认覆盖 results.json/EXHAUSTIVE.md，务必带后缀或先备份）
python3 exhaustive/exhaustive.py --out-suffix -half-20261225
# 可选：--background id,id --actual-prices id:price,... --budget 1500

# 优化器（两场景，workers=4；评估缓存自动按指纹失效，见 §5）
python3 optimizer/optimizer.py run --ground turf --distance-type mile --style sashi \
    --stats 2200,1700,1700,1300,1700 --budget 1500 --workers 4 \
    --out optimizer/results/tokyo-turf-mile-sashi-v4.json
python3 optimizer/optimizer.py run --ground dirt --distance-type short --style nige \
    --stats 2200,1700,1700,1300,1700 --budget 1500 --workers 4 \
    --out optimizer/results/dirt-short-nige-v4.json
python3 optimizer/optimizer.py report \
    optimizer/results/tokyo-turf-mile-sashi-v4.json \
    optimizer/results/dirt-short-nige-v4.json --out optimizer/OPTIMIZER-V4.md

# 矩阵（已重录，本次不跑；--resume 仅同引擎哈希可用）
python3 exhaustive/matrix/matrix.py --workers=4
```

## 4. 小样本验证（已做，限时 CRN）

方法：同 seed/同场/同技能，仅 cfg 的 `stat_half_over1200` 三变体
default（省略，即两脚本现行写法）/显式 True/显式 False；技能取单格旧 Top 池内
201033 豪風一閃、200681 マイルの支配者、200601 乗り換え上手（force 关抽签）。
共 168 场，106.9s（约 0.64s/场单线程）。样本只验口径继承，不作技能强度结论。

### A. 穷举单格原样（东京1600差，低属性场，seed 0–8）

| 变体 | meta 折半 | 基线中位s | 201033 Δ中位（发动） | 200681 Δ中位（发动） | 200601 Δ中位（发动） |
|---|---|---:|---|---|---|
| default（省略） | true | 76.098 | 0.033（9/9） | 0.000（3/9） | 0.197（9/9） |
| 显式 True | true | 76.098 | 0.033（9/9） | 0.000（3/9） | 0.197（9/9） |
| 显式 False | false | 75.922 | 0.000（9/9） | 0.000（2/9） | 0.266（9/9） |

### B. 优化器原样场（2200/1700/1700/1300/1700 差，screen 种子子集 3000–3004，非完整 screen20）

| 变体 | meta 折半 | 基线中位s | 201033 Δ中位（发动） | 200681 Δ中位（发动） | 200601 Δ中位（发动） |
|---|---|---:|---|---|---|
| default（省略） | true | 75.581 | 0.003（5/5） | 0.000（2/5） | 0.050（4/5） |
| 显式 True | true | 75.581 | 0.003（5/5） | 0.000（2/5） | 0.050（4/5） |
| 显式 False | false | 75.120 | 0.029（5/5） | 0.022（3/5） | 0.005（3/5） |

读法（模型内相对量，非胜率）：

- **default 与显式 True 在两条路径逐 seed 完全一致**（基线与逐技 Δ 全同），
  证明重录无需改 cfg 构造，新默认已被继承。
- 同引擎内折半效应：基线中位 A +0.176s、B +0.461s（属性越高、>1200 部分越多，效应越大，
  与折半机制方向一致）。逐技 Δ 中位在 5–9 seed 下噪声大、且发动场次随进程改变，
  **不得据此判技能变强/变弱**，须全量重录后看分布。
- A 的显式 False 基线（75.922）与旧文件基线（约75.8、逐 seed 全不同）仍有差，
  证明新旧差 = 折半 + lane_type/梯形/购买层等累计漂移，不能单归因折半。
- 200681 在 A 新口径仅发动 3/9（旧文件 9/9）：进程/位置类条件对口径跃迁敏感，
  全量重录时预计有可观换桶（矩阵先例：逐技能-格换桶 27.5%），报告须给换桶表而非只给净差。

## 5. 重录成本与风险点

| 项 | 场次量级 | 实录/估算耗时 | 备注 |
|---|---|---|---|
| 穷举单格全量 | 池100×9 seed + 组合复核/消融 | 第五批实录 517s；按样本 0.64s/场估 9–15 分钟单线程 | 无并行参数；无缓存，重启全丢 |
| 优化器单场景 | 6980–8780 场 | 实录 3057–3194s（workers=4），估 50–60 分钟 | 评估缓存分块落盘，重启可续 |
| 优化器两场景串行 | 约 1.6 万场 | 约 1.7–2 小时 | 两场景并行会抢 4 核，不建议 |
| （对照）矩阵 32 格 | 2560 技能-格×5 seed+组合 | 折半批 resume 段 1758s/12格（workers=4） | 已完成，不重跑 |

风险点：

1. **标签污染（主风险）**：`exhaustive.py:33-39` CALIBER 仍第五批；
   `optimizer.py` 报告生成器（1622/1627 行等）仍 patches01-03/第五批文案，结果 JSON 无 caliber 字段。
   不修标签直接跑 = 新数值冒充旧口径，比不跑更糟。
2. **覆盖旧文件**：单格默认覆盖 `results.json/EXHAUSTIVE.md`，优化器 `report` 默认覆盖
   `OPTIMIZER-V3.md`。必须先备份/改名或用新后缀（v4 / -half-日期），旧口径文件保留对照。
3. **优化器缓存**：`results/.eval-cache-10602-s3.jsonl` 为旧引擎缓存；指纹含
   sim/course/params/skills/rng 哈希，引擎已变会自动整文件作废（安全）。
   但指纹**不含** `wizbuff.py` 与 `exhaustive.py/matrix.py/optimizer.py` 本身——
   若重录中途改这些文件，缓存不会失效；重录期间冻结代码，或手动删缓存/用 `--no-cache`。
   泥短场景缓存文件当前不存在（只有 10602-s3 一份）。
4. **矩阵 resume 误用**：`matrix.py --resume` 只看检查点文件存在、不验哈希
   （头注要求同哈希才可 resume，代码未强制）。本次不跑矩阵；将来跨口径重录前须先移走 `cells/`。
5. **归因混杂**：本次重录同时引入折半+lane+梯形+购买层。报告须声明整批口径跃迁，
   换桶/拐点变化不单归因折半；泥短旧拐点非法组合消失是购买层效应。

## 6. 可执行重录规格（建议整批一次做完）

1. **先修标签（小改动，须单独确认后执行）**：
   - `exhaustive.py`：`CALIBER_VERSION` 改为与矩阵一致的
     `stat-half-default+trapezoid+lane_type+miox-purchase-2026-12-24`（或带新日期的同义串，
     但须与矩阵口径串可对账），`CALIBER_NOTE` 同步改写并注明第五批仅对照。
   - `optimizer.py`：结果 JSON 增加 `caliber` 字段（同上口径串）；报告生成器标题/变更文案
     改为 V4/新口径，删除 patches01-03 旧文案；`optimizer/README.md` 同步。
   - 顺带把缓存指纹补上 `wizbuff.py`（及 exhaustive/matrix/optimizer 三脚本哈希）。
2. **备份旧口径**：`exhaustive/results.json`、`EXHAUSTIVE.md` 改名加 `-batch5-20261222` 后缀；
   优化器 v3 文件保留原名不动，新结果用 `-v4.json` / `OPTIMIZER-V4.md`。
3. **跑单格**：`python3 exhaustive/exhaustive.py --out-suffix -half-20261225`（或修标签后用默认名），
   预计 9–15 分钟；核对 meta.caliber_version、engine_sha256 与现行哈希、池=100、seed 0–8。
4. **跑优化器两场景**（命令见 §3，串行，预计共 1.7–2 小时）；
   核对 engine_hashes 为现行哈希、caliber 字段、泥短拐点无进化/原技同选。
5. **出对照报告**：单格有效/无效/不能分布 + 与第五批逐技能换桶表；
   优化器两场景拐点/帕累托/holdout 与 v3 对照并分开标注购买层效应；
   全部数字标注模型内相对量非胜率，旧口径仅对照不得混比。
6. **验收**：三处（矩阵/单格/优化器）口径串一致、引擎哈希一致后，
   `MODEL-ITERATION-THIRD.md` §6 该待办才算关闭；在此之前单格/优化器结论仍按旧口径引用。

## 7. 本次未做

- 未全量重录单格/优化器（标签未修，先跑会污染，见 §5.1；规格已给全）。
- 未改任何代码/结果文件，未进入 `uma-race-lens`，未推送。小样本脚本在 `/tmp/offline_b_sample.py`（临时，未入仓）。
