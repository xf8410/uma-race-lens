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
- 测试：`track_model/course722/test_course_visual.py`、`test_course_visual_alignment.py`、`test_course_visual_path.py`、`test_course_preview.py`，20/20 通过。
- **P0 射线对齐已完成**：主线 1001/1001、超程 1310/1310 全部命中官方 `turf_lm00/turf_lm01`；两片草皮重叠 0、并集 2311；总平均绝对高度差 0.0406m，最大绝对高度差 0.2492m（主线最大 0.1405m）。对齐报告：`track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.alignment.json` 与 `.alignment.md`；检查器：`track_model/course722/check_course_visual_alignment.py`。
- `git status` 在提交完成后应为干净；本轮成果在本地分支 **`visual722-p0`**，按用户要求**未推送**；远端 `main` 仍为 `255bf6d6066add2c5dbf8687a573a0669fed6de2`。

快速复核：

```bash
cd /home/user/work/re/uma-race-lens
git status --short
python3 -m unittest discover -s track_model/course722 -p 'test_course_*.py' -v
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

1. **官方逻辑→视觉入口与参数公式已由 722 ARM64 证明**：
   - `ResourcePath.GetCoursePath`（RVA `0x85869cc`）`Object[] = [raceTrackId, 0, 0, resourceId]`；`GetCourseGrassFurPath`（RVA `0x8586c7c`）`Object[] = [raceTrackId, 0, 1, resourceId]`；`isDivide` 时末尾追加 `_divide`。
   - 文件夹均为 `3d/Env/Race/race{T:05d}/race{T:05d}_0000/`；base prefab 为 `pfb_env_race{T:05d}_0000_{R:03d}`，grass fur 为 `pfb_env_race{T:05d}_0001_{R:03d}`。
   - `CourseEnvParam.MakeID(season, weather, time, subWeather)`：`sub = subWeather != 0 ? subWeather : weather`，`season*100 + time + sub*10`；无赛季／天气的 Daytime 为 2。
   - `RaceLoaderCourseBaseObject` 加载 `CoursePrefab`（高质量草皮另加载 `CourseGrassFurPrefab`），两者共用同一 `resourceId`。
   - 两个输出已在 23 号卷真实实体核对：`pfb_env_race10006_0000_002`（3,641,430 B）与 `pfb_env_race10006_0001_002`（42,387 B）；证据见 `track_model/analysis/course722/course-visual-path722.json`。
2. **视觉 Prefab 已真正解码**：
   - 采用 UnityPy 读取序列化对象和 `MeshHandler` 读顶点，不用 Cpp2IL 的方法体伪文本来猜 Mesh。
   - 保留官方 92 个 Transform 父子关系、局部 TRS、59 个网格索引、法线、UV0/UV1、Color。
   - 材质通过 `MeshRenderer.m_Materials` 的 fileId/externals 跨 bundle 解析；11 个材质全部绑定，无未解析引用。
3. **材质近似边界已明确**：
   - glTF 核心只嵌 `_MainTex` 作为 baseColor，颜色／双面／MASK 为近似。
   - Cygames 自定义 shader 参数和 `_LightTex`、`_SubTex` 在材质 `extras` 中保留引用，**当前不等于官方 shader 渲染复刻**。

## 下一步优先级

### P0：先把东京这一张做“可证明正确”

1. **逻辑中心线与视觉路面的贴合验证（已完成，2026-12-27 本地 `visual722-p0` 分支）**
   - 已安装 `rtree 1.4.1` 并运行 `track_model/course722/check_course_visual_alignment.py`，对视觉 GLB 世界变换后的官方 `turf_lm00/turf_lm01` 做竖直向下射线；中心线共 2311 样本：main 1001/1001、overrun 1310/1310 全部命中。
   - `turf_lm00` 命中 1428，`turf_lm01` 命中 883，重叠 0，并集 2311；`base_lm`、`dirt_lm`、`terrain_base` 命中均为 0。总平均绝对高度差 0.0406m，最大 0.2492m；主线最大 0.1405m，超程最大 0.2492m。
   - 逐点账本：`tokyo-course-daytime.alignment.json`（含 `center_xyz`、`surface_y`、`surface_mesh`、`surface_height_error_m`）；摘要：`tokyo-course-daytime.alignment.md`。
   - 该步证明横向落在官方草皮上、高度差有界，**不**证明道路宽度、碰撞或官方 Shader。
2. **可视预览验收（已完成，2026-12-27 本地 `visual722-p0` 分支）**
   - Blender 5.3.1 Cycles CPU 32 samples，1280×720；产物在 `track_model/analysis/course722/tokyo1600-visual/preview/`：`top-ortho.png`、`start-view.png`、`preview.json`。
   - 俯视图显示完整椭圆草地、泥地、内场建筑、看台、围栏和灯杆；起点视图显示草地贴图、护栏、灯杆与看台边缘连续，未发现整体镜像／Transform 翻转。
   - 起点视图内栏附近有深色贴片；这是 `alpha00/shadow00` 在 glTF 透明/材质近似下的表现，官方 Shader 未复刻，不能当最终实机外观。
   - 生成器：`track_model/course722/render_course_preview.py`；测试：`test_course_preview.py`。
3. **`GetCoursePath` 参数位对应（已完成，2026-12-27 本地 `visual722-p0` 分支）**
   - 722 metadata + ELF 重定位 + Capstone ARM64 确认：`GetCoursePath` 写 `[raceTrackId,0,0,resourceId]`，`GetCourseGrassFurPath` 写 `[raceTrackId,0,1,resourceId]`；`Time` 重载尾跳到 `GetCoursePath` 并传 `resourceId=(int)time, isDivide=false`。
   - 公式与测试落在 `track_model/course722/course_visual_path722.py`、`test_course_visual_path.py`；证据账本在 `track_model/analysis/course722/course-visual-path722.json`。两个输出与 23 号卷实体逐字节来源匹配。
   - 仍未证明全赛道／全天气时段组合都存在实体；下一步按公式做只读 inventory，不要预假设覆盖完整。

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
| `track_model/course722/check_course_visual_alignment.py` | 视觉 GLB 与 CourseLane 中心线的竖直射线对齐检查器 |
| `track_model/course722/test_course_visual.py`、`test_course_visual_alignment.py`、`test_course_visual_path.py`、`test_course_preview.py` | GLB 哈希／计数／关键 Mesh／来源清单、对齐结果、视觉路径公式与预览验收（20 项） |
| `track_model/course722/render_course_preview.py` | Blender Cycles 俯视／起点预览生成器 |
| `track_model/analysis/course722/tokyo1600-visual/preview/` | 两张 1280×720 预览 PNG 与 `preview.json` |
| `track_model/course722/course_visual_path722.py` | 722 ARM64 恢复的 base／grass-fur 路径公式与 `CourseEnvParam.MakeID` |
| `track_model/analysis/course722/course-visual-path722.json` | 方法 RVA／token、ARM64 四槽证据与 23 号卷样本实体匹配 |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.glb` | 唯一当前视觉赛道 GLB |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.validation.json` | 59 部件逐项顶点／三角／材质和 10 个输入哈希 |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.alignment.json` | 2311 个中心线样本对草皮的最高命中、逐点高度差和分段统计 |
| `track_model/analysis/course722/tokyo1600-visual/tokyo-course-daytime.alignment.md` | 对齐验收摘要 |
| `track_model/analysis/course722/tokyo1600-visual/sources.json` | 官方卷、归档路径、加密与解密 SHA-256 |
| `track_model/course722/resource_path722.py` | 722 路径与资源名辅助（前序逻辑赛道恢复） |
| `track_model/course722/export_course_lane_anim.py` | 逻辑中心线导出器，不要改坏已交付的 161 个逻辑 GLB |

## 已知坑与约束

1. **推送策略**：2026-12-27 用户明确要求“本轮不要推送到 main，只存入仓库数据”，因此当前成果只在本地分支 `visual722-p0` 提交，远端 `main` 保持 `255bf6d6066add2c5dbf8687a573a0669fed6de2`。未获用户明确同意前不要 push。若后续获授权，再按既有无令牌流程：VM 生成单提交增量 bundle，本地 Windows 环境（`client:582478:1633199750672491`）校验远端基线、bundle SHA-256、提交 id 和祖先关系后普通快进推送并双端回读。禁止 force push、禁止把 token 写进仓库或输出。
2. **不要开子代理**；这是用户明确的长期偏好。
3. **不要用 719 样本、Cpp2IL 签名桩、`return 0`、NotImplementedException 或社区伪源码冒充 722 官方实现。**
4. UnityPy 的 `MeshHandler` 能正确读出本 Prefab 的 59 个网格；但其他赛道可能出现多 stream、压缩 Mesh、16-bit/32-bit 索引或顶点通道不同，先读 `Mesh.m_MeshCompression`、`MeshRenderer` 和 `m_SubMeshes`，不要硬编码通道数。
5. `PPtr` 空引用判断必须先看 `m_PathID == 0`，再看 `m_FileID`；外部引用的 `fileId` 是 `externals[fileId-1]` 的 CAB 文件名，不是仓库逻辑名。这个 bug 已在导出器修复。
6. 当前 GLB 坐标是 Unity 原始 Y-up，不做轴转换；若改坐标必须在报告里写清楚，并重做中心线对齐测试。
7. 不要把整卷 tar 或大体积原始 bundle 提交进源码仓；只提交派生 GLB、报告、来源哈希和必要脚本。
8. `sources.json` 和验证报告均包含本地输入路径／原始包工作路径（该 VM 上），它们是来源审计字段，不会影响 GLB 加载；如要做跨机器可复现，请用归档仓路径+hash 重新定位实体。

## 接手时的最短行动清单

- [x] `git -C /home/user/work/re/uma-race-lens status --short` 必须为空；本轮提交在本地 `visual722-p0` 分支，远端 `main` 未变。
- [x] 运行 `python3 -m unittest discover -s track_model/course722 -p 'test_course_*.py' -v`，12/12 通过。
- [x] 完成 `rtree` 中心线贴合检查，产出 `tokyo-course-daytime.alignment.json`：2311/2311 命中、最大绝对高度差 0.2492m。
- [x] 用 722 ARM64 核 `ResourcePath.GetCoursePath` / `GetCourseGrassFurPath` 参数位，产出 `course-visual-path722.json` 参数映射表。
- [x] 用 Blender 渲染俯视／起点视角做 UV、透明和 Transform 预览验收（`preview/`，20/20 测试）；alpha/shadow 深色贴片需官方 Shader 才能定论。
- [ ] 再决定是否扩展到第二张赛道（先用卷索引找最小依赖闭包，不要一上来全量 1093 项）。
- [ ] 若要交付给用户，先跑完全部验收再创建 ZIP/报告并更新 `/home/user/Doubao/memory/`，沿用“只追加、不改旧记录、注明日期与会话来源”。