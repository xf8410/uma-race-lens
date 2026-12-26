# 722 官方视觉赛道：东京白天主体快照

日期：2026-12-27  
静态样本：日服 Android **722 / 2.34.0**  
前序逻辑赛道基线：`b27623c65151b1b30c4b33258427683c0785ecba`

## 本轮完成

从官方 Android CDN 归档的 **23 号卷**定位并解出东京比赛主体视觉 Prefab，另从 **26 号卷**补齐它直接引用的外部草地材质。当前已得到第一张可直接在 glTF 查看器中打开、带材质和贴图的东京视觉赛道 GLB。

| 产物 | 路径 | 关键值 |
|---|---|---|
| 视觉赛道 GLB | `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.glb` | 16,329,756 B；SHA-256 `1fa372cfbecebec601db1ecacd517215715fdd034d18376d9490aa6fdef36693` |
| 逐部件／材质验证账本 | `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.validation.json` | 59 个部件、11 个材质、5 张内嵌 PNG、10 个输入包 |
| 可移植来源清单 | `track_model/analysis/course722/tokyo1600-visual/sources.json` | 10 个官方 bundle 的归档仓、卷号、归档路径、加密 SHA-256、解密 SHA-256 |
| 导出器 | `track_model/course722/export_course_visual.py` | 使用 UnityPy 解码；跨 bundle 解析 PPtr；GLB 编码由脚本自己完成 |
| 验收测试 | `track_model/course722/test_course_visual.py` | 5 项测试通过，校验 GLB 哈希、数量、关键网格、材质与来源清单 |

GLB 汇总：**92 个 GameObject / Transform，59 个 MeshFilter / MeshRenderer / Mesh，219,220 顶点，178,164 三角形，11 个实际使用材质，5 张内嵌 PNG 主贴图，1 个根节点**。独立使用 `trimesh` 强制关闭处理（`process=False`）加载可得到 59 个 geometry，与报告一致。

## 官方来源与身份

主 Prefab 逻辑资源名：`3d/env/race/race10006/race10006_0000/pfb_env_race10006_0000_002`。

- 归档：`xf8410/uma-android-assets-05`，卷 23，`android-023-_3d_cutt.tar`，卷 tar 本地实测 1,606,922,240 B，SHA-256 `df3017e9bd4aea5af9db1013722f164d869c30433e95fd8e05a4af241bca9846`。
- 归档内路径：`bundles/6Q/6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL`；3,641,430 B；加密 SHA-256 `c985b684d670d88b36f163ffebd191e10eda390ca4ee1f19c7e2d3561ef9f092`，与 `vol-023.json` 完全一致。
- 解密后 UnityFS：SHA-256 `9d3c307073447ddb2db48cc0ca46a89f124d03ee773d9164d24fd4e59bcf4e33`。
- 外材质卷：`xf8410/uma-android-assets-06`，卷 26，`android-026-_3d_cutt.tar`，268,933,120 B，SHA-256 `53466889d7a9ffe250c265da6a342f58ae58fedd419d1f260556085f33f6ccbc`。
- 10 个输入 bundle 的逐项加密／解密哈希、卷号和逻辑名见 `sources.json`。仓库**没有保存 manifest key**，只保存可直接复核的哈希与派生 GLB。

主 Prefab 内部对象：`GameObject 92、Transform 92、Mesh 59、MeshFilter 59、MeshRenderer 59、Material 9、Texture2D 2、MonoBehaviour 1、MonoScript 1、AssetBundle 1`。另有 2 个外部 Material（`turf00_lm00`、`turf00_lm01`）被实际渲染器引用，合计 11 个材质。

## 坐标、网格与材质边界

- 顶点保持 Unity 原始 Y-up 坐标，没有轴反射或居中平移；其目的是让视觉网格与同仓已导出的 `CourseLaneAnim` GLB 使用同一原始数值坐标。**目前只完成坐标范围和资源身份核对，还没有完成全区段垂直贴合射线验收**，所以不要宣称已经证明每条网格与逻辑中心线逐点贴合。
- 保留官方 Transform 层级、局部平移／旋转／缩放、59 个网格的索引、法线（有则导出）、UV0、UV1 与 Color。UV 的 V 仅因 glTF 原点规则翻转一次。
- 核心 glTF 材质仅能表达 `_MainTex` 的 baseColor、`_MulColor0`、双面／`MASK` 透明等近似字段。`_LightTex`、`_SubTex`、`_Cull`、`_Cutoff`、`_MultimapRate`、`_MonitorColorIntensity` 等 Cygames 自定义 shader 参数保存在每个材质的 `extras` 中；**视觉材质绑定和源参数已恢复，不等于官方 Shader 已复刻**。
- 5 张内嵌 PNG 是主要 `_MainTex`：`base00`、`base01`（阴影）、`turf00`（草地）、`dirt00`（泥地）、`alpha00`。`_LightTex` 与 `_SubTex` 只记录到外部 Texture2D 的名称／CAB／PathID，没有在图集为 PBR 贴图；若下一步做接近官方光照的预览，需要继续处理这些外部贴图和 shader。

## 本轮验证结果

- 10 个 bundle 的加密大小／SHA-256 均与官方 `vol-*.json` 一致，解密后前 7 字节均为 `UnityFS`。
- `export_course_visual.py` 对全部 59 个 `MeshRenderer` 完成 MeshFilter→Mesh、Renderer→Material 的跨文件和同文件 PPtr 解析；无未解析引用，脚本输出 `unresolved optional references=0`。
- 材质依赖递归补齐后，11 个材质全部绑定成功；其中东京草地的 `turf00_lm00/lm01` 来自 26 号卷的外部材质包，草地主贴图和副贴图来自 23 号卷。
- `trimesh` 独立加载成功，59 个 geometry 与报告一致；GLB 文件 SHA-256 与报告一致。
- `python3 -m unittest test_course_visual -v`：5/5 通过。

## 尚未完成

1. **722 参数化路径的完整对应**：`ResourcePath` 的 `CourseRootPath` / `CourseBasePath` / `CourseCommonPath` 常量和 `CourseEnvParam.MakeID` 已定位，但 Cpp2IL 的 `GetCoursePath` 仍有参数装配伪影；`pfb_env_race10006_0000_002` 是依据卷索引、名称和实际 turf/dirt/base 依赖确认的东京白天主体，不代表 `_{1}`、`_{2:000}` 与 Category/PartsID 的每一位关系已经证明。批量前需用 722 ARM64 或官方资源清单补齐。
2. **其他赛道、天气、时段、草皮 Fur、门闸、观众、树、天空、旗、车等**：本轮只导出一个东京主体 Prefab；全量视觉资源索引中 `/pfb_env_race` 共 1,093 项，不能把东京的依赖集合外推到其他赛道。
3. **Ray-vs-mesh 贴合检查**：当前环境缺 `rtree`，`trimesh.ray` 未跑通；应安装 `rtree` 或改用 Blender/其他 BVH 加速器，对 1600m 逻辑线逐点检查路面高度、边界和超程分支。
4. **官方 Shader 视觉复现**：目前是 glTF PBR 近似，需要另行处理 `shader` 包、`_LightTex`、`_SubTex`、光照探针与材质变体，不能把当前 GLB 当作实机画面等价物。
5. **比赛服务端公式**：速度、HP、追比、焦躁、位置保持、超车和 PRNG 仍未恢复；这是独立主线，不要和视觉 Mesh 混为一谈。

## 可重复命令（在已有 23/26 整卷及解密工具的环境）

导出器读取的是已解密 bundle；它不会读取密钥，也不下载整卷：

```bash
ARGS=()
for f in /path/to/dec/*.bundle; do
  [ "$(basename "$f")" = "6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL.bundle" ] && continue
  ARGS+=(--dependency "$f")
done
python3 track_model/course722/export_course_visual.py \
  --prefab /path/to/dec/6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL.bundle \
  "${ARGS[@]}" \
  --output track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.glb \
  --report track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.validation.json
python3 -m unittest discover -s track_model/course722 -p 'test_course_visual.py' -v
```

本次使用的 10 个 bundle 逻辑名、卷号和双哈希全部在 `tokyo1600-visual/sources.json`；主存档 tar 的卷级哈希也在其中。完整解包后的源文件本身不随仓库提交，避免把大体积原始归档和授权材料写入源码仓。