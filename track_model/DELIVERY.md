# 赛道模型睡前任务交付（2026-12-22）

证据纪律：以游戏代码/参数表/master 实物为准，社区理论只参考标注，冲突以代码为准。结论附实物路径。第五批已由用户授权推送 GitHub `xf8410/uma-race-lens` 的 `track_model/`（见文末第五批章节），本地备包在 `repo-package/`。

## 做了什么（18 个子包并行）

1. 数据解密开锁汇总 → `data/`（89MB+，清单 `data/MANIFEST.md`）
2. 逐帧引擎 → `engine/` + `simulate.py`（demo/自测跑通）
3. 马娘生成器 → `generator/`（含智力增幅建模）
4. 100 技能穷举与有效性 → `exhaustive/`（CRN 修复后重跑）
5. 验证 100 场 + 配对 → `validation/`
6. IL2CPP 静态状态 → `il2cpp/IL2CPP-STATUS.md`
7. 理论-参数对账、代码资源缺口、条件语言 138 键、种马因子、采集方案、优化闭环 → `research/` + `data/THEORY-PARAM-RECONCILE.md`、`data/CODE-RESOURCE-GAPS.md`
8. P0 修复：CRN 子流、条件编码错位、分支历史；mdb 补导出；CDN 小 bundle 与官方赛道整批拉取

## 数据清单【实物】

- `data/courses.json` 140 赛道（272,731 B，SHA c94977b1…）；官方分段整批补齐 `data/course-official/`（courseeventparam 142 + an_pos 204 全解密，覆盖 139/140，坡度数值补齐，slope_raw ±10000/15000/20000，单位分母未证实勿直接当%）
- `data/race-paramdefine.json` 119 字段/1,430 数值（机制参数数值本体，PaseDown 官方拼写）
- `data/master-cdn.mdb` 46,325,760 B（644 表，2026-12-22 官方 CDN 直拉，skill 2,255）+ `master-cdn/` 12 表 + `master-cdn-extra/` 9 表（适性/干劲/因子等）
- 旧 master 12 表、URA 3 文件、vol-029 race 索引 4,948 条
- `data/cdn-extra/`：serializedparam 含 race_scenario 成对样本（预置剧情赛，非逐帧真值）
- 719 身份实物证实：package=jp.co.cygames.umamusume，versionCode=719，versionName=2.33.5，Unity 2022.3.62f2；libil2cpp.so 243,506,672 B SHA e6ca38d1…f1c645b；无明文 metadata，机制类名 185 个在 globalgamemanagers 类型表

## 引擎能力与 STUB

15 tick/s、阶段、目标速度、位置意识 6 模式（含 PaseDown 0.915/0.945、目标速度技能解除放缓）、焦躁、体力/冲刺、封堵、技能条件求值（@分支/&、三限制 ground/running_style/distance_type 真实求值）、智力增幅（paramdefine WizLimitBreakBuff，TargetAbilityTypeArray=[27,22] 两类，与图片「3大类」冲突以实物为准；1900/2000 系数代码 0.95/1.0 vs 图片 1.0/1.01 以代码为准）、有效性三层（triggered/effective/benefit+无效原因）、CRN 子流配对。STUB 17+ 项见 `STUBS.md`（来源等级 A/B/C/D）。demo 东京芝1600 seed42 冠军先B 78.218s，tests 10/10。

## 生成马示例

速2200/耐1700/力1700/根1300/智1700（1600-1800可配），card 100101 差马，技能固有+2金+2普通成本690/1500，智力增幅差马四阶段 16.2/15.3/19.6/20.4%。`generator/horses/example_horse.json`、`field9.json`（逃2先3差2追2）。

## 穷举与验证结果（模型内相对量，非真实胜率）

100 技能池（东京芝1600英里、差马、智1700、预算1500，含继承固有25+进化10）：有效19、能发动但无效54+常驻无收益2、不能发动25。无效主因封堵稀释25、窗口不存在25、加速未完成18、持续期错位14、放缓稀释9、目标速度上限6。组合9技成本1490配对Δ中位0.265s。历史Δ因CRN修复作废。
验证100场：逃占优（模拟内推断），技能443次，配对去技能Δ均值+0.085s（旧CRN口径，须重录）。

## 研究成果

- 条件语言：138键（非137），引擎名义59键，未支持79键/607项，P0路线已部分修复
- 种马因子：succession_factor 2679行全分类，继承固有持续中位0.6倍/效果中位0.43，进化仅3例；相性/传递概率master内无公式，未知标注
- 理论对账：核心数值几乎全对，仅3处冲突以参数为准（下坡0.4非0.6等）
- 采集方案：回放解码首选，只读优先，发包红线
- 优化闭环：分布目标、CRN协议、帕累托、育成AI价值表接口设计

## 未完成与需用户决定

1. 推送 GitHub：备包 `repo-package/`（25文件，无密钥无数据本体），批准后按 SUBMIT.md 推；三份小数据是否入仓待定
2. 真实逐帧验证数据：最大缺口，须真机采集（方案已备，需用户配合真机/lens-android现状）
3. IL2CPP 公式层：metadata明文缺失阻塞，合成metadata哈希矛盾须固定版本；真机内存对照定案
4. 明天开服新 master.mdb 增量对比（CDN直拉已可替代部分）
5. 目标赛道/跑法/预算正式口径、种马真实血统、智力增幅3大类图标确认

## 第二批追加（2026-12-22 睡醒前持续推进）

### 1. 条件键补齐与 order_rate 修正 → `engine/CONDITION-KEYS-UPDATE.md`
- 口径实测：master-cdn 138 键/9,959 项；本批开始未支持 76 键/410 项，补齐 65 键/350 项，剩余 11 键/60 项（语义未知禁止猜实现，STUBS S-24）；名义覆盖 127/138 键、9,899/9,959 项（99.4%），全部分支死亡技能 256→24。
- order_rate 改为先四舍五入转名次阈值再判定（9人 >50 即 ≥6名），依据理论5.1转述、无代码实证登记 C 级推断（S-20），可切回旧口径。**历史穷举/验证/配对结果须重录，不得混比**（矩阵已按新引擎重算，旧单格版不可混比）。
- 回归：tests 17/17、exhaustive 5/5、matrix 4/4，demo 冠军先B 78.218s 不变。

### 2. IL2CPP 还原推进 → `il2cpp/RECOVERY-CHECKLIST.md`、`il2cpp/t48-coverage.json`
- 合成 metadata 哈希矛盾裁定：三哈希为三版本，HEAD 以 SHA256SUMS `27301d3f…` 为准。
- 精确定位缺口：SkillTrigger 逐帧判定与目标速度/冲刺/位置意识公式类根本不在 t48 选择器范围内（185 实物类中 106 个不在内，含全部核心公式类）；下一步按 106 名单定向切片，缺合成 metadata 本体/Cpp2IL 环境/method_map。
- 已恢复可用：触发解析链、Tag/Operator 枚举、阶段常数、CalcInitialHp 主干、61 常数（变道速度上限 0.6 与引擎 0.35 不符待核）。
- 719 .so 复测：方法指针表磁盘完整只缺名字映射，公式常数不在 .so 明文（走 RaceParamDefine，与引擎路线一致）。

### 3. 多赛道多跑法穷举矩阵 → `exhaustive/matrix/MATRIX-REPORT.md`
- 草泥×短英中长×四跑法 32 格，每格 80 技能三限制过滤，2560 次单技能 CRN 配对评估（模型内相对量，非真实胜率）。
- 全矩阵：有效 900（35.2%）、能发动但无效 1201（46.9%）、不能发动 459（17.9%）。有效率逃47.7%>先37.0%>差35.9%>追20.0%；距离中长约46% vs 短英约24%；草37.8% vs 泥32.5%。
- 无效主因：窗口不存在459、用时无改善421、持续期错位285、加速未完成277、封堵稀释257、PaseDown稀释147。组合 Δ 中位的中位数 0.575s，泥短差格推荐不可靠已标注。

### 4. 真实数据采集可执行方案 → `research/COLLECTION-PLAN-EXECUTABLE.md`
- 回放解码首选：本地 3 份 serializedparam 成对样本可先离线开发解码器，不动手机不碰账号；真机段用户操作上限四步。
- 只读 hook 第二阶段（单独授权）、录像标注保底抽查；统一 schema、入库校验、脱敏规范齐备。
- 最小可用集 M2 共 16 场（6 赛道配额），第一项需用户配合：发 lens-android Replay/RacePacket 源码或确切路径解锁离线段。

## 第三批追加（2026-12-22 睡醒前持续推进）

### 1. 历史结果按新条件键口径重录 → `validation/RERECORD-REPORT.md`
- 口径 `condkeys-v2-2026-12-22`（127/138键、order_rate rank_round C级S-20、CRN子流）。100技能：有效19→20、能发动但无效54→62、不能发动25→16；组合beam Δ中位0.265→0.227s。验证100场技能事件443→1,368；配对去技能Δ均值+0.0851→+0.1180s。旧结果标注作废保留。矩阵脚本仍有rotation/up_slope_random旧翻译待核。
- **并行口径警告**：本批变道速度修正（下条）与重录/优化器并行进行，重录时sim.py哈希503a5b5a…与批末446f2fbf…不同，数值结果须在最终引擎上再重跑一轮才可作基线，不得混比。

### 2. IL2CPP 106类定向切片准备 → `il2cpp/SLICE-PREP-REPORT.md`
- 106类结构化全表 `il2cpp/slice-targets-106.json`（P0 61类：core-formula29+position-keep13+skill-trigger19），选择器六批文件、slice-config哈希门禁、一键脚本 `il2cpp/tools/run_slice.sh`（dry-run实测正确停在缺metadata）。
- 阻塞缺失物：合成metadata本体（38,362,508B，HEAD哈希27301d3f…）、uma_method_map.tsv、补丁版Cpp2IL、.NET SDK、106类类型索引。本地静态盘点完成：.so类名0命中、paramdefine常数39个零命中，数值走资产结论再获支持。

### 3. 变道速度0.6 vs 0.35定案 → `engine/LANE-SPEED-RECONCILE.md`
- 两者非同一量：0.6=clamp上限（归一化道宽/s=6.75m/s，永不触顶护栏，IL2CPP常数A级）；0.35=无出处硬编码已弃用。日常公式目标=0.02×(0.3+0.001×力量)×补正 道宽/s，paramdefine五字段补登记载入，引擎改三段式+方向补正+type28速度补正。demo全场平均-0.725s主导项为方向补正×目标跑道简化交互，不可解读为真实效应；历史数值结果须重录。

### 4. 回放解码器离线开发 → `replay/decoder.py`、`replay/SCHEMA.md`
- 3样本全部解码到文件尾（164/162/106帧，54/52/21事件），两种自定义小端布局破解（非msgpack），技能事件96条归属核对全过；未知字段*_raw保留，末位马pos=时刻怪癖输出null不伪造。8 unittest+自测全过。真实比赛包接口差异11项待首份真实样本回填。

### 5. 构筑优化闭环原型 → `optimizer/optimizer.py`、`optimizer/OPTIMIZER-REPORT.md`
- 合法池104（专项72+通用24+进化8）、CRN边际、真引擎贪心两路+局部搜索、帕累托前沿、screen/confirm/holdout种子分块。东京芝1600差：拐点770点confirm J0.518但holdout反转（0.328<矩阵0.587）只能作低成本候选；中山泥1200逃：拐点1250点J0.478 holdout未反转。最大局限5-seed选择偏差与可习得性未接入，报告明示。

## 第四批追加（2026-12-22 睡醒前持续推进）

### 1. 最终引擎统一基线重跑 → `BASELINE-RERUN-2026-12-22.md`
- 冻结引擎哈希 sim `446f2fbf…`/skills `81fd53ab…`/course `0726303c…`/params `bd64191f…`（全哈希见报告§1），穷举/验证/矩阵/优化器在同一引擎统一重跑，数值模型内相对量非真实胜率。
- 矩阵旧翻译修复：`rotation→always` 原则错误数值中性、`up_slope_random→slope==1` 语义实质不同（34技能-格），改为原生条件透传（matrix `42fe19dd…`）；optimizer 报告旧文案已同步修正（仅措辞，optimizer `cc83f172…`）。
- 新基线：穷举有效28/无效61/不能11，beam Δ中位0.491s；验证100场事件1,368、配对Δ均值+0.1180s（与重录逐项全等，兼确定性验证）；矩阵有效918(35.9%)/无效1,184/不能458，组合Δ中位的中位数0.657s；优化器东京拐点940点holdout0.2731（反转，低成本候选）、中山1420点holdout0.4979（未反转）。
- repo-package 重打包：47文件/2.7MB、排除矩阵results.json（超512KB登记）、无密钥扫描零命中、data仅清单无本体，未推送待批准。

### 2. 优化器可习得性+多种子 → `optimizer/OPTIMIZER-V2.md`
- 来源分层 direct/group_lower/unknown（支援卡提示single_mode_hint_gain、种马因子succession_factor、talent、进化三表、剧本直给，master-cdn.mdb实物字段查明）；两池unknown均为0，过滤为护栏，稀缺加权与构筑审计生效；中山拐点含两卡进化技联合可习得性存疑已登记。触发概率/提示折扣未知未编造。
- 种子 screen20/confirm30/holdout50，选择偏差量化：东京screen−holdout J差+0.1312、confirm−holdout+0.0701；中山+0.0566/−0.0175。多种子下单技有效大幅收紧（东京23/中山41）。

### 3. IL2CPP缺失物本地替代 → `il2cpp/LOCAL-ALTERNATIVES.md`
- 合成metadata精确复刻本地不可行（globalgamemanagers只有类型名）、method_map骨架已生成（99模块方法指针和342,270与宣称精确吻合，名字映射无本地来源）、补丁Cpp2IL无替代（llvm-objdump可抢读个别P0方法）、.NET SDK未装需批准联网、106类型索引本地表已生成且推导被实测否定禁止猜。
- 最短解锁：用户同批提供workbench脚本+method_map+补丁Cpp2IL源码（全文本审查后重建验哈希27301d3f…），或metadata本体+method_map+构建产物。

### 4. STUB逐项清零 → `engine/STUB-CLEARANCE.md`、`engine/patches/01-03`
- 主引擎未改保基线哈希；3补丁待顺序合并：S-05官方坡度接入、S-16绿技能静态条件结算、S-08即时速度持续补正；S-07/S-09/S-14/S-17部分清零（效果类型/target_type/取位争夺等机制/适性干劲/等级缩放）；S-02/S-10/S-13/S-15/S-24仍阻塞，11键未猜实现。补丁副本全量测试过。
- **合并补丁后轨迹改变，基线须再重录不得混比**——这是下一批第一件事。

## Gallop批量切片追加（2026-12-22 晚）
- 合成metadata/so/method_map/补丁Cpp2IL取回验哈希后批量切片四段：horse 810/877、manager 992/1066（具体100%）、skillchain 123/148、standalone 871/1104（具体100%）。csdecomp取回验证。成果 `il2cpp/gallop-slice/`（README/STUB-MAP/五份FORMULAS报告/src-*反编译源码）。
- 关键修正：技能效果类型引擎三处错（21=CurrentSpeed、22=CurrentSpeedWithNaturalDeceleration、31=Accel），目标类型1-25枚举到手；封堵上限式/减速度/初始HP/初始跑道/马身2.5m本体实读，S-06部分可替换。
- 架构阴性：位置意识/冲刺/目标速度/技能判定本体不在客户端命名类型（只有接口+Null+回放派生），S-02/03/04/15/20不可替换。未改引擎，改后须重录基线。

## 第五批追加（2026-12-22：patches04-06+Gallop 合并、穷举/验证重录、打包推送）

口径 `batch5-patches01-06+gallop-2026-12-22`。Δ/名次均为模型内相对量，非真实胜率；与第四批及更早基线仅对照、不得混比。

### 1. 合并核实 → `engine/PATCH-MERGE-5.md`、`engine/PATCH-MERGE-5-04-06.md`
- patches01-03 此前已合并（正/反向顺序验证闭环），paramdefine 白名单 119/119 放开；04-06 本批顺序合并（引擎零冲突，测试文件尾部冲突以纯新增行插入解决，新增 8 测试）：随机10m发动区、S-24 子集4键清零（仍阻塞5键/33项未猜）、并道加成、type35 固定跑道、冲刺起点修正、S-02 领头豁免默认开（toggle 可恢复旧口径）；S-13 反事实与积蓄/全开为 opt-in 默认关。
- Gallop 实物修正同批纳入（冲突以 Gallop 为准，`il2cpp/gallop-slice/`）：效果类型 21=CurrentSpeed 当前速度 / 22=CurrentSpeedWithNaturalDeceleration 当前速度(自然减速) / 31=Accel 加速度（旧映射三处全错，智力增幅 [27,22]=目标+当前）；封堵上限 CalcMaxSpeedBlock 随 gap 线性 0.988→1.0；减速度 CalcDeclPerSec hp 地板最后施加；初始跑道 CalcInitialLane 每闸 1/18 道宽。
- 冻结哈希与 `engine/patches/backup-gallop5/SHA256SUMS.frozen-batch5-gallop.txt` 逐项一致：sim `e95ddbb7…`、skills `4dd4e15a…`、course `3a6ebfa9…`、params `130746fd…`、wizbuff `d38bffbc…`（全量见 `BASELINE5-MANIFEST.json`）。demo 东京芝1600 seed42 冠军逃A 76.385s。
- 全量测试：引擎 34/34、穷举 5/5、矩阵 4/4、优化器 9/9、回放解码 8/8，全过。

### 2. 穷举+验证统一重录（冻结门禁）→ `BASELINE5-MANIFEST.json`、`baseline5-exh-val.log`
- `rerun_baseline_5.py --full --skip matrix --skip optimizer`，每阶段前后哈希门禁全过；canonical 旧产物备份 `.baseline5-backup-20261222T110415Z/`。墙钟：tests 354.5s（优化器 smoke 340.2s）、exhaustive 517.0s、validation 519.9s。
- 穷举（东京芝1600差、100技能、seeds0-8、预算1500）：**有效42（41+常驻1）/ 能发动但无效44（43+常驻无收益1）/ 不能发动14**（第四批 28/61/11，仅对照）。无效主因：加速未完成16、封堵稀释14、用时无改善14、窗口不存在14、放缓稀释8、持续期错位7。beam 9技成本1500 Δ中位0.573s（均值-0.0062s，9 seed 分散大、慎读）；greedy 8技成本1390 Δ中位0.686s（均值0.3643s）。
- 验证（field9 东京芝1600、100场+100对CRN、seed-base20261222）：status ok，技能事件1,388（13.88/场，第四批1,368）；配对去技能 Δ均值+0.2263s、Δ中位+0.134s、名次收益均值+0.73（变好34/相同66/变差0；第四批 Δ均值+0.1180s）。分布逃占优加剧（field9-1-逃げ 胜率54%、均名2.46，模型内推断）。三层判定有效16/限制不能发动22/回复生效3/能发动效果不生效1/未发动3；STUB 命中仅 `cond-var:is_behind_in`×100。输入路径已改相对路径（root="."），产物无本机绝对路径。

### 3. 矩阵/优化器：第五批已重录（2026-12-22 夜，隔离冻结树）
- 矩阵（32 格×80：有效 1129/能发动但无效 968/不能发动 463）与优化器 V3 两场景（东京芝英差有效 45/无效 44/不能 15，拐点成本 920、confirm J 0.4201/holdout J 0.236；中山泥短逃有效 47/无效 37/不能 20，拐点成本 1470、confirm J 0.527/holdout J 0.5864）已在隔离树 `../uma-track-model-batch5-rerun/` 同冻结哈希重录并回拷主树，过程/数值/测试见 `BASELINE5-MATRIX-OPTIMIZER-RERECORD.md`；Δ/J 为模型内相对量、非真实胜率，第四批及 V2/V1 仅对照不得混比。主树并行已补 mioX 购买层/消融新口径（`MIOX-PURCHASE-ABLATION.md`），本批为补丁前冻结口径：64 个矩阵组合中 8 个含进化+原技同选、泥短拐点即非法叠加组合，不可作构筑结论；采纳新口径后须整批重录、新旧不得混比。本地未推仓（协调者统一推）。

### 4. 打包与推送
- `repo-package/` 按白名单重打包（data 仅清单无本体、矩阵 results.json 超512KB 排除登记），无密钥复扫与绝对路径扫描见推送汇报；用户已授权单 commit 推入 `xf8410/uma-race-lens` 的 `track_model/`（含 .gitignore 的 json 例外），commit 哈希以仓库历史为准（本文随该 commit 入仓，不自引哈希）。
