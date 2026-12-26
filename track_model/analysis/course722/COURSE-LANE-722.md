# 722 CourseLaneAnim 与官方逻辑中心线恢复

日期：初版 2026-12-26；真实超程实体与全赛道批量更新 2026-12-27

## 结论与边界

本轮以日服 Android **versionCode 722 / 2.34.0** 的真实 `libil2cpp_722.so` 为主样本，恢复了 `CourseLaneAnim` 的距离映射、位置插值、旋转插值，`CourseLane` 的固定旋转、超程循环采样与无超程曲线时的 goal 外推，以及 `ResourcePath` 的 `an_pos` 后缀到 `course_id` 的确定映射。

已导出东京芝 1600m（`course_id=10602`）的 1001 个正式赛程逻辑中心线样本，并从官方资源归档补齐真实超程曲线，另行导出 `0…3695m` 的 2311 点主线＋完整超程 GLB。**这不是完整视觉 3D 赛道**：不包含路面 Mesh、车道宽度、地形、围栏、看台或材质。主线终点与超程起点的位置逐值完全一致；超程自身首尾存在小间隙，按官方 `fmodf` 回绕，不做人为修补。

## 1. 样本身份与证据

- 722 SO SHA-256：`beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271`
- 722 metadata SHA-256：`acebfd0b61b1a560b5f81ea38a4e27e52aa5f8f4ce9a4cc4fb30f30caa4097a66b`
- 私有实体仓：`https://github.com/xf8410/uma-722-decompile`
- 33/33 个远端实体文件已通过 `MANIFEST.sha256` 校验。
- 所有公式结论均来自 722，不从 719 RVA 或 Cpp2IL 的错误 `return 0` 推导。

| 方法 | 722 RVA | 恢复内容 |
|---|---:|---|
| `CourseLaneAnim.Distance2Time` | `0x8e3b004` | 距离映射到 0–1000 帧 |
| `CourseLaneAnim.GetPosition` | `0x8e3ac9c` | 相邻 XYZ 关键帧线性插值 |
| `CourseLaneAnim.GetRotation` | `0x8e3ab0c` | 最短半球 Quaternion.Lerp 并归一化 |
| `CourseLane._InitRotationFix` | `0x8cb2e9c` | `turn&1` 奇偶分支的固定 Euler 修正 |
| `CourseLane.GetLaneTransform` | `0x8cb3400` | 主线、超程与 goal 三分支；原始旋转乘固定旋转 |
| `CourseLane._InitGoal` | `0x8cb3060` | 终点位置、旋转与 10m 弦方向 |
| `ResourcePath.GetLanePath` | `0x8589510` | 正式赛程资源名六个格式化参数 |
| `ResourcePath.GetRoundLanePath` | `0x85897f8` | 超程资源名四个格式化参数 |
| `StaticVariableDefine.Race.CourseLane.cctor` | `0xa476294` | 固定旋转常量 |

## 2. 官方插值公式

### 距离到采样帧

真实 ARM64 为：

\[
frame = \frac{distance}{Distance}\times 1000.0f
\]

计算按 binary32 舍入。资源中的 `length=33.333335876464844` **不参与**这个映射，也不是 1000 帧的替代值。

### 位置

相邻关键帧 \(a,b\) 与帧内比例 \(t\)：

\[
P(t)=a+(b-a)t
\]

导出器逐操作执行 binary32 舍入。整数位置键逐值完全一致；小数帧采用原生中一种代数等价的求值分支，不宣称覆盖所有运行时分支的逐 bit 差异。

### 原始旋转

`GetRotation` 调用 `System.Numerics.Quaternion.Lerp`：

1. 计算两个四元数点积。
2. 点积为负时将第二个四元数取反，走最短半球。
3. 四分量线性插值。
4. 归一化。

它是 **Lerp，不是 Slerp**。

### 正式赛程内车道旋转

722 静态构造器实读：

- 右回り：Euler `(0, 180, 0)`，常量 VA `0x219efa8` 为 `(0.0f, 180.0f)`，Z 为 0。
- 左回り（`turn=2`）：Euler `(0, 0, 0)`，即恒等旋转。
- 直线（`turn=4`）：与左回り相同取恒等旋转。真实 ARM64 为 `tst w20,#1`，奇数取右回修正，偶数取恒等，不按名称猜测。
- 角度转弧度常量 VA `0x21e3ac0` 为 `0.01745329238474369f`。

`GetLaneTransform` 的四元数乘法顺序为：

\[
q_{lane}=q_{raw}\times q_{fix}
\]

不是反向相乘。位置不因该固定旋转再次变换。

## 3. 东京 1600m 导出结果

源资源：`an_pos_race10006_00_1600_00_0_0.json`

- SHA-256：`14e81348148090e52185987ae296d399212e6e9d83f81f1ada6586de6e11b1ac`
- 文件大小：242150 B
- `track_id=10006`，`Distance=1600`
- 1001 个 XYZ 与四元数采样
- 东京为左回り，固定旋转为恒等旋转
- `course_id=10602`（东京芝 1600m），已用 master 的 `race_course_set` 反算完整资源名验证
- `course_id=10611`（东京ダート 1600m）对应另一资源 `an_pos_race10006_00_1600_01_0_0`，不是本样例候选

| 验收项 | 结果 |
|---|---:|
| 样本数 | 1001 |
| 首末帧 | 0 / 1000 |
| 整数位置键 | 全部精确一致 |
| 折线弧长 | 1602.7131144519108 m |
| 弧长减 `Distance` | 2.7131144519107693 m |
| 输出四元数最大模长误差 | 2.4675216248049026e-07 |
| 中点位置插值 | 通过 |
| 正式赛程内车道旋转 | 已恢复 |
| 超程变换 | 两条公式分支均已实现；真实超程已在独立目录导出 |
| 后缀到 course_id 唯一映射 | 已完成；本样例为 10602 |
| goal 外推检查 | 通过 |

不能将弧长强行缩放到 1600m；`Distance` 是逻辑映射定义域，采样折线弧长是另一项几何量。

GLB 仅含 LINES 中心线，坐标从 Unity `(x,y,z)` 转为 glTF `(-x,y,z)`。JSON 同时保留：

- `raw_rotation_xyzw`：`CourseLaneAnim` 原始插值旋转；
- `rotation_xyzw`：正式赛程内乘过固定修正的 `CourseLane` 旋转。

## 4. `an_pos` 后缀与 `course_id` 确定映射

722 `ResourcePath.GetLanePath` 的 ARM64 参数写入顺序为 `track, track, distance, ground-1, around-1, pathType`，模板为：

\[
\text{an\_pos\_race\{track\}\_00\_\{distance:0000\}\_\{ground-1:00\}\_\{around-1\}\_\{pathType\}}
\]

| 后缀字段 | 官方含义 |
|---|---|
| `ground-1` | 0=`Turf`，1=`Dirt` |
| `around-1` | 0=`None`，1=`Inner`，2=`Outer`，3=`OuterToInner` |
| `pathType` | 0=`NormalRace`，1=`StoryRace`；RaceType 重载仅把 RaceType 3 映射为 StoryRace |

因此 `an_pos_race10006_00_1600_00_0_0` 是东京芝、None、普通赛，**唯一对应 10602**；东京ダート 1600m 的 10611 使用 `..._1600_01_0_0`。旧索引中按赛道和距离得到的双候选只是历史粗筛字段，不再是最终映射。

超程路径由 `GetRoundLanePath` 生成：

\[
\text{an\_pos\_race\{track\}\_01\_0000\_\{ground-1:00\}\_0\_\{pathType\}}
\]

它不包含正式赛程 distance 和 around。东京芝普通赛超程资源名为 `an_pos_race10006_01_0000_00_0_0`。

用上传 master 的 140 个 `race_course_set` 逐行反算普通资源名：**138 个直接命中现有 204 项资源索引**；仅 11201、11202 的资源名不在索引中。这两项是资源快照覆盖缺口，不是映射歧义。master 精确客户端版本仍未建立，映射产物只按其 SHA-256 标识，不把 master 冒称为 722 同版数据。

## 5. 超程循环采样与 goal 外推

### 有有效超程曲线

722 `GetLaneTransform` 在 `distance <= main.Distance` 时仍使用主线，包括恰好等于终点；只有 `distance > main.Distance` 才进入超程分支：

\[
r=\operatorname{fmodf}(distance-Distance,\ Overrun.Distance)
\]

\[
frame=\frac{r}{Overrun.Distance}\times1000.0f
\]

随后按同一套 XYZ Lerp、Quaternion.Lerp 采样超程曲线，并计算 `rawRotation × rotationFix`。目标 thunk `0xac73240` 的 GOT `0xb3da0a0` 经 `.rela.plt` 解析为导入符号 **`fmodf`**，不是 `min`、`clamp` 或线性延长。

### 无有效超程曲线

`_InitGoal` 先在正式主线 `D-10` 和 `D` 采样：

\[
goalDir=(P(D)-P(D-10))\times0.1f
\]

`goalPos=P(D)`，`goalRot` 是终点已经乘过固定修正的旋转。超程不可用时：

\[
P(d)=goalPos+goalDir\times(d-D),\qquad q(d)=goalRot
\]

这里使用终点前 10m 的位置弦，不归一化，也不再次乘固定旋转。东京 10602 实值：`goalPos=(-217.3055877685547, 0, 180.10000610351562)`，`goalDir=(-1.0011062622070312, -0.00009173410944640636, -0.03444519266486168)`。

### 真实超程实体与来源校验

东京芝超程已从官方归档 `xf8410/uma-android-assets-06` 的 `assets-v1/android-029-race.tar` 精确解出，路径为 `bundles/VP/VPBXGQH4K6MVGPXMQBVA7Y6CR2LYAIR3`：

- 加密 bundle：30198 B，SHA-256 `1f0ed293e2b82f8caf878fce4c06b8643d4f231b2ea30cf8a49dbdd2145a68ba`，与卷索引完全一致。
- 解密 bundle：SHA-256 `de7da82f1690c2dfd681d10224b2939adc7a27ff75137ae952b93e5a4a61668c`；UnityFS v8、LZ4 块结构验证通过。
- MonoBehaviour：`CourseLaneAnim`，Unity `2022.3.62f2`，`Distance=2095`，XYZ 与 rotation 各 1001 点。
- 规范化 raw JSON：`track_model/data/cdn-extra/an_pos_race10006_01_0000_00_0_0.json`，SHA-256 `a6b1f1be7ccd4d3c6291fa2869e2e658097cdf39de11f5a411e22c8212b4aaab`，内嵌上述来源与哈希。

### 真实接缝与完整超程导出

| 检查项 | 实值 |
|---|---:|
| 主线终点 → 超程起点位置间隙 | **0m，XYZ 逐值完全一致** |
| 主线终点 → 超程起点旋转差 | 0.05674539098981343° |
| 超程第 0 帧 ↔ 第 1000 帧位置差 | 0.3543853759765625m |
| 超程第 0 帧 ↔ 第 1000 帧旋转差 | 0.049919796650226424° |
| `D+Overrun.Distance` 周期采样 | 通过，回到超程第 0 帧 |
| 主线／超程整数位置键 | 全部精确一致 |

超程自身首尾不是数学上的完美闭合曲线；官方 `fmodf` 回绕时会有上述约 0.354m 小跳变。导出器保留这一实值，不将末点改写成首点。

独立扩展产物覆盖 `0…3695m`，即正式 1600m 加一个完整 2095m 超程周期，共 2311 个样本；折线弧长 3697.74777464018m，输出四元数最大模长误差 `2.73803926864602e-07`。原有 `tokyo1600/` 的 1001 点正式赛程产物不被覆盖。

## 6. 全赛道 raw 实体与批量 GLB

已从同一个官方 `android-029-race.tar` 批量恢复索引中的 **204/204** 条 `CourseLaneAnim`，每条均通过：加密 size/SHA-256、解密后 UnityFS 严格结构、TypeTree 解码、`m_Name`、`Distance`、XYZ/rotation 各 1001 点检查。规范化 raw 总计 46,314,629 B，位于 `data/course-official/raw-json/an_pos/`；每条都内嵌官方归档路径、加密／解密哈希和 Unity 版本，不保存 manifest key。

| 批量导出项 | 结果 |
|---|---:|
| 正 Distance 主线 | 160 条 |
| 正 Distance 超程 | 37 条 |
| 主线＋精确同 key 超程组合 GLB | 160 个 |
| 无同地面主线的独立超程 GLB | 1 个 |
| GLB 总数 | **161 个** |
| `Distance=0` 旧资源 | 7 条，仅保留 raw，不导出为有效比赛线 |
| 主线终点→超程起点位置完全一致 | 125/160 |
| 非零主线／超程位置间隙 | 35/160，全部保留实值 |
| 最大主线／超程位置间隙 | 23.38789762171579m（10201 StoryRace） |
| 最大超程自身首尾位置差 | 1.28399658203125m |
| 全部 GLB 大小合计 | 6,438,036 B |
| 输出四元数最大模长误差 | 3.7973950250957955e-07 |

配对 key 为 `(track_id, ground, pathType)`，与 722 `GetRoundLanePath` 不含正式 distance/around 的规则一致。160 条主线全部有精确配对；36 条超程被至少一条主线使用。`an_pos_race10101_01_0000_00_0_0` 是草地超程，但现有 10101 正 Distance 主线全是泥地，不能跨地面硬拼，因此作为独立超程 GLB 导出。这样 197 条正 Distance 曲线全部有几何产物。

两条 Dirt StoryRace 的文件名距离与实体内部值不同，导出以内部 `Distance` 为准并显式标记，不改写资源：

- `an_pos_race10202_00_1600_01_0_0`：文件名 1600，内部 **1650**。
- `an_pos_race10203_00_1600_01_0_0`：文件名 1600，内部 **1660**。

批量 GLB 仍只是**逻辑中心线**，不是道路视觉 Mesh。非零接缝、超程首尾间隙和内部距离差异均是实资源结果，不做平滑或伪造闭环。

## 7. 产物与复现

- `course722/export_course_lane_anim.py`：主线、超程与 goal 外推导出器。
- `course722/resource_path722.py`：资源名生成、解析与 master 全量映射器。
- `course722/test_export_course_lane_anim.py`、`test_resource_path722.py`、`test_batch_course_lanes.py`：合计 20 项测试，全部通过。
- `course722/batch_recover_course_lanes.py`、`batch_decrypt_course_lanes.js`：官方整卷到 204 条规范化 raw 的可复现恢复器。
- `course722/batch_export_course_lanes.py`：160 条组合线＋1 条独立超程 GLB 的批量导出器。
- `analysis/course722/course-lane-batch-recovery.json`：204 条 raw 的来源、哈希和验收统计。
- `analysis/course722/course-lane-batch-export.json`：161 个 GLB、接缝、turn、内部距离和机器验收总账。
- `analysis/course722/all-courses/`：160 个主线＋超程 GLB、1 个独立超程 GLB及逐线 validation。
- `data/course-official/raw-json/an_pos/`：204 条带来源记录的官方 `CourseLaneAnim` 实体。
- `data/cdn-extra/an_pos_race10006_01_0000_00_0_0.json`：带来源校验的真实超程 raw JSON。
- `analysis/course722/course-resource-map722.json`：140 个 `course_id` 的普通／超程资源名和覆盖统计。
- `analysis/course722/tokyo1600/*.centerline.json`：1001 个样本，schema `course-lane-anim-722-3`，含 10602 验证与 goal 参数。
- `analysis/course722/tokyo1600/*.glb`：正式赛程中心线 GLB。
- `analysis/course722/tokyo1600-overrun/*`：2311 点主线＋完整真实超程的 JSON、GLB 和接缝验收结果。

```bash
python3 track_model/course722/resource_path722.py \
  --master-db "$MASTER_MDB" \
  --resource-index track_model/data/course-official/an_pos-index.json \
  --out track_model/analysis/course722/course-resource-map722.json

python3 track_model/course722/export_course_lane_anim.py \
  track_model/data/cdn-extra/an_pos_race10006_00_1600_00_0_0.json \
  --out-dir track_model/analysis/course722/tokyo1600 \
  --course-id 10602 --master-db "$MASTER_MDB" --course-turn left

# 真实超程：正式1600m + 完整2095m周期，独立输出目录。
python3 track_model/course722/export_course_lane_anim.py \
  track_model/data/cdn-extra/an_pos_race10006_00_1600_00_0_0.json \
  --out-dir track_model/analysis/course722/tokyo1600-overrun \
  --course-id 10602 --master-db "$MASTER_MDB" --course-turn left \
  --overrun-source track_model/data/cdn-extra/an_pos_race10006_01_0000_00_0_0.json \
  --end-distance 3695

# 无 --overrun-source 时，Distance 之后使用 goal 直线外推。
# 全量恢复（路径按本机工具位置替换；local-work 不入仓）。
python3 track_model/course722/batch_recover_course_lanes.py \
  --volume-json "$VOL_029_JSON" --hash-key-map "$HASH_KEY_MAP" \
  --archive "$ANDROID_029_RACE_TAR" --abdecrypt "$ABDECRYPT_JS" \
  --a2u-parse "$A2U_PARSE_JS" --common-strings "$COMMON_STRINGS_JSON" \
  --bundle-verify "$BUNDLE_VERIFY_JS" --work "$LOCAL_WORK"

python3 track_model/course722/batch_export_course_lanes.py --master-db "$MASTER_MDB"
python3 -m unittest discover -s track_model/course722 -p 'test*.py' -v
```

## 8. 尚未完成

1. 路面、宽度、地形、围栏和材质等视觉 3D 资产。第三方 `courses.json` 不能替代这些官方资源。
2. 当前 `CourseLane` 恢复的是逻辑车道变换，不包含完整比赛服务端 PRNG、速度、HP、追比、焦躁、位置保持或超车公式。
