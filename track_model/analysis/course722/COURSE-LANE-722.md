# 722 CourseLaneAnim 与东京 1600m 逻辑中心线恢复

日期：2026-12-26

## 结论与边界

本轮以日服 Android **versionCode 722 / 2.34.0** 的真实 `libil2cpp_722.so` 为主样本，恢复了 `CourseLaneAnim` 的距离映射、位置插值、旋转插值，`CourseLane` 的固定旋转、超程循环采样与无超程曲线时的 goal 外推，以及 `ResourcePath` 的 `an_pos` 后缀到 `course_id` 的确定映射。

已导出东京芝 1600m（`course_id=10602`）的 1001 个逻辑中心线样本、原始旋转和正式赛程内车道旋转，并生成仅含中心线的 GLB。**这不是完整视觉 3D 赛道**：不包含路面 Mesh、车道宽度、地形、围栏、看台或材质。超程公式已经恢复并通过合成曲线测试，但东京芝超程 raw JSON 实体尚未检出，因此没有用主线数据伪造超程曲线。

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
| `CourseLane._InitRotationFix` | `0x8cb2e9c` | 左右回り固定 Euler 修正 |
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
- 左回り：Euler `(0, 0, 0)`，即恒等旋转。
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
| 超程变换 | 两条公式分支均已实现并通过测试；东京超程 raw 实体未检出 |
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

东京芝超程索引项声明 `Distance=2095`、1001 点，但当前数据目录没有对应 raw JSON 实体；因此本轮只确认公式和索引，不宣称已验证主线终点与超程起点的几何连续性，也未生成伪造的超程 GLB。

## 6. 产物与复现

- `course722/export_course_lane_anim.py`：主线、超程与 goal 外推导出器。
- `course722/resource_path722.py`：资源名生成、解析与 master 全量映射器。
- `course722/test_export_course_lane_anim.py`、`test_resource_path722.py`：合计 14 项单元测试，全部通过。
- `analysis/course722/course-resource-map722.json`：140 个 `course_id` 的普通／超程资源名和覆盖统计。
- `analysis/course722/tokyo1600/*.centerline.json`：1001 个样本，schema `course-lane-anim-722-3`，含 10602 验证与 goal 参数。
- `analysis/course722/tokyo1600/*.glb`：正式赛程中心线 GLB。
- `analysis/course722/tokyo1600/*.validation.json`：机器可读验收结果。

```bash
python3 track_model/course722/resource_path722.py \
  --master-db "$MASTER_MDB" \
  --resource-index track_model/data/course-official/an_pos-index.json \
  --out track_model/analysis/course722/course-resource-map722.json

python3 track_model/course722/export_course_lane_anim.py \
  track_model/data/cdn-extra/an_pos_race10006_00_1600_00_0_0.json \
  --out-dir track_model/analysis/course722/tokyo1600 \
  --course-id 10602 --master-db "$MASTER_MDB" --course-turn left

# 取得真实超程 raw JSON 后，可加 --overrun-source 与 --end-distance；
# 无 --overrun-source 时，Distance 之后使用 goal 直线外推。
python3 -m unittest discover -s track_model/course722 -p 'test*.py' -v
```

## 7. 尚未完成

1. 东京芝及其余赛道的超程 raw-json 实体补齐；随后验证主线／超程接缝并批量导出真实超程曲线。
2. 批量主线 raw-json 实体补齐及全赛道导出。
3. 路面、宽度、地形、围栏和材质等视觉 3D 资产。第三方 `courses.json` 不能替代这些官方资源。
4. 当前 `CourseLane` 恢复的是逻辑车道变换，不包含完整比赛服务端 PRNG、速度、HP、追比、焦躁、位置保持或超车公式。
