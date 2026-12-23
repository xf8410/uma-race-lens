# 碰撞 / 堵车 / 包围机制 — 代码实物核查

> 2026-12-23。证据源：`data/race-paramdefine.json`（ast_race_paramdefine，paramDefineVersion 20180828）、
> 719 切片 `il2cpp/gallop-slice/FORMULAS-SPEED-POSITION.md` §7、`FORMULAS-STANDALONE.md` §1.1/§1.5、
> 722 反编译 `~/workspace/projects/uma-722-decompile/full/src-tree/umamusume/Gallop/HorseRaceAIBase.cs`
> （`_CheckFrontBlock` :934、`_CheckSideBlock` :958、`UpdateAroundHorsesParam` :586）、
> 引擎 `engine/sim.py`（`calc_block_cap_rate` :93、封堵 :641、`_spatial_state` :1171）。
> 分级：**实证**=代码/参数实物直读；**推断**=换算或语义映射；**未知**=本体不在客户端/伪影未读。

## 0. 一句话结论

**没有 3D 物理碰撞体积。** 比赛判定是二维点判定：每匹马只有纵向距离 `distanceGap`（米）
与横向归一化道宽差 `laneGap`（道宽单位）两个标量（`AroundHorse` 结构，722 `UpdateAroundHorsesParam`
逐匹算这两个差值）。所谓“碰撞盒”是几个**阈值矩形/梯形**，不是模型包围盒、没有胶囊体、
没有物理引擎推挤。3D 模型只是把 (pos, lane) 画出来，模型胖瘦不参与判定。
“包厢/包围”和“堵死”都真实存在，但分别是两个不同判定：`is_surrounded`（技能条件）和
`IsBlockAll`（前+内+外三面封死），见 §4/§5。

## 1. 基本单位

| 量 | 值 | 分级 | 依据 |
|---|---|---|---|
| 1 马身 | **2.5 m** | 实证 | `RaceUtil.Distance2BashinFloat(d)=max(d,0)/2.5`（FORMULAS-STANDALONE §1.5）；`GetHorseLength` 同除 2.5 |
| 横向单位 | 归一化**道宽**（laneDistance） | 实证 | paramdefine 全部横向阈值均为 0.04~0.42 的小数值；初始跑道每闸 1/18 道宽（`CalcInitialLane` 实读，sim.py:71） |
| 1 马宽 | 1/18 道宽 ≈ 0.0556 | 推断·强 | `Skill.InfrontHorseNearLaneDistance=0.0556` 与理论“横向<1马宽”吻合；各阈值均为 1/18 的整/半倍数（见下表） |
| 1 道宽 | 11.25 m → 1 马宽 = 0.625 m | **推断** | `CalcWorldPosXFromLane` 乘数被反编译大常数伪影吞掉未读到（FORMULAS-STANDALONE §1.6）；11.25 由马宽 0.625m 反推，与变道速度量级自洽（engine/LANE-SPEED-RECONCILE.md）。**所有米制横向数值都带这个换算不确定性，道宽/马宽口径是准的** |
| 纵向单位 | 米 | 实证 | FrontBlockDistanceGap=2 与速度 m/s、赛道距离同量纲 |

横向阈值的马宽口径（×18，全部整齐，佐证 1/18 马宽）：

| 参数 | 道宽 | 马宽 | 米(@11.25) |
|---|---|---|---|
| Block.FrontBlockLaneGap | 0.041667 (=1/24) | 0.75 | 0.469 |
| Block.SideBlockLaneGap | 0.111111 (=1/9) | 2 | 1.250 |
| Near.LaneDistanceThreshold | 0.16666 | 3 | 1.875 |
| Surrounded.LaneGap1 | 0.16666 | 3 | 1.875 |
| Surrounded.LaneGapAbs2 | 0.08333 (=1/12) | 1.5 | 0.938 |
| Skill.Infront/BehindHorseNearLaneDistance | 0.0556 | 1 | 0.625 |
| CongestionLaneGapAbs | 0.30 | 5.4 | 3.375 |
| CheckMoveToSideEnable 空间门槛 | 1/12≈0.08333 | 1.5 | 0.938 |

## 2. 前方封堵（堵车主判定）[实证]

`_CheckFrontBlock(distanceGap, laneGapAbs)`（719/722 两版一致，722 :934-956 直读）：

```
0 < distanceGap < Block.FrontBlockDistanceGap (=2.0 m)
且 laneGapAbs <= (1 - 0.6 * distanceGap / 2.0) * Block.FrontBlockLaneGap (=0.041667 道宽)
```

- **梯形，不是矩形**：横向半宽随纵向距离线性收窄。贴脸(gap→0)半宽 0.75 马宽(0.469m)，
  gap=1m 时 0.525 马宽(0.328m)，gap=2m 处 0.3 马宽(0.188m)。常数 0.6 为代码硬编码，
  paramdefine 无此字段。
- 多个候选时取 distanceGap 最小者为 `_blockHorse`（封堵马）。
- 注意判定只看**中心点差**：两马中心横向差 <0.75 马宽才算堵，即横向体积等效半宽 0.375 马宽/匹
  （若按两等宽盒相交理解）——比视觉模型窄得多，模型看着“贴着”不等于判定堵。

### 封堵减速（速度上限）[实证]

`RaceUtil.CalcMaxSpeedBlock(blockHorse)`（FORMULAS-STANDALONE §1.1 实读+伪影修正）：

```
t    = clamp(gap / FrontBlockDistanceGap, 0, 1)          # gap 单位 m，分母 2.0
rate = 0.988 + (1.0 - 0.988) * t                        # FrontBlockMaxSpeedRateMin/Max
cap  = rate * 前马当前速度 (GetLastSpeed)
实际速度上限 = max(cap, 自身 minSpeed)                    # Info.CalcMaxSpeed，地板保护
无封堵时上限 = 30.0 m/s
```

| gap (m) | 0 | 0.5 | 1.0 | 1.5 | 2.0 |
|---|---|---|---|---|---|
| rate | 0.988 | 0.991 | 0.994 | 0.997 | 1.000 |
| 梯形半宽 (马宽) | 0.750 | 0.638 | 0.525 | 0.413 | 0.300 |

即堵死贴脸也只是被压到前马速度的 **98.8%**——不是撞停、不是额外减速度，
是“跟车上限”：你比前马快多少都用不上，还要被削 1.2% 慢慢拉开/被迫变道。
真正的损失来自**持续时间**（终盘几秒跟车 = 目标速度技能全程打折）与变道绕行距离，
不是单帧减速。另：封堵时自身 minSpeed 疑似被前马 minSpeed 封顶（FORMULAS-SPEED-POSITION §3.1，[推断]，变量错位伪影）。

## 3. 侧面封堵 [实证]

`_CheckSideBlock(distanceGapAbs, laneGapAbs)`（722 :958 起）：

```
|distanceGap| < Block.SideBlockDistanceGap (=1.05 m)
且 |laneGap| < Block.SideBlockLaneGap (=0.111111 道宽 = 2 马宽 = 1.25 m)
```

- 按 laneGap 符号分内侧封堵马 `_blockHorseIn` / 外侧 `_blockHorseOut`。
- 作用在**变道执行层**：`MoveLane` 中向内移动且 `!IsEnableInMove` 直接 return 不动
  （FORMULAS-SPEED-POSITION §7.3 实读）。`IsEnableInMove = 内侧无封堵马 且 laneDistance > LaneDistanceMin+0.0001`，外侧对称。
- 侧向空间 `InLaneSpace/OutLaneSpace` = 纵向 ±1.05m 内同侧最近马的 laneGapAbs
  （初值到赛道边界距离，[推断]）；`CheckMoveToSideEnable` 要求某侧空间 ≥ 1/12 道宽（1.5 马宽）。
- 侧面封堵**不直接减速**，只锁变道方向。技能条件 `blocked_side_continuetime` 计时此状态；
  中盘持续时间越长，相关技能倍率越高（paramdefine `Skill.BlockedSideMaxContinueTime*`：
  阈值 2/4/6/999s → 倍率 1/2/3/4，实物数值）。

## 4. 堵死 IsBlockAll [实证]

```
IsBlockAll = IsBlockFront 且 !IsEnableInMove 且 !IsEnableOutMove
```
（`HorseRaceInfo.IsBlockAll`，src-horse :5018-5036 直读；722 同名方法在位）

即：前方 2m 梯形内有马 + 内侧 1.05m×2马宽内有马（或贴内栏）+ 外侧同理 → **真·堵死**：
速度被压到前马×0.988~1.0，且两个方向都变不了道，只能等前方/侧方马拉开。
`GetBlockAllContinueTime(frontTime, sideTime) = min(两者)`（RaceUtil #1588 实读）为堵死持续计时。
注意贴内栏时内侧天然不可移动，所以内道马只需前+外两匹即可被堵死——内道包厢的成因。

## 5. 包围 is_surrounded [参数实证 / 组合方式未知]

- paramdefine `Surrounded` 组实物：`DistanceGapAbs1=1.5, LaneGap1=0.16666(3马宽),
  DistanceGap2=3, LaneGapAbs2=0.08333(1.5马宽)`。
- 但判定本体 `UpdateSurrounded()/get_IsSurrounded()` 在客户端是**抽象方法**，
  唯一具体实现（Replay 类）为空体/恒 false（src-horse extra :105-113；722 `HorseRaceAIBase:584`
  仍 abstract，hook 表中 RVA 为 NULL）。真实模拟 AI 不在客户端（与目标速度/位置意识同批阴性结论）。
  技能侧有 `SkillTriggerSurrounded` 空类占位（722 src-tree）。
- 理论 5.1 口径（data/THEORY-PARAM-RECONCILE.md:102）：两组矩形
  「前后 ±1.5m / 横向 3 马宽」与「前后 ±3m / 横向 1.5 马宽」——形状是**十字/双矩形**，
  不是圆。组合方式（两矩形内各需几匹？是否分前后左右计数？）**未知**。
- 引擎现行映射（sim.py:1241-1260）[推断·自创]：前(0<gap<3, 横<1.5马宽) 且
  后(同) 且 侧(|gap|<1.5, 0<外侧横差<3马宽) 三方向均有马。注意侧方只查外侧一向，
  与参数名 `LaneGap1`（无 Abs）vs `LaneGapAbs2`（带 Abs）的命名差异方向一致但未经代码证实。

## 6. 拥挤 Congestion [实证]

`UpdateAroundHorsesParam` 内：`laneGapAbs <= CongestionLaneGapAbs(0.30 道宽=5.4马宽)
且 distanceGap > 0` 的马计数，`IsCongestion = CongestionCount >= 3`
（CongestionHorseCntThreshold=3）。即前方横向 ±5.4 马宽扇区内有 ≥3 匹 = 拥挤状态
（等号归属为比较展开伪影，阈值实读）。消费方（影响什么决策）未读，引擎未实现。

## 7. 引擎现状与官方的差异（sim.py）

| 项 | 官方 | 引擎现行 | 影响 |
|---|---|---|---|
| 前方判定形状 | 梯形，半宽 0.469→0.188m | **矩形半宽 0.969m**（`0.0416667×11.25+0.5`，+0.5 为自创宽容，sim.py:648） | 横向宽 2~5 倍，**系统性高估堵车率**，差/追在马群中被过度压速 |
| 速度上限式 | rate 随 gap 线性 0.988→1.0 × 前马速度，作用于当前速度 cap，带 minSpeed 地板 | 公式已对齐（`calc_block_cap_rate`），但压在 **target** 上而非当前速度 cap（架构残余，sim.py:653-659 注释自认） | 减速响应比官方慢一拍（靠 decl 衰减），贴脸瞬间引擎仍可短暂超速 |
| 封堵马选择 | gap 最小者 | gap 最小者 ✓ | 一致 |
| 侧面封堵 | 执行层阻止该方向变道 | 只计 `blocked_side_time`，不阻止横移（目标跑道 ±1m 自创，sim.py:660） | 引擎马可穿过侧方马变道，低估包厢锁死 |
| IsBlockAll | 前+内+外三面判定+计时 | 未实现（只有 blocked 布尔） | 无法标注/统计真堵死 |
| is_surrounded | 本体未知 | 三方向映射[推断] | 技能条件近似，口径待逐帧数据校准 |
| Congestion | 前方 5.4 马宽内 ≥3 匹 | 未实现 | 未知消费方，暂无影响评估 |
| 技能收益折算 | — | blocked 时 benefit×0.5（sim.py:1605）[自创估算 S-13] | 非游戏机制，仅三层有效性估算 |

修正优先级建议（改引擎需重录基线）：①前方判定改梯形（纯判定式替换，0.6 与阈值均实证）；
②侧面封堵执行层阻止；③cap 改作用于当前速度。①影响最大。

## 8. 未知清单

1. 1 道宽的米数（`CalcWorldPosXFromLane` 乘数伪影）——11.25m/马宽 0.625m 仍为推断，
   需赛道实物（LaneDistanceMax 与赛道宽度对照）或逐帧数据定案。
2. `is_surrounded` 组合方式与计数门槛（本体不在客户端）。
3. Congestion 的消费方；目标跑道选择策略（绕行方向/时机）本体不在客户端。
4. 理论 5.1 的“重叠判定 0.4m/0.4马宽、外弹 0.4马宽”在 paramdefine 无对应字段，
   代码切片未见——**未证实**，3D 可视化不要画成官方机制。
5. 封堵时 minSpeed 被前马封顶一条为伪影推断。

## 9. 3D 可视化参数（直接可用）

坐标约定：纵向 x=pos(m)，横向 z=lane(m，引擎口径 0~18)。判定盒与视觉模型分开画：
模型按马身 2.5m 长、1 马宽 0.625m 宽的示意盒即可（视觉尺寸非判定）。

```json
{
  "horse_visual_box_m": {"length": 2.5, "width": 0.625, "note": "1马身x1马宽示意，非判定体积"},
  "front_block_trapezoid": {
    "shape": "梯形(前方)", "length_m": 2.0,
    "half_width_m_at_gap0": 0.469, "half_width_m_at_gap2": 0.188,
    "formula": "half_w = (1-0.6*gap/2)*0.041667道宽",
    "color": "red, 触发时填充+连线到封堵马, 标注 cap=前马速x(0.988+0.006*gap)"
  },
  "side_block_box": {
    "shape": "矩形(左右各一)", "longitudinal_m": [-1.05, 1.05],
    "lateral_half_width_m": 1.25, "color": "orange, 内/外分别标注 In/Out 锁"
  },
  "block_all": {
    "condition": "front && !enableIn && !enableOut",
    "label": "堵死✕ + 持续秒数(min(前,侧)计时)", "color": "black/red 闪烁边框"
  },
  "surrounded": {
    "shape": "双矩形十字(非圆)", "rectA_m": {"long": [-1.5, 1.5], "lat_half": 1.875},
    "rectB_m": {"long": [-3.0, 3.0], "lat_half": 0.938},
    "color": "purple 虚线, 标注'包围(组合方式推断)'"
  },
  "near_box": {"long_m": [-3, 3], "lat_half_m": 1.875, "color": "gray 淡, near_count 用"},
  "congestion": {"front_only": true, "lat_half_m": 3.375, "threshold_count": 3,
                 "color": "yellow 扇区, 标注拥挤计数"},
  "lane_grid": {"horse_width_m": 0.625, "note": "横向网格按1马宽画, 闸位间距=1马宽"}
}
```

标注分级提醒：梯形/侧盒/堵死/拥挤为实证可实线画；包围双矩形参数实证但组合推断，
用虚线+注记；横向米数整体带 11.25 换算推断，图注标明“横向 1马宽=0.625m[推断]”。
