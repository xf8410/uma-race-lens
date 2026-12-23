# CDN 真实赛道/场景模型资产盘点（2026-12-23）

> 版权标注：以下资产为 Cygames《赛马娘》日服游戏资源，仅供同人、非商用、本地研究与展示；不得售卖、不得商用分发、不得公开再分发提取出的模型/贴图。本文只记录命名、体积与提取可行性，不含任何 manifest key。

## 结论先行

1. **race 类里没有场景 mesh。** 本地 `samples/race-manifest.json` 实查 4,948 条、198.8 MiB、单包最大 692 KiB，全是相机、坐标曲线、环境参数、光照探针、UI/标题图。看台、天空、草皮的真实模型不在这一类。
2. **真实场景在 `_3d_cutt` 类**（41 类中最大，185,429 条），逻辑名 `3d/env/race/race{赛场号}/.../pfb_env_...`，证据是 race 类的依赖表直接指向它（见下）。本地尚无该类 manifest，体积需拉取后才能报数，不编造。
3. **提取转 glTF/Three.js 可行，卡点不在解密**（解密已解决、工具在盘），在：定位并流式抽取 `_3d_cutt` 中目标卷、跨包 prefab 拼装、自定义 shader 只能近似、贴图格式解码与 Web 体积压缩。场景主体是静态 mesh，无骨骼问题（观众/guest 可能带动画，单独处理）。

## 一、race 类实查（本地 manifest，2026-12-16 归档口径）

总量 4,948 条 / 198.80 MiB（0.194 GiB），与归档 vol-029 索引一致。与场景相关的部分：

| 前缀 | 条数 | 体积 | 内容（命名实证） |
|---|---|---|---|
| `race/course/{10001..10203}/camera/` | 280 | 6.56 MiB | `pfb_cam_race10001_00_1000_01_0_000` 相机 prefab，约 24 KiB/个 |
| `race/course/{赛场}/pos/` | 204 | 5.64 MiB | `an_pos_race10001_00_1000_00_0_0` 三维坐标曲线（现有 track-3d 已在用） |
| `race/env/race{10001..10203,11008}/` | 611 | 7.80 MiB | `ast_race10001_112` 等，约 13.4 KiB/个，17 赛场每场 32–48 个，三位后缀码 50 种（疑天气/时段/场地状态组合，未证实）；530 个依赖同一张 `tex_race_cmn_fur00` |
| `race/probe/race{赛场}/` | 609 | 5.37 MiB | `lpb_race10001_112` 光照探针，约 3.1 KiB/个，与 env 后缀码对应 |
| `race/racetrack/` | 17 | 6.41 MiB | `race_track_courseimage_{赛场号}` 赛道俯瞰图贴图，336–446 KiB/张，每赛场 1 张 |
| `race/turfvision/` | 78 | 0.99 MiB | `tex_race_rt_*` / `tex_race_rc_*` 草皮相关小贴图，约 13–18 KiB |
| `race/courseimage/`、`race/courseicon/` | 25 | 0.73 MiB | 赛道缩略图/图标（UI 用） |
| `race/racegate/` | 1 | 7 KiB | `ast_race_gate_cut_control_param` 闸门演出参数，非模型 |
| `sourceresources/3d/env/race/...` | 7 | 0.60 MiB | 公共贴图/材质：`tex_race_cmn_fur00`（120,116 B，被引用 540 次）、`race00000_prop003` 的 alpha 材质（448,519 B）与 flowmap 贴图等 |

其余大头与场景无关：`racetitle` 1,160 条/89.6 MiB、`legend` 361/27.2、`champions` 417/19.5、`teamstadium` 390/13.6，均为标题/Logo/UI 图。赛场号共 17 个（10001–10010、10101/10103/10104/10105、10201–10203，env 另有 11008 一条）。

## 二、真实模型在哪：依赖表指向 `_3d_cutt`

race 类 2,558 条依赖引用、1,051 个唯一目标，其中指向场景的：

- `3d/env/race/...`：71 次引用、48 个唯一目标，命名规律清晰：
  - 公共件：`3d/env/race/race00000/race00000_prop004/pfb_env_race00000_prop004_000`（prop000–prop017、set000、9000 组）
  - 赛场件：`3d/env/race/race10006/race10006_prop000/pfb_env_race10006_prop000_000`，另有 `guest000`（观众）、`tree000`（树木）、`loop000`（环绕件）、`9000` 组（疑天空/远景，未证实）
- `sourceresources/3d/env/race/...`：564 次引用，材质与贴图层（`materials/mtl_env_...`、`textures/tex_env_..._flowmap00`、`prop0000/prefabs/pfb_env_cmn_prop0001`）。

即：看台/建筑/树木/观众/天空大概率拆在 `pfb_env_*` 的 prop/set/guest/tree/9000 各组 prefab 里，草皮/泥地地面在 set 或 loop 件中配 fur/flowmap 材质——**这是命名推断，未打开包验证**。要报每个赛场的真实体积，必须先拉 `_3d_cutt` 类 manifest 按 `3d/env/race/` 前缀统计；本地只有 race 类 manifest 与 41 类条数表（`manifest-counts.json`），没有该类索引。归档总量 75 卷 / 377,077 条 / 59.889 GiB，按卷流式抽取目标文件即可（此前抽 2 个小包约 90 秒），不需要全量下载。

## 三、提取 → glTF / Three.js 可行性

链路（每步现状）：

1. **解密：已解决。** `uma-cdn-decrypt/tools/uma-cdn-decrypt.mjs`（零依赖 Node，结构校验、错 key 抛错），算法与 Unity 2022.3 / SerializedFile v22 布局已实测（见同目录 `REPORT.md`）。解密后是标准 UnityFS AssetBundle。
2. **解包导出：工具现成，本地未装。** UnityPy（Python，AssetStudio 同源）可读 AssetBundle 并导出 Mesh（OBJ）、Texture2D（PNG）、GameObject/Transform 层级；本机当前未安装 UnityPy，也无 AssetStudio/AssetRipper，需新装（pip 一条命令量级）。AssetStudio/AssetRipper 是备选（偏 Windows GUI / 导出 Unity 工程）。
3. **拼装：主要工作量。** 单个 `pfb_env_*` 包内是 prefab 层级（GameObject + Transform + MeshFilter + MeshRenderer + Material 引用），材质/贴图常在依赖包（`sourceresources/...`）里，要按 deps 做传递闭包一起抽、一起喂给导出器，再按 Transform 层级拼回场景。不能只导裸 mesh，否则位置/朝向/缩放全丢。
4. **转 glTF：常规。** OBJ+PNG 经 trimesh/pygltflib 或 Blender 转 `.glb`，Three.js 用 GLTFLoader 加载。注意 Unity 左手系 Y-up 与 glTF 右手系的镜像/朝向转换，并与已有 `an_pos` 坐标曲线对齐校验（赛道中心线应落在草皮 mesh 上，这是现成的验收标准）。
5. **骨骼：场景主体无此问题。** 看台、天空、草皮、建筑是静态 mesh；`guest000` 观众若带 SkinnedMeshRenderer/动画，第一版可只导静态姿势或直接省略，不阻塞主体。

## 四、卡点清单（按严重度）

| 卡点 | 说明 | 对策 |
|---|---|---|
| `_3d_cutt` 索引缺失 | 本地无该类 manifest，不知道 `3d/env/race/**` 的条数/体积/所在卷 | 先拉该类 manifest（单文件量级）统计，再按卷流式抽取，不下全量 60 GiB |
| 跨包依赖闭包 | prefab 引用的材质/贴图在别的包，漏抽即白模/丢件 | 以 deps 表做闭包清单，抽取与导出都按清单走 |
| 自定义 shader | fur、flowmap、alpha、toon 类材质在 Three.js 无对应实现，效果只能近似 | 第一版映射到 MeshStandardMaterial（贴图+透明），草皮绒毛/流动效果放弃或后期用自定义 shader 补 |
| 光照还原 | 游戏靠 `lpb_` 光照探针 + `ast_` 环境参数，导出后没有这套光照 | Three.js 里用环境光+方向光近似，或把探针数据烘成顶点色/环境贴图（进阶） |
| 贴图格式 | Android 包贴图多为 ASTC/ETC2 压缩，需解码转 PNG；还要处理 UV 翻转与材质槽对应 | UnityPy 导出 PNG 时一并处理，抽样目检 |
| Web 体积 | 整场模型+贴图直出 `.glb` 可能数十 MiB，手机加载吃力 | 减面、贴图降采样或 KTX2、Draco/meshopt 压缩、按赛场懒加载；只做 1 个赛场试点先量体积 |
| LOD/分块 | 场景可能按距离分 LOD 或分块流式加载，拼装时可能重叠/缺块 | 试点时盘点对象类型与命名后缀，先拼最高 LOD 一套 |

## 五、建议试点（最小验证）

选东京 `race10006`（与现有 track-3d 原型同场，可对账）：拉 `_3d_cutt` manifest → 统计 `3d/env/race/race10006/**` + `race00000` 公共件条数/体积/所在卷 → 流式抽取并解密 → 装 UnityPy 盘点对象类型（Mesh/Texture2D/Material/GameObject 各多少）→ 导出拼装 → 转 `.glb` 在 Three.js 里与 `an_pos_race10006` 中心线叠加目检。试点跑通再谈 17 赛场批量与体积预算。未做：本次未下载任何 `_3d_cutt` 包、未打开任何 env prefab，第二节的组件归属为命名推断。
