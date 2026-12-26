# 东京 10006 完整白昼视觉场景（Android 722 / 2.34.0）

本目录是在原有的主赛道 Prefab（`race10006_0000/pfb_env_race10006_0000_002`）基础上，按 722 反编译源码 `CourseBg` / `ResourcePath` 的加载与挂点规则，加上官方环境参数 `race/env/race10006/ast_race10006_112`（29 号卷）补齐东京 1600 普通赛其余视觉部件后，重新导出的完整官方资源场景。

## 1. 主产物

| 文件 | 说明 |
|---|---|
| `tokyo-course-full-daytime.glb` | 16,567,948 字节，SHA-256 `778fd131a0fb2246ff0e521218a70104da7edf10fb4ed65e84c368607807b051` |
| `tokyo-course-full-daytime.report.json` | 11 个 Prefab 条目、365 个 mesh part、257,264 顶点、211,156 三角、24 材质、14 内嵌贴图 |
| `env_param_112.json` | 官方 `ast_race10006_112` 的 `CourseEnvParam` 实际字段、`swapTextures` / `swapSubTextures` 与 `GrassParam` |
| `scene_spec.json` | 本次场景的 Prefab 条目、挂点、起始闸世界变换与观众贴图覆盖配置（路径为本地缓存路径） |
| `sources.json` | 10 个唯一 Prefab bundle 的官方 hash / vol-json 条目 / sha256，以及全部依赖 bundle sha256 |
| `textures/tex_env_race00000_9000_112.png` | 通用天空穹顶 `9000_112` 的 `_MainTex` PNG |
| `preview/` | 右手系预览：俯视、起点、起点闸正面/背面、斜俯视 |
| `SHA256SUMS.json` | 目录内全部文件大小与 SHA-256 |

## 2. 官方环境参数确认（`ast_race10006_112`）

来源：29 号卷 `android-029-race.tar`（`xf8410/uma-android-assets-06`），bundle hash `PXNCUF5QQQWH7GPGGET5NS4VUZAG7REG`，逻辑名 `race/env/race10006/ast_race10006_112`，官方条目 SHA-256 `c7b55dfda8597ff698b5394f9b8a9f8a86d262b3bf8288ff44197e242a1cf0bf`。路径公式来自 `ResourcePath.GetEnvParamPath`: `Race/Env/race{track:05d}/ast_race{track:05d}_{resourceId:03d}`，春季晴天白昼 `MakeID=112`。

| 字段 | 官方值 | 对应资源 / 结论 |
|---|---|---|
| `courseBaseResourceId` | 2 | `race10006_0000/pfb_env_race10006_0000_002` |
| `audiencePrefabId` | 10 | 观众 Prefab `race10006_7000/pfb_env_race10006_7{audience}_{10}`；SoldOut=3 → `7003_010` |
| `audienceTextureId` | 210 | 观众贴图 `tex_env_race10006_7000_210_alpha00` |
| `treeResourceId` | 100 | 树 `race10006_6000/pfb_env_race10006_6000_100` |
| `skydomeUseCourseId` | 0 | 不使用东京专属天空（东京专属仅 `9000_322`，秋多云白昼） |
| `skydomeResourceId` | 112 | 通用天空 `race00000_9000/pfb_env_race00000_9000_112` |
| `skydomeRotationAngle` | 0.15 | 天空旋转角（GLB 暂未应用） |
| `courseStartGateReourceId` | 10006 | 起点闸铭牌 `race10006_1000/pfb_env_race10006_1000_000` |
| `CourseStartGateBaseResourceId` | 0 | 基础闸架 `race00000_gate000/pfb_env_race00000_gate000_000` |
| `CourseStartGateTypeId` | 0 | 普通型 |
| `IsUseCar` / `CarPrefabId` | 0 / 0 | 东京 112 不加载赛车 |
| `lightProbeId` | 112 | 光照探针组 112 |
| `swapTextures` | dirt00/turf00/base00/base00_rachi → 112 贴图 | 与主 Prefab 已绑定贴图一致 |
| `GrassParam` | ShellAmount=50、ShellStep=0.001、AddedShellAmount=50、AddedShellStep=0.003、ShellStepScale=0.34、AlphaCutout=0.5、RachiOffset=(0,0.05,0) | 官方草绒是多层壳体（shell）着色器，不是静态贴片 |

因此：观众选择 `7003_010` + `tex_env_race10006_7000_210_alpha00`、通用天空 `9000_112`、树 `6000_100`、起点闸 `gate000_000` + `1000_000` 均已由官方资产直接确认，不再只是推断。`GrassParam` 也解释了 `race10006_0001_002` 的 8 个 fur mesh 在核心 glTF 里呈现重复条纹的原因：它们需要 50 层 shell extrusion + alpha cutout 着色器，标准 glTF PBR 无法等价复现。

## 3. 地图边界：为什么俯视图看起来像有“缺口”

**外层地形边界由官方 `race10006_0000_002` 自身包围，不是漏包。** 除天空穹顶外，整个可玩场景的 Unity 坐标包围盒只有：

- 全图：X `[-690.6, 738.2]`，Y `[-5.9, 56.6]`，Z `[-550.9, 427.9]`，约 **1428.8 m × 978.8 m × 62.5 m**。
- 主 Prefab 内含 `base01_far..base04_far` 四块远地面，Unity 坐标覆盖：
  - `base02_far`：X `[-690.6, 26.2]`，Z `[-541.2, -9.4]`
  - `base03_far`：X `[8.4, 738.2]`，Z `[-550.9, 67.4]`
  - `base01_far`：X `[-674.5, -327.6]`，Z `[-88.2, 353.9]`
  - `base04_far`：X `[146.9, 738.2]`，Z `[13.6, 427.9]`
- 这四块没有拼满整个矩形：例如 X `[-300, 140]`、Z `[70, 420]` 的北侧中段，以及四角外侧，本来就没有地形网格；运行时由地面视角 + 雾（`GlobalFogShaderParam`）+ 天空穹顶（±896.4 m，Y −30..385.3）遮住地平线。从高空正交俯视时才会直接看到这些截断边界和深色背景。
- `race10006_7013_000`（31,208 个 GameObject/Transform）与 `7014_000`（20,330 个）没有任何 MeshFilter/MeshRenderer，是 `GetCourseAudienceImpostorsPositionPath` 使用的人群替身**摆位点**（`RaceQualitySettings.IsUseAudienceImpostors` 低画质模式），不是看台或地形网格，不能补图。
- 同目录 `pfb_env_race10006_cutt000_002` 是 cut 镜头变体，包围盒同样为 1428.8 × 978.8 × 62.7 m，不向外扩展地图。

所以：外围平直/不规则截断属于官方预制场景本来的大小与形状；但**内部**仍有非缺包因素导致的观感问题（草绒 shell 着色器、看台背板与 alpha 贴图、自定义顶点色/光贴图近似），这些是 glTF 近似限制而非素材缺失。

## 4. 补齐部件

| 运行时类别 / 部件 | 官方 Prefab | 来源 bundle hash | 导出结果 |
|---|---|---|---|
| 主体赛道 | `race10006_0000/pfb_env_race10006_0000_002` | `6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL` | 59 mesh，含 turf/dirt/base、围栏、灯杆、远地基座 |
| 草地绒毛 | `race10006_0000/pfb_env_race10006_0001_002` | `6PJKMNQIAFHBFTBJAE2O37Q3NWDZIAUU` | 8 mesh / 2,006 顶点 / 1,467 三角（shell 着色器未复刻） |
| 树（春季 100） | `race10006_6000/pfb_env_race10006_6000_100` | `YXOUX73L73463I6VM3LNRCYVBJPJISW6` | 150 mesh / 1,574 顶点 / 1,213 三角，贴图 `cutt000_112_alpha00` |
| 观众（7003_010） | `race10006_7000/pfb_env_race10006_7003_010` | `ZZD74LDXF36I5GJA6VV7RELD3KYIQH7Q` | 7 mesh / 10,334 顶点 / 7,450 三角；模型 7003_002 来自 26 号卷 |
| 天空穹顶 | `race00000/race00000_9000/pfb_env_race00000_9000_112` | `S6SY7JODBZMA5JTN6HTG7IL3DRJU364U` | 1 mesh / 1,724 顶点 / 3,096 三角 |
| 终点门 | `race10006_2000/pfb_env_race10006_2000_000` | `IRU27MWRKAXODSWK7X5JCMFWMIM2CCMA` | 挂到 `pos_goal_turf` |
| 终点花坛（春季 100） | `race10006_4000/pfb_env_race10006_4000_100` | `OXB2ZLKPUZYPDHN2IADTTXINFI6GIZJM` | 挂到 `pos_goal_flower_turf` |
| 旗（两面） | `race00000/race00000_8000/pfb_env_race00000_8000_000` | `IUFEHEGFZBOOU3BXT7P2DILUMHBYR2EM` | 同一 Prefab 实例两次，挂到 `pos_flag01`、`pos_flag02` |
| 起点闸基础架 | `race00000/race00000_gate000/pfb_env_race00000_gate000_000` | `4TTDHFDILX653KNJYNBNQ4NUMCXFECNF` | 134 mesh / 18,552 顶点 / 16,422 三角 |
| 起点闸东京铭牌 | `race10006_1000/pfb_env_race10006_1000_000` | `46XR3DKAQ6GWUI3GYK35TTYMWG5V2GMC` | 3 mesh，挂到基础架 `pos_name_plate` |

23 号卷提供东京 112 个 `_3d_cutt` bundle 与 `race00000` Flag/Sky/Gate 的 66 个 bundle；26 号卷提供观众/树模型贴图、GoalFlower 材质与 `cutt000` 贴图；25 号卷提供天空模型与 5 个 `gate000` 材质。Prefab bundle 大小与 SHA-256 已逐条与 vol-json 一致。

## 5. 导出器修复

1. **左右手坐标镜像**：旧导出器把 Unity 左手坐标原样写入 glTF，整个世界是镜像的（闸门文字反向）。现在导出器统一执行：顶点/法线 X 取反、三角交换 1/2 索引恢复绕序、节点 TRS 共轭转换（平移 `[-x,y,z]`、四元数 `[x,-y,-z,w]`）、UV V 翻转；预览映射改为 `u2b=(-x,-z,y)`。验收：`preview/start-gate-front.png` 的 `TOKYO RACE COURSE` 与 `preview/start-gate-back.png` 的 1–18 号位文字均正读。
2. **错误的 `COLOR_0` 导出**：364/365 个 mesh 的 Unity `m_Colors` 是 0–255 原始字节（观众全 0、树 14–47、底座 128 等），属于 Cygames 自定义着色器逐顶点数据，不是 glTF 基础色乘数；旧版写成 float `COLOR_0` 会使观众看台等贴图被乘成黑色。现在不导出 `COLOR_0`，报告保留 `source_vertex_color_omitted` 标记。
3. **天空穹顶与 Cycles 预览**：`mtl_env_race00000_9000_112` 为 `doubleSided=false`，GLB 保留天空；Cycles 不做背面剔除导致穹顶挡光，预览时用 `--exclude-always skydome` 仅隐藏显示。

## 6. 仍未复刻 / 待核实

- **草绒 shell 着色器**：`GrassParam` 为 50 层壳体，GLB 中只能按原始 fur mesh 三角面显示，局部呈重复条纹；需自定义 shader 或后续烘焙才能接近实机。
- **起点闸精确变换**：基础架根节点位置/四元数（`scene_spec.json`）是按起点中心线和几何居中推断，运行时 `CourseStartGate` 的 `context._startGatePos` / 旋转公式尚未从 ARM64 方法体确认；`gate000/001/010/011` 与 `race10006_1000/1010/1100/1200` 均已验证可导出。
- **天空旋转角**：`skydomeRotationAngle=0.15` 未应用到 GLB。
- **未纳入部件**：`ResultPanel`、`StartGateLamp` 未核实是否在普通比赛中加载；`IsUseCar=0` 已确认不需要 Car。
- **可选未解析引用**：报告仅 1 条，为 `mtl_env_race10006_0000_002_monitor00._FilmGrainTex`（外部 CAB `e71d...`，非几何，不影响场景）。

## 7. 复现

```bash
cd /home/user/work/re/uma-race-lens
python3 - <<'PY'
import sys, json, glob
sys.path.insert(0, 'track_model/course722')
import export_course_scene as S
spec = json.load(open('track_model/analysis/course722/tokyo1600-visual-full/scene_spec.json'))
deps = sorted(glob.glob('/home/user/work/cache722/t/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/v26/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/global/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/v25/dec/*.bundle'))
S.export_scene(spec, deps, '/tmp/scene_rh.glb', '/tmp/scene_rh.report.json')
PY
```

同一输入重建出的 GLB 与本次产物字节一致（SHA-256 `778fd131a0fb2246ff0e521218a70104da7edf10fb4ed65e84c368607807b051`）。
