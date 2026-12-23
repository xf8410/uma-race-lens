# mioX 购买层约束与消融口径补进（夜间任务2）

> 日期：2026-12-22 夜。思想来源 `../uma-team-repos/MIOX-DEEPDIVE.md` §2.2/§3.1/§5（P0 两项）。
> mioX 两仓 GPL-3.0-or-later：**借思想不搬代码**，本实现为我方独立设计；数值以 master-cdn 实物为准，
> 国服数值/BWIKI 数据/单马期望引擎/22 映射均未借。本地落盘，**未推仓**（repo-package 亦未同步）。

## 0. 结论先行

1. **配对去技能风险核查：实锤存在，且已在既有结果中 materialize。**
   - 优化器构筑审计 LOO 此前为整技删除（`rest = ids - drop`），引擎 S-13 反事实亦为整技删除：
     依赖发动史的技能（`activate_count_*`/`is_activate_*`/`is_used_skill_id`）会被连带杀死，
     其收益被重复记到被删技能头上。构造实证：回复技 inert 时依赖 `activate_count_heal>=1`
     的技能照常发动，整技删除则永不发动（`tests/test_engine.py::test_inert_ablation_keeps_activation_history`）。
   - 穷举/矩阵 beam·greedy 此前只查预算+重复，**进化技可与原技同选叠加**：第五批穷举 greedy
     组合含 乗り換え上手(200601)+其进化 フィナーレの先頭へ(104001221) 同选（成本 1390、
     配对 Δ中位 0.686s 为叠加口径、不可作构筑结论）；矩阵 64 个组合中 3 个同类非法。
   - 穷举 `inline_skill` 此前不带 `id`，`is_used_skill_id` 永不匹配、CRN 按名键控（矩阵侧已有 id）。
   - 贪心候选按单技期望 >0.005 预筛：计数型前提技单技期望可为 0（前提缺失），此前被永久排除在候选外。
     master 全量发动史依赖技：白 52/891、金 10/359、进化 105/703；第五批穷举池 100 技中 1 技
     （901311，`is_activate_other_skill_detail` 依赖，被判不能发动）。
2. **购买层已补进优化器+穷举**（共享实现 `exhaustive/exhaustive.py::purchase_*`，优化器 import 复用）：
   实际价、背景技能、金/白与○/◎替换不叠加、前置抵扣、进化方向互斥；无背景/实际价时
   增量价=列表价，旧口径数值不变（但搜索合法性收紧，非法组合不再产出）。
3. **消融口径已切换**：引擎新增 `inert` 标记（只去效果、保留发动/冷却/发动史/事件）与
   `benefit_mode="counterfactual_inert"`；优化器 LOO 主口径改 inert、整技删除作对照；
   穷举组合附双口径 ablation + `dependent_ids`。两口径差值即发动史/前提耦合量。

## 1. 购买层设计（我方口径，非游戏事实声明）

| 约束 | 实现 | 证据/标注 |
|---|---|---|
| 实际价 | `--actual-prices id:price,...`（优化器/穷举 CLI）；语义定义为**从零购入总价（含下位前置）**，界面显示价由用户填 | 提示折扣率 master 表内无定案数值（既有结论），故实际价只能用户输入，不推算冒充 |
| 背景技能 | `--background id,...`（已学/固有）：参战不计预算，基线=仅背景，单技 Δ=增量收益；继承固有带 succession 标记 | 背景规格取效果量最大分支注入（与池内单分支 STUB 一致） |
| 金/白、○/◎替换不叠加 | 同 `group_id` 不可共存；参战集 `effective_ids` 以高档替换背景低档（档位序=稀有度→列表价）；降级/同档/重复购背景技判非法 | group 结构实物：多成员组 385，金+白组 349；○90<◎110<金130 类分布直读 |
| 前置抵扣 | 增量价 = 总价（实际价优先、否则列表价）− 背景被替换前置总价，下限 0；逐技明细 `credit/price_source` | **列表价抵扣只是模型估计**：need_point 金价与同 group 最高白价 312/349 组相等，零增量估计标 `price_uncertain`，须实际价复核，不得当免费技能；效率分母下限 10pt 防零价支配搜索 |
| 进化方向 | 同原技多进化互斥 + 同进化槽互斥（优化器 `evolution_key`=卡+rank/剧本+原技，源 master 进化三表；穷举=原技键）；进化替换原技 | 实物：同卡同 rank 多方向 88 组；剧本进化同原技跨剧本多方向 9 个原技；talent 映射同原技多进化 91 个原技 |
| 预算 | 按增量价计（背景沉没成本不计） | 无背景/实际价时与旧 need_point 预算一致 |

未做/局限：池构建仍同 group 只保留最高稀有度（白/○不入池，故「便宜白 vs 金」选择只在
背景已有白→升级金、或实际价输入时体现；全档位入池会改抽样口径与结果可比性，留待重录决策）。
进化技列表价仍为原技代理价（rarity6 无 need_point 实物），抵扣后零增量同标 uncertain。
固有技（rarity5）作背景可参战，但其进化方向与本体固有分档（绿技能数分档）未建模。

## 2. 消融口径

- **引擎 `inert`**（`engine/skills.py::normalize_skill` + `engine/sim.py::_check_skills`）：
  条件判定、冷却、发动史（`activated_skill_ids`/detail_one/ability_types/`activation_log`
  含 heal 计数与 succession）、事件照常；效果不评估不施加，事件标 `inert=True`、
  `effective=False`、原因「消融inert:只去效果保留发动」，三层判定不误读为技能本身无效。
  被动绿技 inert 不结算属性（被动本就不记发动史，此点与 mioX 口径的差异已明示）。
  type10 出闸延迟 inert 同样不结算。
- **S-13 反事实**：新增 `benefit_mode="counterfactual_inert"`（字段
  `counterfactual_inert_benefit_sec/_rank_gain`），原整技删除口径保留对照，默认结果不变。
- **优化器构筑审计**：LOO 主口径 inert（`loo_marginal_J`），整技删除
  `loo_removal_marginal_J` 对照，`dependent_ids` 标注构筑内依赖本技发动史者
  （`is_used_skill_id==本技` 或计数型历史键）；报告表双口径并列。
- **穷举组合**：beam/greedy 组合附 `ablation[]`（inert/删除双边际中位 + dependent_ids）。
- **依赖标注**：单技结果带 `dependency{history_keys,used_skill_ids,history_dependent}`；
  前提依赖技未发动时原因单列「前提依赖发动史（不等于真不能发动）」。
- **候选不永久剔除**：前提依赖技额外纳入优化器搜索候选（上限 8，仍受可习得性过滤）；
  贪心本就逐轮重算边际。穷举 beam 候选同理额外纳入（上限 8）。

## 3. 改动文件

- `engine/skills.py`、`engine/sim.py`：inert 标记与消融语义、counterfactual_inert。
- `exhaustive/exhaustive.py`：购买层共享实现（`purchase_legal/purchase_cost/effective_ids/
  dependency_info/dependent_ids_of/parse_*`）、`inline_skill` 带 id、背景基线与增量单技评估、
  beam/greedy 合法性、组合双消融、CLI `--background/--actual-prices/--budget`。
  矩阵（`exhaustive/matrix/matrix.py`）经 beam/greedy 自动获得合法性约束（未改矩阵代码）。
- `optimizer/optimizer.py`：Evaluator 背景/inert（缓存键含 inert、指纹含背景/meta）、
  `combo_legal` 委托购买层、run_scenario 背景/实际价/进化键/增量价、候选前提技、
  矩阵组合合法性过滤、审计双消融、CLI 与报告口径；`optimizer/README.md` 用法。
- 测试：`tests/test_engine.py`、`exhaustive/test_exhaustive.py`、`optimizer/test_optimizer.py` 各新增用例。

## 4. 测试结果

- `exhaustive/test_exhaustive.py`：7/7 通过（含新增购买层替换/抵扣/实际价/进化方向、
  依赖标注与 beam·greedy 合法性）。
- `exhaustive/matrix/test_matrix.py`：4/4 通过（矩阵经 beam/greedy 获得合法性约束）。
- `tests/test_engine.py`：新增 `test_inert_ablation_keeps_activation_history` 与既有
  `test_counterfactual_benefit_mode` 通过（inert 保留依赖者发动、整技删除杀死依赖者、
  counterfactual_inert 字段、被动 inert 不结算）。引擎全量测试未跑（夜间共享 CPU 争用，
  单场模拟墙钟被放大数倍；改动为 opt-in 标记，默认路径仅多一次 bool 判断）。
- `optimizer/test_optimizer.py`：纯逻辑 9 项通过（含新增 combo_legal 购买层）；
  新增 `test_smoke_background_actual_prices`（背景 200512 + 实际价金 200/白 80 小池端到端）
  通过；既有 `test_smoke_small_pool` 通过。整文件一次跑完因共享 CPU 争用超时（900s），
  故分项跑并逐项记录，不冒充整文件一次通过。
- 穷举 `evaluate_pool` 背景接线小池实跑通过（背景基线、增量字段、依赖标注）。
- 运行时增量：构筑审计双口径 LOO 使审计模拟量约翻倍（已批量 eval_many 并行）；
  穷举组合双消融每组合每技 +2×9 seed。正式重录时计入预算。

## 5. 后续建议（未做，须重录决策）

1. 第五批穷举 greedy 与矩阵非法组合须在下次重录时以新合法性重跑，旧 Δ 不得作构筑结论引用。（2026-12-22 夜第五批矩阵/优化器已在隔离冻结树重录，实测矩阵 64 组合中 8 个含进化+原技同选、泥短逃优化器拐点即非法 matrix-beam 组合，见 `BASELINE5-MATRIX-OPTIMIZER-RERECORD.md`；本条针对采纳新口径后的下一次整批重录。）
2. 全档位入池（白/○与金/◎同池竞争）与背景固有分档，涉及抽样口径变更，建议与矩阵/优化器
   第五批重录合并决策。
3. 真实账号实际价采集仍须用户手动填（不借 mioX 游戏内自动勾选/OCR 路线）。
