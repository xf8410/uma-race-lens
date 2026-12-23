# 东京2400 AAA画质3D模拟 + CDN真实模型 + 碰撞体积（2026-12-23）

> 版权：程序化示意非游戏资产；CDN资产为Cygames游戏资源，仅同人非商用本地研究，
> 不得售卖/商用分发/公开再分发提取模型贴图。模型内模拟，非真实比赛。

## 产物
- `track-3d/sim-aaa-tokyo2400.html`（314KB，Three.js r160 CDN，手机浏览器开需联网加载库）
  - PBR草皮：canvas程序化albedo+normal+roughness、mowing stripes条纹、赛道带沿官方an_pos中心线
  - 真实光照：DirectionalLight软阴影(跟随领先)+Hemisphere+ACESFilmic色调映射
  - 天空：渐变shader dome+太阳、雾、云sprite、远景城市/树木
  - 看台观众：终直外侧14排阶梯看台(随弯道分段)+InstancedMesh观众色块+顶棚横幅
  - 镜头光晕：5个加色sprite链（无EffectComposer，手机性能）
  - 18匹低多边形马娘示意（身体+骑手躯干/头/耳/尾/腿动画，跑法着色，闸号）
  - 判定盒可视化：绿盒正常/红盒堵车，黄圈技能，侧栏名次速度，播放/倍速/跟随/拖动/双指缩放
  - 数据复用604采样(seed42)，高差夸张×3（写实向，旧版×20），道宽18m示意，曲线双变体_0未消歧
  - JS语法node --check过；未真机实测

## CDN真实模型能不能用（详见 CDN-REAL-MODELS.md / CDN-CHARA-MODELS.md）
- **赛道场景：有，但不在race类。** race类4948条全是相机/an_pos曲线/环境参数/光照探针/UI。
  真实看台/天空/草皮/树木/观众在 `_3d_cutt` 类 `3d/env/race/race10006/.../pfb_env_*`
  （prop/guest/tree/loop/9000组），race依赖表实证指向。本地无该类manifest，需先拉索引再按卷流式抽取。
- **马娘模型：有，且为18匹同屏设计。** `_3d_cutt`的`3d/chara` 39,613条，
  body bdy{ID}_{服装}/head chr/tail独立，官方单匹身体21,194 tris/120骨，整套约2.6MB，
  18匹约55–70万tris手机可跑。跑步动作`3d/motion/racemain`按体型通用齐全。
- 卡点不在解密（已解决）在组装：跨包prefab拼装、toon贴图多通道需简化shader、
  布料物理无glTF对应、ASTC贴图解码、Web体积压缩。下一步试点：拉_3d_cutt manifest→
  抽东京race10006 env+1匹马→UnityPy导出→glTF→与an_pos对齐验收。
- 本版AAA先用程序化示意顶上，真实模型提取是下一刀，未冒充游戏资产。

## 碰撞体积怎么算（详见 COLLISION-BLOCK.md）
- **没有3D物理碰撞体积**，二维点判定：纵向distanceGap(m)+横向laneGap(道宽)。
  1马身=2.5m实证，1马宽=1/18道宽≈0.625m推断，道宽11.25m推断。
- 前方封堵梯形：0<gap<2m且横向半宽≤(1-0.6*gap/2)*0.041667道宽；
  封堵减速cap=前马速×(0.988+0.006*gap)。
- 包围is_surrounded与堵死IsBlockAll（前+内+外三面）是两个不同真实判定。
- 3D判定盒按2.0m×0.94m画（等效），堵车变红；视觉模型胖瘦不参与判定。

## mega swarm分工
5线并行：CDN赛道模型盘点、AAA场景片段、看台/光晕/马片段、CDN马娘模型、碰撞机制。
