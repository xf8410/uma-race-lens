# 日服真实 `race_scenario` v5 二进制格式

本文件是当前真实回放格式的基准说明，对应解码器 `replay-1.3.1`。旧版 `SCHEMA.md` 与 `V5-UPDATE-20261226.md` 保留了探索过程；凡有冲突，以本文件和 `decoder.py` 为准。

## 1. 证据与版本边界

- 格式名称来自 719 客户端 `StandaloneSimulator.RaceSimulateData.Deserialize` 系列真实反编译与 metadata。
- 批量验证使用 `uma-race-data/jp-practice-1000-20261225`：日服客户端 742 / 2.51.1，1000 场真实练习赛，MANIFEST 1002/1002 项 SHA-256 通过。
- 1000 场均满足：消费字节数加合法尾部等于总长、帧时间单调、每马距离单调；技能事件没有不属于持有者的情况。
- 上传 `master.mdb` 只用于静态表和官方文本。尚未证明它与 719 或 742 是同一精确版本，不能把跨版本观察拼成“已恢复同一版服务器公式”。

原始请求中的 Base64 和 gzip 是编码/压缩层；本格式本身没有观察到 AES 等加密。不要把压缩误称为加密。

## 2. 总体布局

整数均为 little-endian；`f32` 为 IEEE-754 binary32。

```text
Header (32 bytes)
Frame block: frame_size × frame_num
s32 reserved
s32 result_block_length × horse_num
result block × horse_num (each is 39 + 5 × no_activate_count bytes)
s32 reserved
s32 event_count
For each event:
    u16 payload_length
    payload (15 + 4 × param_count bytes)
Remaining bytes, if any, are exposed as trailing data rather than discarded.
```

### 2.1 Header

| Offset | Type | Field | Meaning |
|---:|---|---|---|
| 0 | u32 | `header_length` | Observed 4 |
| 4 | u32 | `sim_version` | Observed 100000005 |
| 8 | f32 | `word2_f32_raw` (`distance_diff_max`) | Keep raw; do not confuse with course distance |
| 12 | u32 | `horse_num` | 9 in JP1000 |
| 16 | u32 | `frame_horse_record_size` | 12 bytes per horse per frame |
| 20 | u32 | `word5_raw` | Raw reserved value |
| 24 | u32 | `frame_count` | Number of frames |
| 28 | u32 | `frame_size` | `4 + 12 × horse_num` |

### 2.2 Frames

Each frame starts with `f32 time_sec`, followed by `horse_num` records of 12 bytes.

| Offset in horse record | Type | Decoded field | Conversion / enum |
|---:|---|---|---|
| 0 | f32 | `pos_m` | Metres |
| 4 | u16 | `lane_raw` | `lane = lane_raw / 10000` |
| 6 | u16 | `speed_raw` | `speed = speed_raw / 100` |
| 8 | u16 | `hp_raw` | Preserve raw value |
| 10 | s8 | `temptation_mode` | 0 Null, 1 PositionSashi, 2 PositionSenko, 3 PositionNige, 4 Boost |
| 11 | s8 | `blocked_by` | -1 none; 0–8 front horse index |

`blocked_by` is `BlockFrontHorseIndex` in the client. A change in frame position is not itself an official overtake event.

### 2.3 Per-horse result blocks

| Offset | Type | Field | Conversion / enum |
|---:|---|---|---|
| 0 | u32 | `rank0` | Zero-based displayed finishing order |
| 4 | f32 | `finish_time_display_sec` | Displayed finish time |
| 8 | f32 | `gap_to_ahead_display_sec` | Displayed gap to the horse ahead |
| 12 | f32 | `start_delay_time_sec` | Gate/start delay |
| 16 | u8 | `guts_order` | Client-computed order; not plain raw-stat sort |
| 17 | u8 | `wiz_order` | Client-computed order; not plain raw-stat sort |
| 18 | f32 | `last_spurt_start_distance_m` | Final-spurt start distance; sentinel values remain raw |
| 22 | u8 | `running_style` | Running-style value |
| 23 | s32 | `defeat_raw` / `defeat_type` | DefeatType enum and raw value |
| 27 | f32 | `finish_time_sim_sec` | Simulated finish time |
| 31 | f32 | `run_up_time_raw_sec` | Run-up time; its bits also have a deprecated raw alias |
| 35 | u32 | `no_activate_count` | N records follow |
| 39 + 5i | u32 | `skill_id` | Skill ID |
| 43 + 5i | u8 | `reason_byte_raw` / `reason` | 0 Condition, 1 Random, 2 RaceSpRule |

The result block length is `39 + 5N`, not a fixed-size record. `no_activate` records are attempt-level failure records: a skill can have such a record and also activate later. They must not be used directly as a final per-skill failure rate.

`guts_order` and `wiz_order` use client-side adjusted parameters/comparators. In JP1000, naïve descending raw-stat sorting matched only 3434/9000 and 2269/9000 records respectively; the comparator is still not fully recovered.

## 3. Event stream

### 3.1 Common payload

| Offset | Type | Field | Conversion |
|---:|---|---|---|
| 0 | f32 | `time_sec` | Event start time in seconds |
| 4 | u8 | `type_raw` | SimulateEventType |
| 5 | u8 | `param_count` | N |
| 6 | s32[N] | `params_raw` | Event-specific parameters |
| 6 + 4N | u8 | `activate_count` | Raw activation count |
| 7 + 4N | f32 | `start_distance_m` | Start distance |
| 11 + 4N | f32 | `finish_distance_m` | Finish distance |

For event types 4–10, 13 and 14, a second parameter is decoded as `finish_time_raw`, with `finish_time_sec = raw / 10000`. This is an event-specific parameter, **not** a common field after the parameter array.

Payload length is `15 + 4N` bytes; the two size bytes are outside the payload. On disk each record occupies `17 + 4N` bytes. For the common N values this gives:

| N | `payload_length` | Bytes on disk including u16 length |
|---:|---:|---:|
| 1 | 19 | 21 |
| 2 | 23 | 25 |
| 3 | 27 | 29 |
| 9 | 51 | 53 |

The old fixed tail offset 14 was valid only for N=2. It broke `BadStart` (N=1), `Performance` (N=3), and generic parsing. The tail must always be located from N.

### 3.2 SimulateEventType

| ID | Enum | JP1000 events | JP1000 races |
|---:|---|---:|---:|
| 0 | Score | 0 | 0 |
| 1 | ChallengeMatchPoint | 0 | 0 |
| 2 | NOUSE_2 | 0 | 0 |
| 3 | Skill | 409045 | 1000 |
| 4 | CompeteTop | 1241 | 567 |
| 5 | CompeteFight | 2380 | 722 |
| 6 | ReleaseConservePower | 8637 | 1000 |
| 7 | StaminaLimitBreakBuff | 3087 | 363 |
| 8 | CompeteBeforeSpurt | 31924 | 1000 |
| 9 | StaminaKeep | 2002 | 483 |
| 10 | SecureLead | 19713 | 998 |
| 11 | Performance | 263 | 10 |
| 12 | RunAtFullSpeed | 8028 | 999 |
| 13 | LastSpurt | 8942 | 1000 |
| 14 | Temptation | 815 | 570 |
| 15 | BadStart | 1548 | 812 |

The event enum is authoritative even when an ID is absent from a particular sample. Category 450 of the supplied master provides official explanatory text for IDs 4–10 and 12–15, not Performance.

### 3.3 Skill events (N=9)

The names below follow `RaceEventPlayer.GetSkillEventParam` and the enum definitions, then were checked against all 409045 real events.

| Param | Field | Meaning |
|---:|---|---|
| 0 | `runner_index` | 0–8 runner index |
| 1 | `skill_id` | Skill ID |
| 2 | `duration_raw` | `raw / 10000` seconds; -1 means continuing/persistent marker |
| 3 | `skill_detail_index` | Skill detail index |
| 4 | `target_flags` | Target bitmask; observed 1–511 for nine horses |
| 5 | `activate_type` | 0 Null, 1 OnlyShowSkillPlateAndEffect |
| 6 | `caller_skill_id` | Caller skill ID; real values include 910071 |
| 7 | `ability_value_status` | 0 Default, 1 NotValueMax, 2 ValueMax |
| 8 | `ability_time_status` | 0 Default, 1 NotValueMax, 2 ValueMax |

The decoder exposes `target_runner_indices_derived` by testing bits 0–8. The bitmask interpretation is strongly supported by its range, but bit-to-runner semantics remain marked as derived rather than an independently recovered server formula.

Do not swap params 5 and 6: param 5 only took 0/1 in JP1000, whereas param 6 carried real caller skill IDs.

### 3.4 Performance events (N=3)

`RaceEventPlayer.GetPerformanceEventParam` identifies:

1. horse index;
2. `performanceCount`;
3. `SimulateEventStatus`: 0 None, 1 ValueMaxFirst, 2 ValueMax.

JP1000 observed status counts None=61, ValueMax=192, ValueMaxFirst=10. Only ten races contain Performance, so broader mechanics should not be generalised from this sample.

Other non-skill events retain their raw second parameter as `u32_10_raw`; its meaning is event-specific and should not automatically be treated as SimulateEventStatus.

## 4. Batch validation totals

- Races: 1000; runners/results: 9000; course sets: 32.
- Frames: 152411; per-horse frame states: 1371699.
- Events: 497625; skill events: 409045.
- `no_activate` records: 226027 — Condition 192311, Random 33716, RaceSpRule 0.
- Skill IDs observed: 1821.
- All 1000 decoded scenario hashes are distinct.
- All 1000 packets consumed exactly their available scenario bytes under the current strict parser.

The aggregator is deliberately de-identifying: it emits packet names, course IDs, seeds, mechanism counters and derived statistics, but not viewer/trainer/session/account fields from the raw captures.
