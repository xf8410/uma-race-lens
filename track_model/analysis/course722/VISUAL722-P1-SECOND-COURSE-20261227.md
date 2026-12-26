# 722 视觉赛道 P1：分卷定位、卷级缓存与第二赛道导出（2026-12-27）

用户纠正属实：分卷一直在仓库里，上一轮「本机无 vol 索引与整卷」是没去仓库取。本轮从仓库 Release 取齐并完成第二赛道导出与贴合验收。

## 1. 分卷盘点（实查 GitHub Release）

- `xf8410/uma-android-assets-01..15`（公开）：每仓 1 个 Release（`assets-v1`）、10 个资产 = 5 个 `android-NNN-<category>.tar` + 5 个 `vol-NNN.json`；15 仓合计 150 资产、64.81 GB，卷号 001–075 全覆盖。
- `xf8410/uma-assets-07-3d-env`（公开）：`env-part001..017.tar` 共 17 卷（3D 环境打包分卷，非 vol 索引体系，本轮未用）；`uma-assets-04-3d-env` Release 0 资产。
- 东京 10 bundle 来源卷定位：23 号卷 = `uma-android-assets-05` 的 `vol-023.json` + `android-023-_3d_cutt.tar`（1,606,922,240 B）；26 号卷 = `uma-android-assets-06` 的 `vol-026.json` + `android-026-_3d_cutt.tar`（268,933,120 B）。两 tar 下载后 SHA-256 与东京 `sources.json` 记录逐字一致（23 卷 `df3017e9…`、26 卷 `53466889…`）。
- 75 份 vol 索引全部下载建 inventory：`/pfb_env_race` 共 **1093** 项，与交接口径一致；按已定版公式解析 track 分布 19 个 track（10006 东京 80 项最多）；东京 10 条来源在索引中逐条 hash/sha256/卷号全对上。
- 白天主体 `pfb_env_race{track}_0000_002` 共 18 条，全部在 23 号卷。

## 2. 卷级缓存与依赖闭包管线

脚本 `visual722-p1/visual722_p1_pipeline.py`：vol 索引 inventory → manifest deps 递归闭包（跳过 shader 与 gallopdefault，与东京 sources 口径一致）→ 缓存卷 tar 按 `bundles/<hash[:2]>/<hash>` 精确抽取（不整卷展开）→ 加密 SHA-256 对 vol 索引逐项校验 → manifest key 解密（XOR 密钥流，算法源自 uma-cdn-decrypt 工具；key 只存本机 `manifest-3d_cutt.local.json`，不入仓不入报告）→ UnityFS 头校验 → 写 `sources-<track>.json`（无 key）。

闭包对比（白天主体，跳过 shader/gallopdefault 后）：东京 10006 为 10 bundle/11.19 MB；最小的是 10203（4 bundle/7.05 MB）与 10103（6 bundle/6.74 MB）。选 **10203**（bundle 数最少、主体最小 2,313,933 B）作第二赛道。

## 3. 第二赛道 10203 导出

- 闭包 4 bundle：主体（23 卷）+ turf lm00/lm01 材质（26 卷）+ monitor 材质（26 卷）；加密哈希逐项与 vol 索引一致，解密后 UnityFS 头全过。
- 导出器复用 lens 仓 `export_course_visual.py`（先读代码；本地副本加一处补丁：空 Mesh 引用跳过并记录——10203 有 1 个 MeshRenderer 的 mesh 指针为空，东京无此情况）。
- GLB：7,766,464 B，SHA-256 `85c2b0ed2141e6b2db0851452b24d22af6c8ba9fd254d13692eff36554f79de5`；73 GameObject/Transform、45 MeshFilter/Renderer、导出 44 Mesh、156,282 顶点、131,180 三角、11 材质、2 贴图；未解析可选引用 1（空 Mesh）。
- 材质仍为 glTF 近似，非官方 Shader 等价（口径不变）。

## 4. 中心线贴合验收：通过

中心线取 lens 仓 `an_pos_race10203_00_1600_00_0_0.glb`（1901 点，主赛程 1600m + 超程至 3040m，X 反射还原），道路面 turf_lm00/lm01 共 6,065 三角，竖直射线法同东京轮。

| 范围 | 点数 | 命中 | dy 中位 | dy 最大绝对值 |
|---|---:|---:|---:|---:|
| 主赛程 0–1600m | 1001 | 1001（100%） | −0.00005m | 0.00009m |
| 超程 >1600m | 900 | 900（100%） | −0.00017m | 0.00028m |

10203 为平坦赛道，中心线与路面高度差在亚毫米级，全点命中、无道路外点。视觉网格与逻辑中心线对齐在第二条赛道上再次成立，管线可扩展性验证通过。

## 5. 产物与下一步

- 本地：`visual722-p1/`（管线脚本、sources-10203.json、GLB、validation、alignment、vol 索引与卷缓存；manifest 含 key 只留本机）。
- 推 lens 实验分支 `research/visual722-p1-20261227`：报告、管线脚本、sources、validation、alignment（大 GLB 是否入仓待定，先不推）。
- 下一步：批量导出其余 16 条白天主体（同管线，卷缓存已就绪）；季节/天气/时段变体改 resourceId 即可；渲染预览仍未做（无 Blender）。
