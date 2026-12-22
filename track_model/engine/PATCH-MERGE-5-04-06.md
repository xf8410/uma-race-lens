# 第五批执行线：patches 04–06 合并 + 统一重录 + 打包推送（2026-12-22）

> 前置：patches01–03 已合并、paramdefine 白名单 119/119 放开
> （`engine/PATCH-MERGE-5.md`）。本批合并 04–06 后统一重录，
> 口径 `batch5-patches01-06-2026-12-22`；第四批基线
> （有效28/无效61/不能11 等）仅对照、不得混比。
> Δ/J/名次均为模型内相对量，非真实胜率。

## 1. 合并与冲突报告

- 改前备份：`engine/patches/backup-premerge5-04-06/`
  （`engine/*.py`+`tests/test_engine.py` 副本、`SHA256SUMS.pre.txt`、
  `SHA256SUMS.post.txt`、`SHA256SUMS.frozen-batch5.txt`）。
  改前哈希：course `618f41f9…`、params `0e60525b…`（白名单版）、
  sim `bd9f155a…`、skills `5ee80fc8…`、test_engine `d921d731…`。
- 顺序合并 04→05→06：先在 /tmp 副本验证，再应用主目录。
  - **引擎部分零冲突**：04 的 params 两 hunk 以 offset+5 应用
    （白名单版 params 已增行）；05/06 在 04 之后顺序 `--check` 全过。
  - **唯一冲突在 tests/test_engine.py 尾部**：04–06 的测试 hunk
    以「`test_compete_top_and_fight_params` 后接 `__main__`」为上下文，
    白名单批已在两者之间插入 `test_paramdefine_whitelist_open_63_keys`，
    故整包 `git apply` 在 test 文件失败。处理：引擎部分
    `git apply --exclude=tests/*`，测试新增行（04:128 行/05:26 行/06:64 行，
    纯新增、无删除）原样插入 `__main__` 之前。新增 8 个测试：
    random_zones_10m_and_all_corner、s24_subset_keys、
    force_in_move_and_fixed_lane、spurt_immediate_max_and_buffer、
    leader_never_pasedown、counterfactual_benefit_mode、
    extra_spurt_and_conserve_optin、vision_cone_and_target4。
- 合并后（冻结）哈希：course `3a6ebfa9…`、params `130746fd…`
  （含下条相对路径标签改动）、sim `f3cbfba4…`、skills `bdb12f62…`、
  test_engine `ab4b8996…`。全哈希见备份目录 frozen 文件与
  `BASELINE5-MANIFEST.json`。
- 合并内容（详见 `engine/STUB-CLEARANCE2.md`）：04 随机10m发动区
  （S-10）、S-24 子集4键清零、并道加成、type35 固定跑道、
  S-15 冲刺起点60m错位修正、S-02 领头豁免（默认开，
  `leader_pasedown_exempt=False` 可恢复旧口径；标杆更换语义仍未定案）；
  05 S-13 反事实 benefit（opt-in，默认 estimate 不变）；
  06 积蓄/全开 opt-in（默认关）、视野锥、target4 等。
  S-24 仍阻塞 5 键/33 项，未猜实现。
- 附带改动（推送前清理，轨迹不变）：param_source/skill_db_source
  标签改 basename、validation 输入路径改相对路径、穷举/验证/矩阵
  口径标签更新为 batch5。demo 东京芝1600 seed42 冠军先D 75.962s
  （合并前同 seed 77.391s，领头豁免为主导项，模型内量）。

## 2. 全量测试（合并后）

| 套件 | 结果 |
|---|---|
| `tests/test_engine.py` | **34/34 PASS**（含白名单+新增8；相对路径改动后复测仍全过） |
| `exhaustive/test_exhaustive.py` | 5/5 all tests passed |
| `exhaustive/matrix/test_matrix.py` | 4/4 all passed |
| `optimizer/test_optimizer.py` | 9/9 all optimizer tests passed |
| `replay/test_decoder.py` | Ran 8 tests OK |
| `simulate.py --demo --seed 42` | exit 0，冠军先D 75.962s |

## 3. 统一重录

见 `DELIVERY.md` 第五批章节与 `BASELINE5-MANIFEST.json`
（冻结哈希+各阶段墙钟）。穷举+验证必跑已完成登记；
矩阵/优化器耗时评估与后台登记同见 DELIVERY 第五批，
未完成前其旧结果（矩阵第四批口径、优化器 V2/V1）明确标注旧基线、不混比。

## 4. Gallop 实物修正（同批纳入，冲突以 Gallop 为准）

来源 `il2cpp/gallop-slice/`（FORMULAS-SKILL/STANDALONE/SPEED-POSITION，
合成 metadata 切片实读）。改前备份 `engine/patches/backup-gallop5/`。
此前已启动的穷举重录（旧冻结哈希）已中止作废，修正后重新冻结重录。

| 项 | 旧引擎（错） | Gallop 实物 | 修正 |
|---|---|---|---|
| 效果21 | target_speed | CurrentSpeed 当前速度（master 全负值） | `current_speed`，到期消失 |
| 效果22 | accel | CurrentSpeedWithNaturalDeceleration | `current_speed_natural`，正值到期并入自然衰减；智力增幅 [27,22]=目标+当前(自然减速) |
| 效果31 | current_speed 即时 | Accel 加速度 | `accel` |
| 封堵上限 | 前马vel×0.994 常数中点压 target | CalcMaxSpeedBlock：rate=0.988+(1.0-0.988)×clamp(gap/2,0,1)，cap=rate×前马当前速度 | 随 gap 线性（仍压 target，官方压当前速度上限为架构残余） |
| 减速度 | pasedown>hp>phase elif | CalcDeclPerSec：phase→PaseDown覆盖→hp≤0地板 max | 放缓+hp空 0.5→1.2 |
| 初始跑道 | (gate-1)×1.0m | CalcInitialLane：每闸 1/18 道宽 + ExtraSpaceAfter9/14/8 + 外侧镜像 | (gate-1)/18×11.25m 默认等距，cfg 可接入赛场类型 |

测试：引擎 34/34（含新增 Gallop 断言；force-in 对照 gate6→gate9，
因初始跑道变窄后 gate6 并道加成在加速段未显现）。demo seed42
冠军逃A 76.385s（Gallop 修正前先D 75.962s）。冻结哈希 sim
`e95ddbb7…`、skills `4dd4e15a…`、wizbuff `d38bffbc…`，
全量见 `engine/patches/backup-gallop5/SHA256SUMS.frozen-batch5-gallop.txt`
与 `BASELINE5-MANIFEST.json`。口径
`batch5-patches01-06+gallop-2026-12-22`。
