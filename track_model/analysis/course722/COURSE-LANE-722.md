# 722 CourseLaneAnim 与东京 1600m 逻辑中心线恢复

日期：2026-12-26

## 结论与边界

本轮以日服 Android **versionCode 722 / 2.34.0** 的真实 `libil2cpp_722.so` 为主样本，恢复了 `CourseLaneAnim` 的距离映射、位置插值、旋转插值，以及 `CourseLane` 在正式赛程内使用的固定旋转修正。

已导出东京 1600m 资源的 1001 个逻辑中心线样本、原始旋转和正式赛程内车道旋转，并生成仅含中心线的 GLB。**这不是完整视觉 3D 赛道**：不包含路面 Mesh、车道宽度、地形、围栏、看台或材质；超程外推和资源后缀到 `course_id` 的唯一映射仍未闭环。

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
| `CourseLane.GetLaneTransform` | `0x8cb3400` | 原始旋转乘固定旋转 |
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
- 候选 `course_id`：10602（芝）与 10611（ダート）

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
| 超程变换 | 未导出 |
| 后缀到 course_id 唯一映射 | 未完成 |

不能将弧长强行缩放到 1600m；`Distance` 是逻辑映射定义域，采样折线弧长是另一项几何量。

GLB 仅含 LINES 中心线，坐标从 Unity `(x,y,z)` 转为 glTF `(-x,y,z)`。JSON 同时保留：

- `raw_rotation_xyzw`：`CourseLaneAnim` 原始插值旋转；
- `rotation_xyzw`：正式赛程内乘过固定修正的 `CourseLane` 旋转。

## 4. 产物与复现

- `course722/export_course_lane_anim.py`：导出器。
- `course722/test_export_course_lane_anim.py`：6 项单元测试，全部通过。
- `analysis/course722/tokyo1600/*.centerline.json`：1001 个样本。
- `analysis/course722/tokyo1600/*.glb`：中心线 GLB。
- `analysis/course722/tokyo1600/*.validation.json`：机器可读验收结果。

```bash
python3 track_model/course722/export_course_lane_anim.py \
  track_model/data/cdn-extra/an_pos_race10006_00_1600_00_0_0.json \
  --out-dir track_model/analysis/course722/tokyo1600 \
  --course-id-candidates 10602 10611 --course-turn left

python3 -m unittest discover -s track_model/course722 -p 'test*.py' -v
```

## 5. 尚未完成

1. `an_pos` 资源后缀到每个 `course_id` 的唯一映射。目前东京 1600m 仍有 10602/10611 两个候选，不能任选其一。
2. 超程 `CourseOverRunLaneAnim` 与无超程曲线时的 goal 外推导出。
3. 批量 raw-json 实体补齐及全赛道导出。
4. 路面、宽度、地形、围栏和材质等视觉 3D 资产。第三方 `courses.json` 不能替代这些官方资源。
