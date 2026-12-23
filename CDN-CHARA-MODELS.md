# CDN 马娘角色模型资产：命名/构成/体积/动画与 18 匹同屏可行性（2026-12-23）

方法：本地 `uma-cdn-decrypt/samples/`（manifest-counts、platform-android、race-manifest 只读聚合，
**未输出任何 key/cs/hash**）+ 用自研 `tools/uma-cdn-decrypt.mjs` 的 manifest 解析器现拉官方
41 类分类 manifest 只聚合 name/size（合计 377,077 条与归档口径一致）；东海帝王项目
`tokai-teio-3d-v45c/qc/stats_*.json` 与 skills 参考文档中的官方实测记录。未下载/解密任何角色 bundle 本体。

## 结论先行

**可行，且官方模型正是为 18 匹同屏设计的低面数资产；卡点不在性能，在提取组装与授权边界。**
官方单匹身体仅 21,194 tris / 120 骨（实测记录），整套（身+头+贴图+材质）压缩包约 2.6MB，
跑步/起跑/冲线动作资产齐全且按体型通用。18 匹约 55–70 万 tris，手机浏览器可跑。
反之东海帝王自研 GLB（Hero 458 万 tris、LOD2 64 万 tris）单匹就超预算，18 匹不可用，
只能作特写/单匹展示。官方资产仅限私有非商用内部模拟，不得公开分发提取的模型/贴图。

## 1. 资产在哪、怎么命名【实测聚合】

- `chara` 类（21,146 条，680MB）**不是 3D**：全是 `chara/chrXXXX/` 下的图标/立绘/petit 小图。
- 3D 全在 **`_3d_cutt` 类（185,429 条，8,048MB）**，其中 `3d/chara` 39,613 条 / 2,491MB，
  `3d/motion` 98,916 条 / 2,620MB。
- `3d/chara` 构成：`body` 24,147 / `head` 9,264 / `mini` 3,113（Q 版）/ `prop` 1,285 /
  `tail` 735 / `sweat` 526 / `attach` 355 / `toonprop` 177 / `common` 7。
- 命名（无 costume 一词，服装靠后缀编号）：
  - 身体：`3d/chara/body/bdy{角色ID}_{服装号}/pfb_bdy…`，如东海帝王 `bdy1001_00`（_00=胜负服基线）。
    共 521 个 bdy 变体 / 202 个角色 ID；后缀分布 _00×185、_90×137（体操服类）、其余为各活动服装。
  - 头（含头发+脸+耳）：`3d/chara/head/chr{ID}_{服装号}/pfb_chr…`，518 变体 / 177 角色；
    _00×177、_80×144（私服类）、_90×30。
  - 尾巴独立：`3d/chara/tail/tail{编号}_{号}/` 仅 7 种尾型，贴图按角色区分
    （`tex_tail0001_00_1001_diff`）。
  - Q 版：`3d/chara/mini/body/mbdy…` + `mini/head/mchr…_hair`。
  - 每套附属：`textures/tex_{bdy|chr}…_{diff|base|ctrl|shad_c|dirt}`（含 `_wet` 湿身变体）、
    `clothes/pfb_…_cloth00-04 / _bust_cloth / ast_…_skirt00-02`（布料物理参数，约 2.5–5.4KB/个）、
    `flares/`、`ikcols/`、头部 `facial/anm_…_facial_eye / _tear / ast_…_ear_target`；
    材质在 `sourceresources/3d/chara/…/materials/mtl_…`（body/head_hair/face/eye/mayu/cheek/tear 分开）。
  - 组装靠命名约定拼：manifest 的 deps 为空，pfb 本体不自带贴图/材质，须按同 ID+服装号凑齐
    body+head+tail(+prop/attach) 才是一匹完整马。

## 2. mesh + 骨骼 + 贴图构成、单匹体积【实测+记录】

- 官方身体实测（帝王项目从 `pfb_bdy1001_00` 解包记录，vol-021）：**9,554 verts / 21,194 tris /
  120 骨 / 每顶点 ≤2 骨影响**，髋高 0.8812m。裙/发/尾另有次级骨，总骨数 >120（估计 140–160，未实测整套）。
- 头部 tris 无本地实测记录；按 pfb 体积比（头 267KB vs 身 463KB）估计整匹 **约 3–4 万 tris**（推断，待抽样解包核实）。
- 单套体积（压缩 bundle 合计，含材质+全部贴图含 wet 变体）：帝王 _00 身 1.73MB + 头 0.90MB
  ≈ **2.6MB/匹**；全角色 _00 身+头中位数 3.07MB。主 pfb 中位数：bdy 496KB、chr 292KB。
  去掉 wet/dirt 变体与材质源包后，运行时必需约 1.2–1.5MB/匹（估计）。
- 贴图是卡通渲染专用多通道（diff/base/ctrl/shad_c 分工），不是标准 PBR；glTF 里直接套
  MeshStandardMaterial 会发灰/丢阴影色阶，须写简化 toon shader 或烘焙合并贴图。
- 布料（裙/胸/发）是 Unity 布料物理参数包，glTF 无对应物：提取后只能烘焙、转次级骨弹簧近似或丢弃。

## 3. 动画：跑步动作有，且是通用的【实测聚合】

- `3d/motion/racemain` 437 条 / 8.5MB：按**体型 type**（type01–04、type11–14/21–23/31/32/41/42 等）
  而非按角色，每型一套：`run02/03/05_{base,pitch,stride,sweat_*}`（分速度档+俯仰/步幅分层）、
  `run04`、`start_{set,loop,go}_{l,r}`、`overrun01-03_{start,loop}_{l,r}`（冲线后）、
  `_default/anm_rac_typexx_*` 占位。单条约 18–22KB，一型全套约 0.73MB。
- 另有 `racegate` 729 条（闸门待机 idle a–d + l/p/r）、`raceresult` 2,723、`storyrace` 534、
  `event/training/live/home` 等海量通用动作。**模拟器只需 racemain 一型 + racegate idle 即可起步。**
- 未知：AnimationClip 是 Generic 骨路径还是 Humanoid 肌肉曲线——决定提取难度（见卡点），
  本轮未解包样本核实。pitch/stride 分层意味着官方用 Animator 混合树按速度混合，glTF 侧需自写混合（base+stride 权重随速度）。

## 4. 提取转 glTF 工具链

1. **解密**：已有 `uma-cdn-decrypt/tools/uma-cdn-decrypt.mjs`（manifest 取 key、结构校验、key 不进命令行），
   按逻辑名定位后流式抽单个 bundle，不必下整卷。✅ 现成
2. **解包导出**：UnityFS → mesh/骨骼/贴图/AnimationClip。候选（帝王项目
   `skills/umamusume-decrypt-toolkit` 记录）：RazTools/Studio（AssetStudio 分支）、UmaViewer、
   UmamusumeExplorer；或 UnityPy（本机未装）自写导出；或 AssetRipper 还原 Unity 工程再用 glTF 导出器。
   ⚠️ 本机目前只有 Blender 5.2.6 + gltfpack/meshopt，解包器未装、未对 722/当前 bundle 实测。
3. **组装**：body+head+tail 三 pfb 按骨名合并骨架、贴图通道烘焙/toon shader、布料丢弃或弹簧化、
   动作 clip 重定向到合并骨架。❌ 无现成脚本，是主要工程量（估计先打通 1 匹再批量 18 匹/全角色）。
4. **压缩**：gltfpack/meshopt 现成；官方模型本就低面数，压缩主要省贴图（KTX2/WebP）。

## 5. 18 匹同屏手机性能评估

| 方案 | 单匹 tris | 18 匹 tris | 判定 |
|---|---|---|---|
| 官方 bdy+chr（估计整套） | 3–4 万 | 55–72 万 | ✅ 手机浏览器（Reno14 Pro 级）可跑，目标 30fps 现实 |
| 官方 mini Q 版 | 与正比同量级（mbdy pfb 中位 417KB） | 同上 | ⚠️ 不是低模 LOD，别指望省面 |
| 帝王 GLB LOD2 / Hero | 64 万 / 458 万 | 1,155 万 / 8,244 万 | ❌ 不可用 |

- 骨骼蒙皮：18×~150 骨 ≈ 2,700 骨，three.js SkinnedMesh 逐匹 CPU 更新骨矩阵是主要开销；
  优化：远景匹砍手指/裙/发次级骨（→~60 骨）、动作降频更新（远匹 15Hz）、共享 geometry/material、
  每匹合并为 2–3 个 draw call（身/头/尾）→ 全场约 54 call + 赛道，无压力。
- LOD 策略：官方无现成 LOD 档（命名无 lod/low 档，实测仅 1 条含 lod）；自生成：
  近景原模 3.5 万、远景 decimate 到 8–12k tris + 贴图降 512。18 匹全远景约 20 万 tris，很宽裕。
- 显存：18 匹不同角色贴图不共享，按每匹解压后约 8–16MB 估计共 150–290MB（推断），
  16GB 内存机型可接受；用 KTX2/降分辨率可再砍半。

## 6. 卡点清单（按重要性）

1. **授权边界**：官方模型/贴图/动作提取仅限私有、非商用、内部模拟；不得公开分发 GLB 或打包进公开仓/网页。
   若 3D 模拟要公开分享，须换自研模型（帝王式路线但面数砍到 ~2 万/匹）或只发代码让用户本地提取。
2. **动作格式未知**：Humanoid 肌肉曲线则重定向工程量大；Generic 则直接可用。下一步先抽 1 个
   `anm_rac_type01_run03_base` + `pfb_bdy1001_00` + `pfb_chr1001_00` 三个小包解包核实（合计约 0.75MB）。
3. **组装脚本缺失**：三 pfb 合骨架、材质通道、布料、表情（facial/tear/ear）取舍，都要新写。
4. **体型 type 映射**：每匹马用哪套 racemain 动作（type01–42）需查主数据/角色参数，未核对。
5. **解包器未实测**：当前 bundle（Unity 2022.3）与 AssetStudio 分支/UnityPy 兼容性待验证；
   归档时点 2026-12-16，722 更新后增量需重拉 manifest 对比（方法已有）。

## 一句话

资产齐全、体积小、动作通用，18 匹性能没问题；先花小成本解包 3 个样本包定动作格式与头部面数，
再决定组装脚本投入，并守住私有非商用边界。
