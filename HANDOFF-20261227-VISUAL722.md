# 交接：722 视觉赛道首张官方 Tokyo Prefab 已入仓，下一步怎么做

日期：2026-12-27  
主线静态样本：日服 Android **722 / 2.34.0**  
逻辑赛道基线：`track_model/analysis/course722/`（前提交 `b27623c65151b1b30c4b33258427683c0785ecba`）

## 当前状态（接手先看）

- 本轮已经完成东京白天官方视觉赛道的第一张完整主体快照，不是空壳：
  - **59 个 Mesh / MeshRenderer / MeshFilter**
  - **92 个 GameObject / Transform**
  - **219,220 顶点 / 178,164 三角形**
  - **11 个实际使用材质**
  - **5 张内嵌 PNG 主贴图**
  - **1 个根节点**
- 产物：`track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.glb`
  - 16,329,756 B
  - SHA-256 `1fa372cfbecebec601db1ecacd517215715fdd034d18376d9490aa6fdef36693`
- 验证报告：`track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.validation.json`
- 来源清单：`track_model/analysis/course722/tokyo1600-visual/sources.json`（10 个 bundle、2 个 tar 卷、逐项加密／解密哈希）
- 报告：`track_model/analysis/course722/tokyo1600-visual/REPORT-VISUAL-722.md`
- 导出器：`track_model/course722/export_course_visual.py`
- 测试：`track_model/course722/test_course_visual.py`，5/5 通过。
- `git status` 在提交完成后应为干净；本文件旁边就是该提交的说明。

快速复核：

```bash
cd /home/user/work/re/uma-race-lens
python3 -m unittest track_model/course722/test_course_visual.py -v
git log -1 --oneline
```

## 已知官方身份

主 Prefab：

```text
3d/env/race/race10006/race10006_0000/pfb_env_race10006_0000_002
```

- 仓：`xf8410/uma-android-assets-05`，23 号卷 `android-023-_3d_cutt.tar`。
- 加密实体：`bundles/6Q/6QJI6KMP3GGM7RTPG23NFE3Z5IJZWQXL`，3,641,430 B。
- 加密 SHA-256：`c985b684d670d88b36f163ffebd191e10eda390ca4ee1f19c7e2d3561ef9f092`。
- 解密 SHA-256：`9d3c307073447ddb2db48cc0ca46a89f124d03ee773d9164d24fd4e59bcf4e33`。
- 外部草地材质来自 `xf8410/uma-android-assets-06` 的 26 号卷；详细清单见 `sources.json`。

## 当前恢复到了什么

1. **官方逻辑→视觉入口已定位**：
   - `ResourcePath` 常量：`CourseRootPath`、`CourseBasePath`、`CourseCommonPath`。
   - `RaceLoaderCourseBaseObject` 加载 `CoursePrefab`（高质量草皮另加载 `CourseGrassFurPrefab`）。
   - `CourseEnvParam.MakeID(season, weather, time, subWeather)` 的可读实现为 `season*100 + time + subWeather*10`，`subWeather` 缺省取 `weather`。
   - 本轮东京主体按卷索引、资源名和实际 turf/dirt/base/alpha 依赖确认是 `pfb_env_race10006_0000_002`。
2. **视觉 Prefab 已真正解码**：
   - 采用 UnityPy 读取序列化对象和 `MeshHandler` 读顶点，不用 Cpp2IL 的方法体伪文本来猜 Mesh。
   - 保留官方 92 个 Transform 父子关系、局部 TRS、59 个网格索引、法线、UV0/UV1、Color。
   - 材质通过 `MeshRenderer.m_Materials` 的 fileId/externals 跨 bundle 解析；11 个材质全部绑定，无未解析引用。
3. **材质近似边界已明确**：
   - glTF 核心只嵌 `_MainTex` 作为 baseColor，颜色／双面／MASK 为近似。
   - Cygames 自定义 shader 参数和 `_LightTex`、`_SubTex` 在材质 `extras` 中保留引用，**当前不等于官方 shader 渲染复刻**。

## 下一步优先级

### P0：先把东京这一张做“可证明正确”

1. **逻辑中心线与视觉路面的贴合验证**
   - 用 `track_model/analysis/course722/tokyo1600-overrun/an_pos_race10006_00_1600_00_0_0.centerline.json` 或同路径 raw 的 1001 个位置，对视觉 GLB 的 `base_lm00/01`、`turf_lm00/01`、`dirt_lm00/01` 做竖直射线／最近三角形检查。
   - 当前环境缺少 `rtree`，`trimesh.ray` 直接抛 `ModuleNotFoundError: No module named 'rtree'`；安装 `rtree` 或改用 Blender BVH 后跑。
   - 输出每点高度差、悬空／穿入比例、在道路外的点，主赛程 1600m 与超程 2095m 分支都要查。
   - **在完成该步前，不要宣称视觉网格与逻辑中心线已逐点对齐。**
2. **可视预览验收**
   - 用 Blender 或 glTF 查看器渲染一张俯视图和一张起点/弯道视角，确认法线、UV、纹理、透明与 Transform 没有翻转。
   - 当前只做了 `trimesh` 加载、计数、边界和哈希核对，没有做渲染截图验收。
3. **补清 `GetCoursePath` 的参数位对应**
   - `CourseCommonPath` 常量与 `CourseEnvParam.MakeID` 已可读，但 `GetCoursePath` 的 Cpp2IL 反编译存在 `Method not found`／默认对象伪影。
   - 必须从 722 `libil2cpp_722.so` 的真实 ARM64（RVA 通过 ELF 重定位和导出函数确认）或完整官方资源名聚类，确认 `_{1}`、`_{2:000}` 与 `ground／category／partsId／resourceId` 的逐位对应。
   - 不要把这次对 `race10006_0000_002` 的名称匹配外推成全赛道的已证明路径公式。

### P1：扩展到更多赛道／天气／时段

1. 先写一个**只读 inventory**：遍历 `/home/user/work/voljson/vol-*.json`，统计 `/pfb_env_race` 的所有逻辑名、卷号、仓库、category、大小和哈希；当前已知全索引约 1093 项，东京相关 87 项在 vol-023。
2. 对每场比赛，按 `CourseEnvParam.MakeID` 生成候选 resourceId：`season*100 + time + subWeather*10`；再用 `vol-*.json` 找实体，用 `hash_key_map_full.json` 读本地解密 key，不要将 key 写入代码或仓库。
3. 递归闭包需要覆盖：
   - Prefab 内部引用；
   - `AssetBundle.m_Dependencies` 和 Renderer→Material；
   - Material→Texture（`_MainTex`、`_SubTex`、`_LightTex`）；
   - 外部 `sourceresources/.../materials/...`；
   - shader 只在需要复刻画质时处理，先不要把它混进几何验证。
4. 目前整卷手动下载了 23（约 1.53GiB tar）和 26（约 256MiB tar）；批量前先做**卷级缓存**，按卷 tar 与 `vol-*.json` SHA-256 校验后复用，避免重复下载。官方 CDN 对本轮旧 hash 直接返回 403，不能回头假设 CDN 可直取。先前 `Range` 偏移定位也未命中，不要沿用无效 offset。
5. 用 `tar -xf <tar> -C <stage> bundles/<xx>/<hash>` 只抽你需要的确切对象，不要整卷展开。

### P2：提升视觉还原

- 若要更接近实机：补下 `xf8410/uma-android-assets-09` 的 `shader` 卷（索引 vol-042，`shader` 实体大小 9,028,440 B）并解析官方 shader 变体；处理 `_LightTex` 光照贴图、`_SubTex` 副贴图、`_Cull`、`_Cutoff`、`_MultimapRate`、`_MonitorColorIntensity`。
- 对 `CourseGrassFurPrefab`、树、观众、天空、门闸、终点花、旗、车、ResultPanel，按 `RaceDefine.Category` 和路径常量逐个索引，不要用同一个 Prefab 代替所有类别。
- 先保存每个材质的原始 `extras` 参数；后续做 Unity 对照时要遵守“官方参数字段 vs 自研 PBR 近似”的分档，不把近似渲染称作官方 Shader 等价。

### P3：独立主线，不要混入视觉提交

服务端完整速度、HP、追比（`CompeteFight` 是最终直线追比）、焦躁／出迟（`Temptation`／`BadStart`）、位置保持（`PositionKeepPaseDown`）、超车和 PRNG 仍未恢复。1000 局真实数据是 **742 / 2.51.1**，不能冒充 722 同版公式；Guts/Wiz 的 9000/9000 对账也不等于全比赛公式闭环。

## 关键脚本与文件

| 文件 | 用途 |
|---|---|
| `track_model/course722/export_course_visual.py` | UnityFS/UnityPy 视觉 Prefab→GLB；跨 bundle PPtr、Transform 层级、子网格、材质 extras |
| `track_model/course722/test_course_visual.py` | 当前 GLB 的哈希／计数／关键 Mesh／来源清单验收 |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.glb` | 唯一当前视觉赛道 GLB |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.validation.json` | 59 部件逐项顶点／三角／材质和 10 个输入哈希 |
| `track_model/analysis/course722/tokyo1600-visual/sources.json` | 官方卷、归档路径、加密与解密 SHA-256 |
| `track_model/course722/resource_path722.py` | 722 路径与资源名辅助（前序逻辑赛道恢复） |
| `track_model/course722/export_course_lane_anim.py` | 逻辑中心线导出器，不要改坏已交付的 161 个逻辑 GLB |

## 已知坑与约束

1. **不能使用 VM 直接 `git push`**：云主机无 GitHub 凭据。先在 VM 提交，再生成只含该提交的增量 bundle；在本地 Windows 环境（`client:582478:1633199750672491`）校验远端基线、bundle SHA-256、提交祖先后用普通快进推送，最后双端回读。禁止 force push、禁止把 token 写进仓库或输出。
2. **不要开子代理**；这是用户明确的长期偏好。
3. **不要用 719 样本、Cpp2IL 签名桩、`return 0`、NotImplementedException 或社区伪源码冒充 722 官方实现。**
4. UnityPy 的 `MeshHandler` 能正确读出本 Prefab 的 59 个网格；但其他赛道可能出现多 stream、压缩 Mesh、16-bit/32-bit 索引或顶点通道不同，先读 `Mesh.m_MeshCompression`、`MeshRenderer` 和 `m_SubMeshes`，不要硬编码通道数。
5. `PPtr` 空引用判断必须先看 `m_PathID == 0`，再看 `m_FileID`；外部引用的 `fileId` 是 `externals[fileId-1]` 的 CAB 文件名，不是仓库逻辑名。这个 bug 已在导出器修复。
6. 当前 GLB 坐标是 Unity 原始 Y-up，不做轴转换；若改坐标必须在报告里写清楚，并重做中心线对齐测试。
7. 不要把整卷 tar 或大体积原始 bundle 提交进源码仓；只提交派生 GLB、报告、来源哈希和必要脚本。
8. `sources.json` 和验证报告均包含本地输入路径／原始包工作路径（该 VM 上），它们是来源审计字段，不会影响 GLB 加载；如要做跨机器可复现，请用归档仓路径+hash 重新定位实体。

## 接手时的最短行动清单

- [ ] `git -C /home/user/work/re/uma-race-lens status --short` 必须为空，`git log -1` 确认本轮视觉提交存在。
- [ ] 运行 `python3 -m unittest track_model/course722/test_course_visual.py -v`，5/5 通过。
- [ ] 完成 `rtree`/Blender 中心线贴合检查，产出 `tokyo-course-daytime.alignment.json`。
- [ ] 用 722 ARM64 核 `ResourcePath.GetCoursePath` 的参数位，产出参数映射表。
- [ ] 再决定是否扩展到第二张赛道（先用卷索引找最小依赖闭包，不要一上来全量 1093 项）。
- [ ] 若要交付给用户，先跑完全部验收再创建 ZIP/报告并更新 `/home/user/Doubao/memory/`，沿用“只追加、不改旧记录、注明日期与会话来源”。