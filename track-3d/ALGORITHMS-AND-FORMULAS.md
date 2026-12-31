# 赛道逆向：全部算法、算式与验证口径

本文是 `ALGORITHMS-TRACK-REVERSE.md`（P1–P17）与 `CALCULUS-TRACK-REVERSE.md` 的公式/算法索引。所有公式只用于说明计算过程；凡经验拟合系数均标注为“经验/校准”，不当作官方公式。

## 1. 基础几何与预处理

### 1.1 弧长参数化

对三维中心线采样点 \(\mathbf r_i=(x_i,y_i,z_i)\)：

\[
\Delta s_i=\lVert \mathbf r_{i+1}-\mathbf r_i\rVert,\qquad
s_i=\sum_{j<i}\Delta s_j
\]

等弧长重采样到 256 点时，用 SG 平滑或 B 样条插值；东京 2400m 重采样弧长 2399.982m（差 0.018m）。

### 1.2 Savitzky–Golay 与三次样条

- SG(7,2) 用局部二次多项式最小二乘平滑，奇数点留一 RMSE 0.0277m。
- 三次自然/clamped 样条留出点 RMSE 0.0389m。
- 结论：固定预处理 = SG 平滑 + 等弧长重采样。

### 1.3 三次 clamped B 样条（推荐赛道基）

\[
\mathbf r(s)=\sum_{j=0}^{n_c-1} B_{j,3}(s)\,\mathbf P_j
\]

`n_c=64` 时 121 条赛道偶点拟合/奇点测试水平 RMSE 中位 0.034m、p90 0.083m、max 0.152m；高度 RMSE 中位 0.0035m、p90 0.0087m、max 0.0468m；3D RMSE 中位 0.0342m。

### 1.4 Chebyshev 对照（同自由度）

\[
\mathbf r(s)\approx\sum_{k=0}^{d} \mathbf c_k T_k(u),\qquad u\in[-1,1]
\]

用于证明“开放赛道比周期基合适”：与傅里叶总自由度相同（每维次数 \(2K\)）时，Chebyshev 在 K=8/16 把 RMSE 从 24.98/17.73m 降到 2.73/0.53m；但到 48/64 自由度出现 Runge 振荡，不适合全局压缩。

## 2. 曲率、挠率、Clothoid

### 2.1 三维曲率与挠率

\[
\kappa=\frac{\lVert\mathbf r'\times\mathbf r''\rVert}{\lVert\mathbf r'\rVert^3},\qquad
\tau=\frac{(\mathbf r'\times\mathbf r'')\cdot\mathbf r'''}{\lVert\mathbf r'\times\mathbf r''\rVert^2}
\]

离散实现：对 256 点等弧长曲线做中心差分，曲率用 5 点移动平均压噪。

- 东京 2400：\(\int\kappa\,ds=6.5273\ \text{rad}=373.98^\circ\)，总航向 360°（+3.9% 来自绝对值/3D 竖向/微摆）；
- 挠率 \(|\tau|\) 中位 0.001257、p90 0.086355。

### 2.2 水平面带符号曲率（赛道指纹使用）

对水平面 \(x,z\) 计算航向 \(\theta=\operatorname{atan2}(\Delta x,\Delta z)\)，带符号曲率：

\[
\kappa_{\text{signed}}=\frac{\Delta\theta}{\Delta s},\qquad
\kappa=\frac{\omega}{v},\qquad
\kappa=\frac{a_{\text{lat}}}{v^2}
\]

在曲率指纹中再做 SG(9,2) 平滑。

### 2.3 Clothoid 线性曲率拟合

对官方弯道段拟合：

\[
\kappa(s)=a+b s
\]

422 段：\(R^2\) 中位 0.482，相对常数曲率模型 RMSE 改善中位 28.0%。只能用于标注入弯/出弯过渡，不能单独代表全弯。

## 3. 变点分段、HMM 与状态估计

### 3.1 PELT / DP 变点分段

对 \(z_i=\log\kappa_i\) 做 L2 分段最小化：

\[
\min_{\text{segments}}\sum_{\text{seg }m}\sum_{i\in m}(z_i-\bar z_m)^2+\beta\,K
\]

用 BIC 风格惩罚 \(\beta\)；本次是精确 \(O(n^2)\) DP（非剪枝 PELT）。121 条赛道：IoU 中位 0.847，段数中位 5 vs 官方 4。

### 3.2 二状态高斯 HMM / Viterbi

状态 \(q_i\in\{\text{straight},\text{corner}\}\)，发射：

\[
p(z_i\mid q_i=c)=\mathcal N(z_i;\mu_c,\sigma_c^2),\qquad z_i=\log\kappa_i
\]

转移矩阵按训练折统计；Viterbi 递推：

\[
\delta_i(c)=\max_{c'}\big[\delta_{i-1}(c')+ \log A_{c',c}\big]+\log p(z_i\mid c)
\]

按赛道 5 折交叉验证：准确率 0.953、F1 0.949、IoU 0.903（10 种算法中最好）。

### 3.3 Kalman/RTS（\([s,v,a]\) 常加速度模型）

状态与观测：

\[
\mathbf x_k=[s_k,v_k,a_k]^T,\quad
\mathbf x_{k+1}=\begin{bmatrix}1&\Delta t&\tfrac12\Delta t^2\\0&1&\Delta t\\0&0&1\end{bmatrix}\mathbf x_k+\mathbf w_k,\quad
\mathbf y_k=\begin{bmatrix}1&0&0\\0&1&0\end{bmatrix}\mathbf x_k+\mathbf v_k
\]

前向 Kalman + 后向 RTS 平滑；模拟器 3 匹马逐秒验证：位置 RMSE 0.724–1.008m、速度 RMSE 0.510–0.741m/s。尚未用真实回放扫 Q/R 调参。

## 4. 圆拟合、分割、压缩、DTW

### 4.1 LM 圆拟合

拟合圆心 \((a,b)\) 与半径 \(R\)，径向残差：

\[
r_i=\sqrt{(x_i-a)^2+(y_i-b)^2}-R
\]

Levenberg–Marquardt 迭代：

\[
(\mathbf J^T\mathbf J+\lambda\,\mathrm{diag}(\mathbf J^T\mathbf J))\,\Delta\boldsymbol\theta=-\mathbf J^T\mathbf r
\]

422 个官方弯道段：半径中位 129.2m、RMS 中位 0.34m。京都 2400 独立单弯（同一 512 点）：corner1 144.3m/RMS0.27、corner2 127.1m/RMS0.15、corner3 141.0m/RMS2.49、corner4 128.4m/RMS2.70。

### 4.2 周期傅里叶（负结果）

DFT：

\[
X_k=\frac1N\sum_{n=0}^{N-1} x_n e^{-i2\pi kn/N},\qquad
x_n=\sum_{k=-K}^{K} X_k e^{i2\pi kn/N}
\]

东京 2400 256 点：K=4/8/16/32 的 RMSE 33.77/24.98/17.73/12.38m，首尾闭合差 2.17/11.90/32.14/72.41m；原始首尾差 312.9m（153 条 step8 赛道首尾差中位 306.0m，首尾差/弧长中位 17.4%）。

**三项独立证伪**：

1. 周期函数必须 \(f(0)=f(2\pi)\)；首尾差 312.9m 是邻接步长中位 9.41m 的 33.2 倍；
2. 闭合合成曲线阳性对照：K=8/16/32 RMSE=0.000m；
3. 同自由度开放 Chebyshev 对照：K=8/16 时 RMSE 2.73/0.53m，比傅里叶低 1–2 个数量级。

### 4.3 DTW / 地图匹配

累积距离：

\[
D(i,j)=d(i,j)+\min\{D(i-1,j),D(i,j-1),D(i-1,j-1)\}
\]

17 对变体曲线二维 DTW 距离中位 121.2m；32 个合成带噪观测（±0.4m）沿程误差中位 4.71m。真实回放噪声下仍需重测。

### 4.4 速度—曲率包络

\[
a_{\text{lat}}=v^2\kappa,\qquad
v\le \sqrt{a_q/\kappa}
\]

模拟器 515 个弯道样本：a_lat p10=1.23、p50=2.04、p90=3.48 m/s²；留一马 p90 包络越界率中位 10.5%、p95 5.3%。只能当上界约束，不能当点速度预测；模拟器速度时间上升与弯道位置混淆，Spearman +0.268 不能作物理结论。

## 5. P1–P8：回放接口、BA、边界、识别、压缩、3D 坡度

### 5.1 P1 分位数样条回归

对 lane(s) 的 \(\tau\in\{0.05,0.50,0.95\}\) 拟合：

\[
\min_{\boldsymbol\beta}\sum_i \rho_\tau\big(y_i-\mathbf B(s_i)\boldsymbol\beta\big)
+\lambda\sum_j(\Delta^2\beta_j)^2
\]

其中 \(\rho_\tau(u)=u(\tau-\mathbf 1[u<0])\)，用 IRLS 求解；三次 B 样条基 + 二阶差分惩罚。合成数据：q05 RMSE 0.064 lane 单位、q95 0.222、样本内覆盖率 89.1%、留一马中位 86.4%。模拟器 lane 大量为 0，覆盖率仅 21.7%，不能用来验证宽度。

### 5.2 P2 分层中心线 Bundle Adjustment

联合估计中心线 B 样条控制点 \(\mathbf C\) 与每匹马 6 控制点 lane 样条 \(\mathbf L_h\)，观测投影到中心线法向：

\[
\min_{\mathbf C,\{\mathbf L_h\}}\sum_{h,i}\rho_{\text{Huber}}\big(r_{h,i}(\mathbf C,\mathbf L_h)\big)
\quad\text{s.t.}\quad \frac1H\sum_h \mathbf L_h(s)=0
\]

零均值规范把平均 lane 吸收回中心线，保证可辨识。5 个随机种子：初始偏置 1.506m → 分层 Huber BA 中位 **0.346m**（范围 0.252–0.434）；去掉零均值规范退化到 0.850m；马数消融 6/12/24 匹 = 0.735/0.515/0.252m。

### 5.3 P3 横向边界

对修正后 lane 拟合 q05/q95；合成真值来自 6000 次蒙特卡洛。5 种子中位：q05 RMSE 0.718→**0.259m**、q95 1.082→**0.444m**、宽度 RMSE 1.241→**0.542m**。

### 5.4 P4 课程识别与沿程定位

每条 unique 赛道按三维弧长重采样 256 点，水平面带符号曲率 + SG(9,2) 作为指纹；查询弧段（全长的 30%/50%/70%）重采样 48 点、加高斯曲率噪声，在所有赛道/滑动窗口做标准化相关（stride=2）。50% 弧段 σ=0.0006 时 top-1=99.2%、top-5=100%、沿程误差中位 0.0m / p90 9.2m；30% 弧段 σ=0.0003 时 top-1=87.6%、top-5=95.0%。

### 5.5 P5–P7 B 样条压缩验证

- 压缩：n_ctrl=32/48/64 时水平 RMSE 中位 0.189/0.073/0.034m；64 为推荐（最差 0.152m）。
- 曲率保持（n_ctrl=64）：曲率相关中位 0.9982、官方弯道半径误差中位 1.05%/p90 3.64%/max 10.15%。
- 弯道分段（P7）：原曲线 vs 64 控制点压缩 HMM 掩码 IoU 中位 0.9818；与官方 `corners` IoU 中位 0.921、官方连续弯道块命中 213/214。边界误差来自官方粗块而非压缩。

### 5.6 P8 三维高度与机制坡度

3D B 样条同时拟合 \((x,y,z)\)，64 控制点高度 RMSE 中位 0.0035m。对官方 226 个坡段中间 60% 计算几何坡度：

\[
\text{slope}(\%) = \frac{dy/ds}{\sqrt{(dx/ds)^2+(dz/ds)^2}}\times 100
\]

方向一致率 223/226=98.7%；全局回归 观测 = 0.8246×官方 + 0.0326%（r=0.9350）；但幅值随坡度等级非线性（+1% 约 0.5×，-2% 约 1.3×）。结论：3D 高度只能做展示/方向检查，机制坡度必须用 `slope-table.json` / `courseeventparam`。

## 6. 微积分对账（CALCULUS 报告）

### 6.1 速度积分

\[
s(t_1)-s(t_0)=\int_{t_0}^{t_1}v(t)\,dt,\qquad
\Delta s\approx\sum_i\frac{v_i+v_{i+1}}2\Delta t
\]

模拟器东京 2400 9 匹马逐秒：误差 -1.31..+0.55m（相对 -0.055%..+0.023%），来自采样/内部 15 tick/s。

### 6.2 中心线曲率

\[
T(s)=\frac{dr}{ds},\quad \kappa(s)=\left\|\frac{dT}{ds}\right\|,\quad R(s)=\frac1{\kappa(s)}
\]

东京 2400 官方弯道内/外平均曲率比 16.72×（120 条唯一映射赛道中位；四分位 13.18–21.80×），简单阈值弯/直准确率中位 96.8%，范围 76.6–100%。

### 6.3 真实回放运动学（P9）

对两场唯一京都 2400 回放：

\[
\Delta s=\int v\,dt,\qquad \text{error}=s(t_{k+1})-s(t_k)-\tfrac12(v_k+v_{k+1})(t_{k+1}-t_k)
\]

- 1798034355：168 帧/9 马/1503 相邻对，dt 0.0666s×65 + 1.0656s×102，绝对误差中位 0.0246m/p90 0.1209m/max 1.5011m；
- 1798042889：207 帧/9 马/1854 对，dt 0.0666s×102 + 1.0656s×104，中位 0.0156m/p90 0.0912m/max 0.7322m；
- 有符号均值 -0.0135 / -0.0086m；`pos_m` 与 `speed_raw/100` 单位一致；冲线插值全部 2400.0m。

### 6.4 速度指纹识别

取 2400m 候选 12 条，4m 网格，速度相对 200m 滑动均值的残差与候选 \(|\kappa|\) 求 Pearson 相关；两场独立回放 top-1 均为 10809 京都 2400m 草地（r=-0.346 / -0.227；领先第二名 0.338 / 0.305；9/9 匹马逐马 top-1）。

## 7. 真实回放阶段、技能、体力与横向标定（P10–P17）

### 7.1 横向单位标定（P11）

\[
\text{1 道宽}=11.25\text{m},\quad \text{lane\_raw 单位}=1/10000\text{ 道宽}
\]
\[
\boxed{\text{lane\_m}=\text{lane\_raw}\times\frac{11.25}{10000}
=\text{lane\_raw}\times 0.001125}
\]

两场京都 2400 首帧 9 闸位 `[0,555,1111,1666,2222,2777,3333,3888,4444]` 与 \(i\times10000/18\) 最大偏差 0.89 raw（1.00mm）；32 条练习赛赛道首帧间距中位全部 555.5 raw。京都 2400 中心线在 7050 raw（7.931m），GlobalSim `lane_max=14100`（15.8625m）；`lane_m_inferred = lane_raw/10000` 是归一化道宽单位，乘 11.25 才是米。

### 7.2 初始闸位公式（本地 `track_model/engine/sim.py` / Gallop `CalcInitialLane`）

内侧起跑：

\[
\text{base}_i=\frac{i}{18}
\]

外侧起跑（`is_outer_place=True`）：

\[
\text{base}_i=L_{\max}-\frac{N-i}{18}
\]

其中 \(L_{\max}\) 为归一化最大道宽（`float_lane_max/10000`），\(N\) 为马数，`lane_raw = round(base_i*10000)`。另含 `lane_type=1/3/4` 的额外间距：
- type1 ExtraSpaceAfter9：非外侧且 \(i>8\) 加 \(1/30\)；外侧且 \(i<N-9\) 减 \(1/30\)；
- type3 ExtraSpaceAfter14：\(i>13\) 加 0.103333；
- type4 ExtraSpaceAfter8：非 half_gate 且 \(i>7\) 加 \(1/30\)。

P17 用 10301 外侧起跑验证：master `float_lane_max=23500`、`run_outside=1`、\(N=9\)，预测 `[18500,19056,19611,20167,20722,21278,21833,22389,22944]`，实测 `[18500,19055,19611,20166,20722,21277,21833,22388,22944]`，误差 0/-1 raw。

### 7.3 200m 滑动速度残差与官方单弯拆分（P10/P12）

速度残差：

\[
r_i=v_i-\operatorname{mean}_{|s_j-s_i|\le 100\text{m}}(v_j)
\]

弯内−边带差：\(\Delta v=\bar r_{\text{corner}}-\bar r_{\text{band}}\)。

P12 修正：1600m 冲刺台阶使 200m 滑动均值把台阶前段判负、后段判正；按官方 `corner_no` 拆开后（京都 2400）：

| corner | 里程 | 1798034355 均值（负马数） | 1798042889 均值（负马数） |
|---|---|---:|---:|
| 1 | 600–800m | -0.188（7/9） | +0.023（3/9） |
| 2 | 800–1000m | -0.009（5/9） | -0.005（4/9） |
| 3 | 1500–1750m | -0.553（8/9） | -0.650（9/9） |
| 4 | 1750–1997m | +0.182（2/9） | +0.415（1/9） |

两场全部 18 匹 `last_spurt_start_distance_m` = 1601.43–1602.80m；1600–1700/1700–1800 平均速度台阶：1798034355 20.41→22.73→25.25 m/s，1798042889 20.09→22.24→24.68 m/s。

### 7.4 within-horse OLS 模型（P12/P13/P14）

同一匹马内去均值（固定效应）后：

\[
\Delta v_{it}=\beta_1|\kappa_{it}|+\beta_2 \text{post\_spurt}_{it}
+\beta_3 \text{ramp}_{it}+\boldsymbol\gamma^T\mathbf z_{it}
+f(\text{dist}_{it})+\varepsilon_{it}
\]

- `post_spurt`：是否处于最后冲刺段；
- `ramp`：0–200m 冲刺斜坡项（事件/样条）；
- \(\mathbf z\)：速度/减益技能激活数；
- \(f\)：距离三次/五次多项式或 6 个相对 `last_spurt_start` 的 phase bins；
- P14 进一步只保留同距离+同地面至少 2 条赛道的组。

P13 全量 1000 场/8942 匹/810,738 样本：M1 仅 |k| = -75.86（27/32 赛道负）；M2 +post = -2.10；M3 +ramp = +35.25（2/32 负）；M4 +技能 = +29.15；M5 +距离三次 = +9.28。unique-only 592 场 19 赛道一致：-56.73→-2.74→+34.27→+27.52→+7.75。

P14 707 场/23 赛道/6319 匹/542,981 样本：M1 -69.60；M2 phase bins +36.43；M3 五次距离 +11.17；M4 技能 +10.32；8 个同距离组 M2 0/8 为负，M4 3/8 为负。

### 7.5 技能/体力对齐（P12）

按事件 `start_distance_m` 落入 C1=[600,1000)、C2=[1500,1997)：

| 回放 | 区间 | 事件 | 唯一技能 | speed/other/stamina_other/debuff | HP 首→末（均值） |
|---|---|---:|---:|---|---:|
| 1798034355 | C1 | 70 | 44 | 50/12/8/0 | 3031→2665（-366） |
| 1798034355 | C2 | 94 | 63 | 42/47/3/2 | 2086→1248（-838） |
| 1798042889 | C1 | 69 | 48 | 56/9/4/0 | 2803→2423（-380） |
| 1798042889 | C2 | 90 | 67 | 41/37/2/10 | 1870→1050（-820） |

C2 HP 消耗约为 C1 的 2.2–2.3 倍；C1 速度技能占多数但速度平移被配速/位置/属性/体力抵消，技能数量不单调决定单马残差符号。

### 7.6 官方弯道标签一致性（P15）

对比度：

\[
C=\frac{\overline{|\kappa|}_{\text{inside}}-\overline{|\kappa|}_{\text{outside}}}
{\overline{|\kappa|}_{\text{outside}}}
\]

137/137 条同时有几何和官方 `corners` 的赛道 inside>outside，对比度中位 22.24、最小 2.49（11612）；练习赛 32 条中 31 条有官方 corners 的赛道全部通过；13 条 variant 两候选曲线均保持正对比度。因此 P13/P14 的负 |k| 不稳定不是“官方弯道标签对不上曲率”。

### 7.7 lane 边界审计（P16/P17）

- P16：32 条练习赛赛道首帧间距中位均 555.5 raw；31 条普通赛道 `lane_raw` 最大 5974–6768 raw，`max/lane_max=0.421–0.541`（29 条有 GlobalSim JSON 的普通赛道 0 越界）。
- P17（10301）：GlobalSim `10301.json` 的 `lane_max=13500` 与 master `float_lane_max=23500` 不一致（119 条可对照中 118 条一致、仅此条不符）；master `run_outside=1` 外侧起跑，实测 `lane_raw` 9365..22944、极差 13579 raw（占 23500 的 57.8%），`beyond_master_lane_max=0`；外侧闸位公式预测误差 ≤1 raw。
- 11703/11709：GlobalSim 缺 JSON；master `float_lane_max=135000`（其余 12000–23500 的 10 倍），观测 min=0 / max=6083（11703，25 场）、0 / max=6235（11709，32 场），闸位 555.5 raw、内闸 0 起算（非外侧）。若 `/10=13500`，比值 0.451/0.462 落在普通区间，疑似 master 多写一个 0，待 Del Mar 资产复核。

## 8. 公式速查表

| 主题 | 核心算式 | 本次数值 |
|---|---|---|
| 速度积分 | \(\Delta s=\int v\,dt\) | 模拟器误差 -1.31..+0.55m；真实回放中位 0.016–0.025m |
| 三维曲率 | \(\kappa=\lVert r'\times r''\rVert/\lVert r'\rVert^3\) | 422 段；半径中位 129.2m |
| 挠率 | \(\tau=(r'\times r'')\cdot r'''/\lVert r'\times r''\rVert^2\) | 中位 0.001257 |
| Clothoid | \(\kappa=a+bs\) | R² 中位 0.482 |
| 速度-曲率 | \(a_{lat}=v^2\kappa\) | p90=3.48 m/s²；越界率 10.5% |
| 周期傅里叶 | \(x_n=\sum X_ke^{i2\pi kn/N}\) | K=32 RMSE 12.38m；不闭合 |
| 分位数样条 | \(\min_\beta\sum\rho_\tau(y-B\beta)+\lambda\lVert D^2\beta\rVert^2\) | q05/q95 RMSE 0.064/0.222 lane |
| BA 零均值规范 | \(\sum_h L_h(s)=0\) | 1.506m→0.346m |
| 初始闸位 | \(base_i=i/18\) 或 \(L_{\max}-(N-i)/18\) | 10301 外侧误差 ≤1 raw |
| 横向标定 | \(lane_m=lane_raw\times0.001125\) | 32/32 首帧间距 555.5 raw |
| 弯道对比度 | \((in-out)/out\) | 137/137 正，中位 22.24 |
| 边界审计 | `lane_raw` vs master `float_lane_max` | 10301 0 越界；11703/11709 待复核 |
