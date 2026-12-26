# 东京 10006 完整白昼视觉场景（Android 722 / 2.34.0）

本目录是在原有主赛道 Prefab（`race10006_0000/pfb_env_race10006_0000_002`）基础上，按 722 反编译源码 `CourseBg` / `ResourcePath` 的运行时加载与挂点规则补齐东京 1600 普通赛其余视觉部件后，重新导出的完整官方资源场景。

## 1. 主产物

| 文件 | 说明 |
|---|---|
| `tokyo-course-full-daytime.glb` | 16,567,948 字节，SHA-256 `778fd131a0fb2246ff0e521218a70104da7edf10fb4ed65e84c368607807b051` |
| `tokyo-course-full-daytime.report.json` | 导出报告：11 个 Prefab 条目、365 个 mesh part、257,264 顶点、211,156 三角、24 材质、14 内嵌贴图 |
| `scene_spec.json` | 本次场景的 Prefab 条目、挂点、起始闸世界变换与观众贴图覆盖配置；路径指向本地解包缓存，便携来源见 `sources.json` |
| `sources.json` | 10 个唯一 Prefab bundle 的官方 bundle hash、vol-json 条目与 sha256，以及报告记录的全部依赖 bundle sha256 |
| `textures/tex_env_race00000_9000_112.png` | 通用天空穹顶 `9000_112` 的 `_MainTex` 原始 PNG（从 GLB 内嵌图导出） |
| `preview/` | 右手系预览：俯视、起点、起点闸正面/背面、斜俯视 |
| `SHA256SUMS.json` | 目录内全部文件大小与 SHA-256 |

## 2. 相对旧版主 Prefab 的补齐项

| 运行时类别 / 部件 | 官方 Prefab | 来源 bundle hash | 导出结果 |
|---|---|---|---|
| 主体赛道 | `race10006_0000/pfb_env_race10006_0000_002` | `6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL` | 主体 mesh、远地形 `base01_far..base04_far`、内场建筑/围栏/灯杆等 |
| 草地绒毛 | `race10006_0000/pfb_env_race10006_0001_002` | `6PJKMNQIAFHBFTBJAE2O37Q3NWDZIAUU` | 8 mesh / 2,006 顶点 / 1,467 三角 |
| 树（春季 100） | `race10006_6000/pfb_env_race10006_6000_100` | `YXOUX73L73463I6VM3LNRCYVBJPJISW6` | 150 mesh / 1,574 顶点 / 1,213 三角，贴图 `cutt000_112_alpha00` |
| 观众（SoldOut 7003_010） | `race10006_7000/pfb_env_race10006_7003_010` | `ZZD74LDXF36I5GJA6VV7RELD3KYIQH7Q` | 7 mesh / 10,334 顶点 / 7,450 三角，外部模型 `mdl_env_race10006_7003_002` |
| 天空穹顶 | `race00000/race00000_9000/pfb_env_race00000_9000_112` | `S6SY7JODBZMA5JTN6HTG7IL3DRJU364U` | 1 mesh / 1,724 顶点 / 3,096 三角，模型 `mdl_env_race00000_9000_000` 与 5 个闸门材质来自 25 号卷 |
| 终点门 | `race10006_2000/pfb_env_race10006_2000_000` | `IRU27MWRKAXODSWK7X5JCMFWMIM2CCMA` | 挂到主 Prefab `pos_goal_turf` |
| 终点花坛（春季 100） | `race10006_4000/pfb_env_race10006_4000_100` | `OXB2ZLKPUZYPDHN2IADTTXINFI6GIZJM` | 挂到 `pos_goal_flower_turf`；材质来自 26 号卷 |
| 旗（两面） | `race00000/race00000_8000/pfb_env_race00000_8000_000` | `IUFEHEGFZBOOU3BXT7P2DILUMHBYR2EM` | 同一 Prefab 实例两次，挂到 `pos_flag01`、`pos_flag02` |
| 起点闸基础架 | `race00000/race00000_gate000/pfb_env_race00000_gate000_000` | `4TTDHFDILX653KNJYNBNQ4NUMCXFECNF` | 134 mesh / 18,552 顶点 / 16,422 三角；世界变换见 `scene_spec.json` |
| 起点闸东京铭牌 | `race10006_1000/pfb_env_race10006_1000_000` | `46XR3DKAQ6GWUI3GYK35TTYMWG5V2GMC` | 3 mesh；挂到基础架子节点 `pos_name_plate` |

来源卷：23 号卷 `android-023-_3d_cutt.tar`（1,606,922,240 字节，SHA-256 `df3017e9bd4aea5af9db1013722f164d869c30433e95fd8e05a4af241bca9846`）提供东京全部 112 个 `_3d_cutt` bundle 与 `race00000` Flag/Sky/Gate 的 66 个 bundle；26 号卷 `android-026-_3d_cutt.tar`（268,933,120 字节，SHA-256 `53466889d7a9ffe250c265da6a342f58ae58fedd419d1f260556085f33f6ccbc`）提供观众/树模型与纹理、GoalFlower 材质、`cutt000` 6 张贴图；25 号卷 `android-025-_3d_cutt.tar`（1,607,075,840 字节，SHA-256 `5b6b016f7968435ba8a3f1d08653ec8bd24eef4ccec9e14a90bb451f854a7aa5`）提供天空模型 `mdl_env_race00000_9000_000` 与 5 个 `gate000` 材质。Prefab bundle 的大小与 SHA-256 已逐条与 vol-json 条目一致。

## 3. 本轮修复的三个导出器错误

1. **左右手坐标镜像**：旧导出器把 Unity 左手坐标原样写进右手 glTF，导致整个世界是镜像的（起点闸铭牌文字在正面反向）。现在两个导出器统一执行：顶点/法线 X 取反、每个三角交换 1/2 索引恢复绕序、节点 TRS 按 `S=diag(-1,1,1)` 共轭转换（平移 `[-x,y,z]`、四元数 `[x,-y,-z,w]`）、UV V 翻转。预览映射相应改为 `u2b=(-x,-z,y)`。验收：`preview/start-gate-front.png` 中 `TOKYO RACE COURSE` 正读，`preview/start-gate-back.png` 中 1–18 号位正读，说明朝向与文本方向已一致。
2. **错误的 `COLOR_0` 导出**：365 个 mesh 中 364 个带 Unity `m_Colors`，读出的数值是 0–255 原始字节（观众全 0、树 14–47、底座 128 等），属于 Cygames 自定义着色器逐顶点数据，不是 glTF 基础色乘数。旧版直接写成 float `COLOR_0`，标准 glTF 查看器会把贴图乘成黑色（观众看台整面墙变黑）。现在完全不写 `COLOR_0`，仅在报告保留 `source_vertex_color_omitted` 标记。
3. **天空穹顶与 Cycles 预览**：`mtl_env_race00000_9000_112` 为 `doubleSided=false`（`_Cull=2`），GLB 中保留天空，但 Cycles 不做背面剔除会把穹顶当挡光体导致起点全黑；`render_course_preview.py` 与临时视角脚本仅对预览使用 `--exclude-always skydome` 隐藏显示，不影响 GLB。GLB 文件体积由 20,738,916 B 降至 16,567,948 B（主要是去掉错误的顶点色数据）。

## 4. 预览与验收

- `preview/top-ortho.png`：顶部正交，显示完整椭圆赛道、内场建筑、外圈树带、外圈远景、看台/建筑群与灰色外场；天空穹顶按预览规则隐藏。
- `preview/start-view.png`：起点中心线 3 m 高视角，右侧为树篱/灯杆，左侧为主看台方向和赛道；预览隐藏天空。
- `preview/start-gate-back.png`、`preview/start-gate-front.png`：起点闸与东京铭牌正反两面，文字方向验收。
- `preview/oblique-3q.png`：整体斜俯视。

## 5. 仍未最终核实的项

- **观众选择**：当前用 `7003_010` + 材质覆盖 `mtl_env_race10006_7000_002_alpha00 -> tex_env_race10006_7000_210_alpha00`。官方的 `audiencePrefabId`（`010`/`030`）与 `audienceTextureId`（`7000_210/230/410/430` 或 `7010_*`）需继续从 `CourseEnvParam` 资产或 ARM64 方法体核实。观众大背板 `audience01_B..03_B` 高 3.2–38.2 m，正面人群卡高 0–7.8 m；由于材质 `doubleSided=false`，Cygames 自定义着色器与核心 glTF 的差异仍需实机对照。
- **天空选择**：东京专属天空只有 `race10006_9000_322`（秋季多云白昼），普通白昼回退到通用 `9000_112`；`CourseEnvParam.skydomeUseCourseId` 等字段未继续核验。
- **起点闸位置**：基础架根节点置于起点中心线样本 0 并沿 local X 偏移 5.5 m 居中，四元数 `[0.00080746,0.70090967,-0.00079349,0.71324921]` 为几何/起点朝向推断，运行时 `CourseStartGate` 的 `context._startGatePos` 与旋转公式尚未从 ARM64 方法体最终确认；`gate000_000/001_000/010_000/011_000` 与 `race10006_1000/1010/1100/1200` 都已在本地导出验证可用。
- **未纳入部件**：`Car`、`ResultPanel`、`StartGateLamp`；东京 1600 普通赛是否加载未从 `race_env_define` / `CourseEnvParam.IsUseCar` 读出。`race10006_cutt000_002`（212 mesh、213,488 顶点，含远景）未合入主场景，因为 722 反编译源码中没有它的直接运行时路径命中。
- **草绒**：`race10006_0001_002` 的 8 个 fur mesh 在主 Prefab 中直接复用 `mtl_env_race10006_0000_002_turf00_lm00/lm01`，预览中表现为局部地面重复条纹；可能依赖运行时草叶/alpha 着色器，待对照实机或 shader 参数再定。
- **可选未解析引用**：报告 `unresolved_optional_shader_or_lightmap_references` 仅 1 条，为主材质 `mtl_env_race10006_0000_002_monitor00` 的 `_FilmGrainTex`（外部 CAB `e71d...`，文件 8，路径 `3885894689574406460`），与赛道几何和主要贴图无关。

## 6. 复现

```bash
cd /home/user/work/re/uma-race-lens
python3 - <<'PY'
import sys, json, glob
sys.path.insert(0, 'track_model/course722')
import export_course_scene as S
spec = json.load(open('/tmp/scene_spec.json'))  # 或本目录 scene_spec.json（本地缓存路径）
deps = sorted(glob.glob('/home/user/work/cache722/t/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/v26/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/global/dec/*.bundle')
              + glob.glob('/home/user/work/cache722/v25/dec/*.bundle'))
S.export_scene(spec, deps, '/tmp/scene_rh.glb', '/tmp/scene_rh.report.json')
PY
```

同一输入重建得到的 `tokyo-course-full-daytime.glb` 与本次产物字节一致（SHA-256 `778fd131a0fb2246ff0e521218a70104da7edf10fb4ed65e84c368607807b051`）。
