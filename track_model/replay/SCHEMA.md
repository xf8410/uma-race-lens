# race_scenario 回放解码 schema（离线样本实测）

> **2026-12-26 更正**：日服真实 v5 的当前基准是 [SCHEMA-REAL-V5.md](SCHEMA-REAL-V5.md)，机制统计见 `../analysis/jp1000/MECHANISMS-JP1000.md`。本文保留早期 story/tutorial 探索记录；其中真实 v5 的固定尾部 offset、未知枚举和旧技能参数说明已由 `replay-1.3.1` 取代，冲突时不要再引用本文旧结论。

生成：2026-12-22。样本：`data/cdn-extra/` 3 份预置剧情/教程赛成对样本
（serializedparam JSON + `*_scenario.bin`，后者为 JSON 内 `race_scenario`
字段 base64+gzip 解出，逐字节一致，解码器自测已核对）。
**证据等级 E4**：预置剧情/教程回放，只作格式样本，禁止当真实比赛真值
（`research/COLLECTION-PLAN-EXECUTABLE.md` §7.2）。本文所有语义标注分三档：
【事实】= 字节结构/数值关系在样本内可复核；【推断】= 量级与关系支持但
未证实；【未知】= 只保留原始值（`*_raw`），不编造语义。

解码器：`replay/decoder.py`（零依赖，Python 3 标准库）。
输出：`replay/output/*.decoded.json`。自测：`python3 replay/decoder.py --self-test`
与 `python3 replay/test_decoder.py`（8 个 unittest）。

| 样本 | scenario 大小 | SHA-256（前16） | 布局 | 帧 | 事件（技能） |
|---|---:|---|---|---:|---:|
| storycondition_001 | 30,138 | `e75181832ac3e939` | story | 164 | 54（50） |
| storycondition_002 | 29,706 | `5016f1136cb6024c` | story | 162 | 52（46） |
| tutorial_000 | 26,576 | `61ca31af997f3b75` | tutorial | 106 | 21（21） |

不是 MessagePack：两种布局均为小端定长记录 + 长度前缀事件记录的
自定义二进制【事实】（无 msgpack 类型标记，字段偏移固定且 consumed=size
精确对齐，tutorial 另有 4 字节零尾）。

---

## 1. story 布局（storycondition_001/002）

### 1.1 头部 36 字节（9×u32le，word2 按 f32 读）

| 偏移 | 样本值 | 语义 | 档 |
|---:|---|---|---|
| 0 | 4 | `word0_raw` | 未知 |
| 4 | 100000002 | `word1_raw`（版本类标识？） | 未知 |
| 8 | f32 72.261 / 62.154 | `word2_f32_raw` | 未知 |
| 12 | 14 | `horse_num`（与输入构成 14 马一致） | 事实 |
| 16 | 12 | `frame_horse_record_size` | 事实 |
| 20 | 31 | `result_record_size` | 事实 |
| 24 | 0 | `word6_raw` | 未知 |
| 28 | 164 / 162 | `frame_count` | 事实 |
| 32 | 172 | `frame_size` = 4 + 14×12 | 事实 |

文件结构【事实】：`36 + frame_count×172 + [u32 0] + 14×31 + 8 + 事件段`，
事件段头 `[u32 0][u32 count]`，其后 count 条长度前缀记录（§3），
consumed 恰等于文件大小，无残余字节。

### 1.2 帧（172 字节）：f32 帧时刻 + 14×12 字节马记录

> 2026-12-25 更正（replay-1.1.0）：旧版从偏移 40 起读帧，整体错位 4 字节，
> 把每匹马的 pos 配给了前一匹，并误判「末位马 pos 字段是帧时刻、其距离
> 不在文件内」。用 235 场国服真实回放核对，正确对齐下 Δpos/Δt 与速度的
> 误差中位数 0.025 m/s，旧对齐为 0.467 m/s。凡用旧版逐帧 pos 或帧时刻
> 得出的结论需重算。

帧头 f32 = 帧时刻（模拟秒）【事实】，首帧为 0。

马记录 12 字节：

| 偏移 | 类型 | 输出字段 | 语义与证据 |
|---:|---|---|---|
| 0 | f32 | `pos_m` | 沿赛道距离（米）【事实】：单调递增至 ~2586（2500 m 赛后继续跑出） |
| 4 | u16 | `lane_raw` / `lane_m_inferred`=raw/1000 | 横向位置【推断】：初始值按闸位 0,555,1111,…,7555 递增（约 0.555 m/闸），赛中连续变化，范围 0–~7600 |
| 6 | u16 | `speed_raw` / `speed_mps_inferred`=raw/100 | 速度【推断，强】：初值 300（3.00 m/s）逐帧加速至 ~1700–2360；用帧时刻差验证 Δpos/(v·Δt) 中位数 0.999 |
| 8 | u16 | `hp_raw` | 剩余 HP 类量【推断】：初值 2813–3117，单调消耗至 0 或低值；与输入 stamina 无简单比例，公式未知，不做换算 |
| 10 | u8 | `e_raw` | 【未知】：绝大多数 0，偶发 3 且连续数帧成段（如 001 马9 帧27–29、马8 帧42–44），形似焦躁状态，未证实 |
| 11 | i8 | `blocked_by_raw` | 【未知】：-1 或 0–13 的马序号，短暂出现，疑似封堵/目标马，未证实 |

帧时刻表【事实】：dt = 0.0666 s（起步段 16 帧）→ 1.0656 s
（=16×0.0666，中段）→ 0.0666 s（终点前约 123.6 s 起）→ 末尾
1.0656 / 0.4662（001）或 0.9324（002）。即关键帧采样，
不是等间隔逐 tick 数据；对齐引擎 15 tick/s 须在分析侧插值并声明。

### 1.3 结果记录（31 字节 ×14，记录序 = runner_index）

| 偏移 | 类型 | 输出字段 | 语义与证据 |
|---:|---|---|---|
| 0 | u32 | `rank0` | 0 起名次【事实】：0–13 排列，与显示用时排序一致 |
| 4 | f32 | `finish_time_display_sec` | 显示用时（秒）【事实】：001 胜者 148.947（2500 m 约 2:29，现实量级） |
| 8 | f32 | `gap_to_ahead_display_sec` | 与前一名显示用时差【事实】：逐项等于相邻名次用时差（胜者 0） |
| 12 | f32 | `c_f32_raw` | 【未知】：0–0.097 小量，与出闸首帧 pos 无明确对应 |
| 16 | u8 | `x_raw` | 【未知】：0–13 排列；与任一帧的 pos 名次序均不吻合，非检查点名次（已逐帧比对） |
| 17 | u8 | `y_raw` | 【未知】：同上 |
| 18 | f32 | `d_f32_raw` | 【未知】：多数马约 1668（≈2500×2/3），少数更大（至 1939）；冲刺开始距离为假设，未证实 |
| 22 | u8 | `running_style` | 跑法【事实】：与输入 `running_style` 逐马一致（1逃2先3差4追） |
| 23 | u32 | `q_raw` | 【未知】：胜者 1、第二 2，其余 5/6/9/10/12 等，非排列、非人气（已与输入 Popularity 比对） |
| 27 | f32 | `finish_time_sim_sec` | 模拟用时（秒）【事实】：与帧/事件时刻同一时间轴（胜者 124.462）；与显示用时关系 `display ≈ 1.18×sim + 2.0`（001 截距 2.082、002 截距 1.987，拟合残差 <1e-5；系数含义未证实） |

## 2. tutorial 布局（tutorial_000，旧格式）

头部 24 字节：`[4][20181122][f32 32.397][14][1854][12]`。
word1 为日期样值【事实】；1854 = 每马块大小【事实】；末位 12
`word5_raw`【未知】。结构：`24 + 14×1854 + 事件段`，事件段头只有
`[u32 count]`，记录同 §3，文件尾另有 4 字节零。

每马块 1854 字节（马序 = runner_index）：

| 段 | 大小 | 内容 |
|---|---:|---|
| 结果样头 | 23 | 与 story 结果记录去掉 rank0 与 finish_time_sim 后的字段同序：f32 显示用时、f32 与前一名差（胜者 -1，story 为 0）、f32 c、u8 x、u8 y、f32 d（多数约 1067≈1600×2/3）、u8 跑法、u32 q |
| 计数 | 8 | `[u32 107][u32 17]`：轨迹计数与记录大小【事实】；实际存储记录 106 条（计数 = 存储+1，原因未知） |
| 零字节 | 8 | 全零 |
| 轨迹记录 | 106×17 | 见下 |
| 尾部 | 13 | `footer_hex`：lane/speed/hp 样字段 + ff 00 ff + u32 `footer_u32_raw`【未知】 |

轨迹记录 17 字节：`[u16 lane][u16 speed][u16 hp][i8 byte6_raw≡-1]
[u8 e_raw（0，偶发 1）][i8 blocked_by_raw][f32 time_sec][f32 pos_m]`。
时刻显式存储且全马同表【事实】：dt 0.0333 s（起步 30 条）→
0.5328 s（1 条）→ 约 1.0323 s（中段，无终点加密段，末条 t=78.954、
pos 至 1632.5）。速度初值 1734（已在巡航速度，无 story 的加速段）。
解码器将马主序转置为帧主序输出，与 story 同构；名次由显示用时
派生（`rank0_derived`），模拟用时缺失标 null。

## 3. 事件段（两布局共用记录格式）

记录 = `[u16 payload_len][payload]`，按 time 升序【事实】。

| 偏移 | 类型 | 字段 | 语义与证据 |
|---:|---|---|---|
| 0 | f32 | `time_sec` | 模拟秒【事实】：与帧时刻同一时间轴；赛前技能为 0 |
| 4 | u8 | `type_raw` | 3=技能【事实】；4/5=非技能【未知】（见下） |
| 5 | u8 | `subtype_raw` | 参数个数【事实】：payload_len = 6 + 4×该值；技能为 5 或 6，非技能为 1 |
| 6 | u32 | `runner_index` | 【事实】 |
| 10 | u32 | `skill_id`（仅技能事件） | 【事实】：story 两样本全部 96 条技能事件的 skill_id 均在该马输入 `skill_array` 内（逐条核对）；tutorial 输入技能为空占位，其 21 条事件 skill_id 无从核对 |
| 14 | i32 | `duration_raw`（仅技能事件） | 取值集 {-1,0,29999,45000,50280,59999,75000,125000,187500}【事实】；/10000 秒为【推断】（得 3.0/4.5/6.0/7.5/12.5/18.75 等整值），-1 多见于 t=0 事件、0 为瞬时/绿技类，均未证实，输出 `duration_sec_inferred` 并保留 raw |
| 18 | u32 | `mid_raw`（仅技能事件） | 样本内恒 0【事实】，语义未知 |
| 22 | u32 | `flags_raw`（仅技能事件） | 多为 2 的幂（1…8192）及 0、3100【事实】，语义未知（目标/效果位掩码为猜测，不采用） |
| 26 | i32 | `extra_raw`（仅 6 参数技能事件） | 2026-07 起的国服回放（len=30）多出的尾部参数，绝大多数为 0，语义未知 |

非技能事件（len=10，无 skill_id/duration）：001 有 type4/1 两条
（t=8.525，马12/13）与 type5/1 两条（t=113.818，马8/9）；002 有
type4/1 两条、type5/1 四条。语义【未知】，只保留 type/subtype/
runner/time，不命名为焦躁/冲刺/位置意识等任何机制事件。

## 4. 输入侧（serializedparam）

`RaceSerializedParam` 字段【事实，见 cdn-extra REPORT §1】：
`race_instance_id / random_seed / race_track_variation_id / season /
weather / ground_condition / race_horse_num（样本为 0，未用）/
race_scenario / race_horse_data[14] / ignore_horse_number_array`。
每马含 card/Chara/Mob id、FrameOrder、skill_array{id,level}、五维、
跑法、适性、Motivation、Popularity 等，解码器原样保留在
`input.runners[].raw` 并抽出常用字段。**脱敏**：非零 `viewer_id`
一律置 null 并登记 `input.redactions`（tutorial 马13 有一例；
story 样本 viewer_id 全 0）。赛道 id/距离不在输入与 scenario 头部中
【事实】：2500 m / 1600 m 仅由 pos 终值与 d 字段量级推断；
instance_id→course_set 映射未证实（REPORT §1），解码器不填 course_id。

## 5. 输出 JSON 结构

```json
{
  "schema_version": "replay-1.1.0",
  "evidence_level": "E4",
  "source": {"name": "...", "scenario_size": 30138,
             "scenario_sha256": "...", "format": "story"},
  "header": { "...": "见 §1.1/§2，raw 字段保留" },
  "input":  { "race_instance_id": 701901, "random_seed": 1612100731,
              "runners": ["..."], "redactions": [] },
  "frames": [{"frame_index": 0, "time_sec": 0.0,
              "horses": [{"runner_index": 0, "pos_m": 0.0,
                          "speed_raw": 300, "speed_mps_inferred": 3.0,
                          "lane_raw": 0, "lane_m_inferred": 0.0,
                          "hp_raw": 2935, "e_raw": 0,
                          "blocked_by_raw": -1, "order_derived": 1}]}],
  "events": [{"event_index": 0, "time_sec": 0.0, "type_raw": 3,
              "subtype_raw": 5, "runner_index": 0, "skill_id": 200154,
              "duration_raw": -1, "duration_sec_inferred": null,
              "mid_raw": 0, "flags_raw": 0, "extra_raw": null,
              "payload_hex": "..."}],
  "results": [{"runner_index": 0, "rank0": 5,
               "finish_time_display_sec": 150.409,
               "gap_to_ahead_display_sec": 0.461,
               "finish_time_sim_sec": 125.701, "...": "raw 字段"}],
  "missing_fields": ["..."], "unknown_fields": ["..."],
  "validation": {"frame_count": 164, "event_count": 54,
                 "consumed_plus_trailing_equals_size": true, "...": "..."}
}
```

与采集 schema（COLLECTION-PLAN §5）的对应：`frames[].horses[]`
≈ §5.4（pos_m/speed/order 有，hp 只有 raw、lane 为推断换算，
target_speed/mode/phase/blocked/temptation 无确证字段）；
`events[]` ≈ §5.5（发动四元组中 time 有，pos/order 须按帧插值派生
并声明）；`results[]` ≈ §5.5（rank/用时/差距有，hp_left 无）；
`input.runners[]` ≈ §5.3（构成完整）。信封版本标识（客户端
versionName 等）样本内没有，真实采集时按 §5.2 补齐。

## 6. 与真实比赛包的接口差异清单（待 A1 实测逐项回填）

以下每项都是「预置样本已证实 / 真实比赛未知」的差异面，拿到第一份
真实 scenario 后逐项核对，不默认同构：

1. **布局版本**：story（帧主序 12 B/马）与 tutorial（马主序 17 B/马）
   已是两种布局；真实比赛（育成/PVP/房间赛）用哪种、头部 word1
   （100000002 vs 日期样值）与 word2 f32 如何变化，未知。解码器按
   word4/word5 分派，未知布局直接报错，不猜。
2. **头数**：样本恒 14 马。真实 18 马（或 9/12 马）时 frame_size
   是否仍 =4+horse_num×12、结果段是否仍 31 B/马，未知（解码器已
   参数化 horse_num，但未实测）。
3. **逐帧对齐**：已用国服真实回放（养成与大赛，5–20 匹）核对，全部马匹
   均有逐帧距离（见 §1.2 更正）；日服新版真实包的布局不同，尚未支持。
4. **关键帧时刻表**：dt 档位（0.0666/1.0656、终点加密）是否随
   距离/比赛类型变化，未知。
5. **构成来源**：预置样本构成在 serializedparam 内与 scenario 成对；
   真实比赛构成可能在同一响应其他字段、或不可得（对手构成）。
   scenario 本体不含五维/技能表（只有事件中的 skill_id）。
6. **赛道标识**：scenario 与 serializedparam 均无 course_id/距离；
   真实包须从比赛上下文另行登记（COLLECTION-PLAN §5.2），
   不能从 scenario 反推后冒充实测。
7. **事件全集**：样本只有 type3/5 技能与 type4/1、5/1 未知事件；
   真实比赛是否出现其他 type/subtype、len≠10/26 的 payload、
   duration/flags 新取值，未知。解码器保留 payload_hex 以便回溯。
8. **HP/内部量**：只有 hp_raw（无 hp_max、无目标速度/模式/阶段）。
   hp_raw 公式与单位未证实；是否足够校准 STUB S-03 须 A1 后评估，
   不足则按路线 B 定向补采（须用户单独授权）。
9. **时间双轴**：模拟秒（帧/事件/finish_sim）与显示秒
   （display/gap，约 1.18 倍+截距）并存；真实包截距/系数是否随
   距离变化，未知。引擎对账必须声明用哪条轴。
10. **脱敏面**：真实包/构成可能含 viewerId、训练员名等标识；
    解码器只脱敏输入侧 viewer_id，scenario 本体在样本内未见标识
    字段，真实包须全字段扫描后再入库（COLLECTION-PLAN §7.1）。
11. **取数方式**：本解码器只处理已落盘的 scenario 字节
    （.bin 或 serializedparam JSON 内的 base64+gzip 字段）；
    真实比赛如何被动取得该字节流属 A1 段，未在本任务范围。

## 7. 复现

```bash
cd ~/workspace/projects/uma-track-model
python3 replay/decoder.py --self-test
python3 replay/test_decoder.py
python3 replay/decoder.py data/cdn-extra/ast_race_serializedparam_storycondition_001.json \
    -o replay/output/ast_race_serializedparam_storycondition_001.decoded.json
# 或直接喂 .bin（可加 --input-json 做构成对账与脱敏）
python3 replay/decoder.py data/cdn-extra/ast_race_serializedparam_tutorial_000_scenario.bin
```
