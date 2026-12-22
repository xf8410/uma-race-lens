# 历史结果按新条件键口径重录报告（RERECORD，2026-12-22）

证据纪律：以游戏代码/参数/master 实物为准；以下 Δ、名次、发动次数均为**模型内相对量，非真实胜率/发动率**。机制依据见 `engine/CONDITION-KEYS-UPDATE.md`，技能条件/效果实物 `data/master-cdn/skill_data.json`（2,255 行），参数实物 `data/race-paramdefine.json`，赛道 `data/courses.json` course_id=10602。

## 1. 口径版本（新旧分界）

- **新口径 `condkeys-v2-2026-12-22`**：条件键补齐 65 键（名义覆盖 127/138 键、9,899/9,959 项，剩余 11 键/60 项 STUB S-24）；`order_rate` 改四舍五入名次阈值 `rank_round`（9 人 `>50` 即 ≥6 名，**C 级推断 S-20**，无代码实证）；CRN 子流配对（`engine/rng.py`）；`rotation`/`up_slope_random(_later_half)` 引擎原生求值。
- **旧口径**：上述补齐/取整之前的引擎。旧结果保留但已标注作废（MD 顶部横幅 + `results.json.OBSOLETE.txt` 侧车），**不得与新口径混比**。
- 引擎实物哈希（重录时）：`engine/sim.py` sha256 `503a5b5ada5813281101eded1ce06fd5caaf1ee48d632df56423b0ff282f97bb`；`engine/skills.py` sha256 `81fd53ab03e461f15f4159cafe47c19004615ed9c13f53799c5e393cf865b6e4`。新结果 JSON meta 内含口径版本、生成时间、种子登记与引擎哈希。

## 2. 旧口径盘点（重录对象）

| 结果 | 旧文件（作废保留） | 旧生成时间 | 状态 |
|---|---|---|---|
| 100 技能穷举（东京芝1600/差/智1700/预算1500） | `exhaustive/results.json`（sha256 `e66142d3…bec6e`）、`exhaustive/EXHAUSTIVE.md` | 2026-12-22 03:01 UTC（条件键补齐 03:11–03:18 之前；且脚本残留 rotation→always、up_slope_random→slope==1 旧翻译，本次已删除） | 已重录 |
| 验证 100 场 + 有效性三层 | `validation/results.json`（sha256 `8c7e819f…a49d`）、`validation/VALIDATION.md` | 2026-12-22T02:50 UTC（更早，还在 CRN/P0 修复之前） | 已重录 |
| 配对去技能 Δ（field9-1-逃げ 去 5 技，100 对 CRN） | 同上 validation 文件内 `paired_crn` | 同上 | 已重录 |
| 多赛道矩阵 32 格 | `exhaustive/matrix/results.json` | 2026-12-22 04:07 UTC（新引擎重算） | 按任务说明不重录；**注意** `matrix.py` 仍保留 rotation/up_slope_random 旧翻译，与 condkeys-v2 的引擎原生求值不完全一致，涉及该两键的格子结论宜另行核对（本次未改矩阵） |

新文件：`exhaustive/results-rerecord-2026-12-22.json`（sha256 `8383e9f1…4215`）、`exhaustive/EXHAUSTIVE-rerecord-2026-12-22.md`、`validation/results-rerecord-2026-12-22.json`（sha256 `085636cf…66`）、`validation/VALIDATION-rerecord-2026-12-22.md`。

## 3. 复现命令与种子登记（固定种子，与旧口径同种子以便对照）

```bash
python3 exhaustive/exhaustive.py --out-suffix=-rerecord-2026-12-22
# 单技能/组合配对 CRN seeds 0..8（9 seed，焦点差马同 seed 配对，force 关抽签、期望乘发动率）
python3 validation/validate.py --races 100 --paired-races 100 --seed-base 20261222 --out-suffix=-rerecord-2026-12-22
# 分布 seeds 20261222..20261321；配对 seeds 20361222..20361321（seed_base+100000），两臂同 seed
```

脚本改动：两脚本新增 `--out-suffix` 与口径 meta（默认行为不变）；`exhaustive.engine_condition` 改为原样透传（删除旧翻译），`exhaustive/test_exhaustive.py` 对应断言已更新。

## 4. 100 技能穷举：新旧差异

池不变（同 100 个 id，含继承固有 25 + 进化 10），无技能基线 9 seed 用时**逐 seed 全等**（76.259/75.975/75.823/75.919/75.942/75.768/75.966/75.768/75.902s）——物理与随机流未变，差异纯来自条件求值口径。

| 判定 | 旧 | 新 |
|---|---:|---:|
| 有效 | 19 | **20** |
| 能发动但无效 | 54 | **62** |
| 能发动但无效（常驻无收益） | 2 | 2 |
| 不能发动（窗口不存在/未满足） | 25 | **16** |

- 判定迁移共 10 个：不能发动→能发动但无效 9 个，能发动但无效→有效 1 个；无反向迁移。单技能 Δ 中位变化 >0.001s 者仅 2 个（最大 +0.099s）。
- **200681 マイルの支配者**（`distance_type==2&phase_laterhalf_random==0&order_rate<=50`）：发动 4/9→7/9，Δ中位 0→0.099s，期望Δ 0→0.0938s，无效→有效，跃升 Top1（与 204462 并列期望 0.0938s）。即 order_rate 取整后 5 位（旧连续口径 55.6%>50 不发）可发动——S-20 推断口径的直接后果，推断若被代码证伪此结论随之反转。
- **200701 豪脚**（`order_rate>50`）：发动 9/9→8/9，Δ中位 0.016→0.013s，仍有效（取整后 5 位不再满足 >50，与上条镜像）。
- 不能发动→能发动但无效 9 个：202671 ハイボルテージ、204691、900821 Shining Runway、900901、900931 幸せの青い光、901291、910421 Oh!bento-magic☆、910781（均为 `order_rate<=50` 型，发动 1–2/9、Δ≈0）；203151 本能の解放（precondition `compete_fight_count>0` 补齐后发动 0→9/9，Δ仍≈0）。**能发动≠有效**：9 个新发动者全部仍判无效。
- 无效原因（按技能数）：窗口不存在 25→16，用时无改善 15→20，持续期错位 14→17，加速未完成 18→19，封堵稀释 25→24，PaseDown 稀释 9→8，目标速度上限 6→7，其余不变。
- stub_hits 并集：旧 6 类（compete_fight_count/is_behind_in/lane_type/order_rate_out50_continue/same_skill_horse_count/effect-type:8）→新 3 类（is_behind_in/lane_type/effect-type:8，均为 S-24 剩余未支持或未映射效果）。
- 组合（预算 1500）：旧 beam=greedy 同为 9 技成本 1490、配对Δ中位 0.265s；新 **beam 9 技成本 1500、Δ中位 0.227s**（含 200681、203941，去 201043、202611；各 seed [0.613, 0.571, 0.183, -0.28, 0.131, 0.241, 0.631, -0.152, 0.227]，含负值、波动大）；新 **greedy 9 技成本 1450、Δ中位 0.203s**。组合 Δ 下降主因是入选集变化与逐 seed 进程耦合，非单技能变弱；9 seed 样本小，勿作胜率解读。

## 5. 验证 100 场 + 配对去技能 Δ：新旧差异

field9（逃2先3差2追2，东京芝1600），分布 seeds 与配对 seeds 均与旧口径相同。

- 技能事件总数 **443 → 1,368**（4.43→13.68/场）。主增量 **200511 全身全霊 0→863 次**（9 马各 93–99/100 场；条件 `is_lastspurt==1&phase_firsthalf_random==3`，master 实物）；其余：100501 Nemesis 56→68、101001 Never Say Never 20→56、100301 10→17、100601 6→17、100401 3→10、100201 57→46、100101 3→2、201351 食いしん坊 288→289。旧验证生成于多轮引擎修复之前，增量不可全部归因于条件键补齐一项。
- 有效性三层（45 条马×技能）：有效 7→**16**，未发动 13→**4**，回复类生效 3→3，限制不满足（跑法 13/距离 9）不变。stub 命中：`furlong` 94→0（已补齐），`is_behind_in` 100→100（S-24 剩余，101201 無二無三なる一条の路 仍 0 发动）。
- 名次分布（均名次/胜率%，模型内）：逃1 2.69/49→3.20/33，逃2 3.32/20→3.70/27，先3 4.19/11→4.88/12，先4 3.81/13→3.86/10，先5 4.82/4→4.33/10，差6 5.67/1→6.05/5，差7 6.31/1→5.84/3，追8 7.14/0→6.47/0，追9 7.05/1→6.67/0。逃占优格局减弱但仍在（模拟内推断，非真实胜率）；全员技能（尤其全身全霊）普遍发动后差距压缩。
- **配对去技能 Δ**（目标 field9-1-逃げ，去 100201/200511/201351/200732/200612，100 对 CRN）：用时收益均值 **+0.0851s → +0.1180s**，中位 0.0665→0.1175s，标准差 0.2565→0.1031s；名次收益均值 0.34→0.68，中位 0→1；有技能更好/相同/更差 40/34/26 → **52/41/7**。旧 Δ 因目标马技能几乎不发动而接近噪声，新口径下技能实际发动、Δ 更稳定；仍为模型内反事实，非真实收益。

## 6. 测试

- `python3 tests/test_engine.py`：18/18 PASS（含 order_rate 取整、CRN 子流两项验收）。
- `python3 exhaustive/test_exhaustive.py`：5/5 PASS（含新透传断言）。
- `python3 exhaustive/matrix/test_matrix.py`：4/4 PASS（未改矩阵）。

## 7. 未尽与提醒

- `DELIVERY.md` 中穷举/验证旧数字（有效19、443次、Δ+0.085s 等）已过期，应以本报告新数字替换（本次未改 DELIVERY，避免与并行批次冲突）。
- `repo-package/` 内为旧口径副本，推送前须按新文件重打包。
- order_rate 取整为 C 级推断（S-20）：200681 等结论对其敏感，待 IL2CPP 条件求值代码证实/证伪。
- 矩阵 rotation/up_slope_random 旧翻译问题见 §2 表注。
