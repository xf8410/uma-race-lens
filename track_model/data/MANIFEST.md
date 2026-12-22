# 赛道模型数据清单（data/MANIFEST.md）

生成：2026-12-22。口径：用户口径为「机制不变、版本不对齐可用」，故各数据版本不强行对齐，未知写未知。含 key 的 `race-manifest.json` 未复制进本目录，密钥未输出。

## 文件表（大小 B / 条数 / SHA-256 / 来源）

| 文件 | 大小 | 条数 | SHA-256 | 来源 |
|---|---:|---:|---|---|
| `courses.json` | 272,731 | 140 | `c94977b131f194c0391a3f5ae31aced53b709689cb507f9fd826dad4d5da22be` | GitHub xf8410/uma-saidao-shuju raw/utools_courses_20260911.json（blob SHA b3ba9348758bf7372ea28a2b7a325fb4df53d887）；源站 ウマ娘.攻略.tools fetched 2026-09-11 |
| `master-cdn.mdb` | 46,325,760 | - | `7366de2c2a3186a320d647f19cd50defd05d54c0583ff2faf26de94726e59b38` | 2026-12-22 官方 CDN Generic master.mdb.lz4 解压（manifest master 类 1 条，key=0 明文） |
| `master-cdn.mdb.lz4` | 15,578,998 | - | `0ffd8b85ee3dadb0fbeb3c89d0169a3c10cfbc49bb5145c425686d0186a52eba` | 同上原始 LZ4 帧，15,578,998 B 与 manifest size 一致 |
| `race-courseparam.json` | 22,634 | 2 | `66ef60a8229a18aece600a631c95093308b3cc8bcf6ed5c3140d7f6b8c227c3d` | uma-cdn-decrypt/samples/race-courseparam.json 原样复制（相机/监视器参数，非机制） |
| `race-paramdefine.json` | 57,066 | 119 顶层字段 | `f2a1bf8ca6f44e1db02f4cabf7be07f48d7f37a030d97314c3d61aee87169cc6` | uma-cdn-decrypt/samples/race-paramdefine.json 精简（仅 classId=114 MonoBehaviour data） |
| `vol-029-race-index.json` | 1,212,141 | 4948 | `767dfab80ceed5d0e8800a5ac16326fd821e9e8af6d88d6e28dee7d103418821` | uma-cdn-decrypt/samples/vol-029.json 原样复制（race 卷索引 4,948 条，2026-12-16 归档） |
| `master/available_skill_set.json` | 168,608 | 1916 | `272e318cc1635b1f6da327590505b01b25112a0210bb70ab26417d16903b8a1c` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/card_data.json` | 78,786 | 274 | `835c6abd610fbc4c869eb34009054f9520938ada7a79723e13e263d0f3a118cb` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/card_rarity_data.json` | 504,966 | 847 | `720c52b59a6c6d1e041fa0aad6fe3ecfcf16cd68e97c7775ec331cb5fafcd21a` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/race.json` | 1,540,238 | 2924 | `d9ee2866afd5f4f968a37ad07bf84a554937b3bd3303b3e2c60eb6055d4c6bc9` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/race_course_set.json` | 50,875 | 140 | `aaa3146f64a0fdbaecc438e24d8b8980e6a19e909d5c7f92a3635b6c95ef7de0` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/race_track.json` | 4,930 | 17 | `cb544560099a767e07e8deef5427e711443f57dfd39e450b6b3b5fb5c9c7cb74` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/single_mode_skill_need_point.json` | 116,991 | 1195 | `6a3672caf2469481b93ce0a043b6f127fe4395d6cfb8c0cdacd045dc34364b7a` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/skill_data.json` | 6,365,613 | 2223 | `340b0427d858e0ffd3073ea64dd096b40e9afb5e5642872d18c2cc9eb4002e6c` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/skill_set.json` | 4,785,529 | 6164 | `7e066acb2c8eb901e4ebe4c1ae5677d70c32340b802351e6c22f6a388b353543` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/skill_upgrade_condition.json` | 236,840 | 1897 | `2678e700d4d90a8d3e2f46b4ac73f1d03c0f57a823aedc260dd305f6c66441f6` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/skill_upgrade_description.json` | 62,328 | 636 | `7324412c33836f9c78fa4cfa2ea583ec19ded444e412023c60aa939f21fce5b9` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `master/support_card_data.json` | 228,584 | 566 | `832737dc5ef974c3f91b58f5aaa3b1a7edf678c1c8a4b910945793aa23d46355` | uma-masterdb-decoded/ 原样复制（旧 master 解码） |
| `ura/factor_ids.json` | 70,454 | 1716 | `1ba96d7e63bfc43cae00c32a2fbb174000620898f20ff339cb5f8364934b7939` | uma-ura-data/ 原样复制（用户 2026-12-22 上传） |
| `ura/skill_data.json` | 380,904 | 1484 | `224b56357e01fc4631e72eea5bbb9a80f0c7eaaa72d241282d279a9796a29137` | uma-ura-data/ 原样复制（用户 2026-12-22 上传） |
| `ura/talent_skill_sets.json` | 246,972 | 185 | `2069d18debe0091371f8f80c5f11b62a4f301c6b7a6a8bdb95897071878de431` | uma-ura-data/ 原样复制（用户 2026-12-22 上传） |
| `master-cdn/available_skill_set.json` | 171,248 | 1946 | `f247ec5aeaa69ef859e84c1eb9398eb27aeb11b97434357f8895e377b7e3e830` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/card_data.json` | 79,939 | 278 | `6bf1213c34fc5a7397c634d58b5d29e24a73c9d935553aa49db99787887d9c28` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/card_rarity_data.json` | 512,122 | 859 | `7a0dbfc200065bb3c020fe4a97041e49cf44d64d24fbe6be06f0bcbb6a26184b` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/race.json` | 1,544,556 | 2932 | `4fd619d5c2e55a19e1551308588e2a0da282a1988ea7487b0097bbc2dbe853c3` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/race_course_set.json` | 50,875 | 140 | `aaa3146f64a0fdbaecc438e24d8b8980e6a19e909d5c7f92a3635b6c95ef7de0` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/race_track.json` | 4,930 | 17 | `cb544560099a767e07e8deef5427e711443f57dfd39e450b6b3b5fb5c9c7cb74` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/single_mode_skill_need_point.json` | 118,657 | 1212 | `2d31e40ae7ef75e728e24c289619704ac8c6b4cc5c0a0a2d2a721e38f3680878` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/skill_data.json` | 6,457,903 | 2255 | `735ce15b981026056f26a9dde759abbecedd3bee6fb5b626efedb99f5e74099f` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/skill_set.json` | 5,049,056 | 6490 | `3fe038c5acf5f75ab14b0207b5ed8c11b1431a13e97b774a0c203d4fb4be7151` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/skill_upgrade_condition.json` | 240,340 | 1925 | `6ee217412cdf5c5aeb5ac36cfc485414a293fd1172e852252de7d9f000a48989` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/skill_upgrade_description.json` | 63,406 | 647 | `e187038a6309d02f2dd4f19d76e70684e107ed9bb14d43f6e5fd8c92edbacd45` | 自 data/master-cdn.mdb 导出 |
| `master-cdn/support_card_data.json` | 231,021 | 572 | `1239de3d845e097b75516fc50b596ba5a2db9293faa793d5b8df157ef0cac6b0` | 自 data/master-cdn.mdb 导出 |

## 版本口径与对账【事实】

- `courses.json`：140 赛道几何（segments/phases/basic/distance/venue/surface/rotation/bonus）。segments 非空 138/140，races 非空 104/140，keep_zone 全空（0/140）。源站抓取日 2026-09-11，游戏客户端版本未知。
- `race-paramdefine.json`：119 顶层字段，精简后标量数值 1,430（原报告称 1,432，差 2，推断为报告计数含对象外字段，未逐一复核）；`paramDefineVersion="20180828"`（资产自带串，非客户端版本）。CDN manifest 与 2026-12-16 归档一致（REPORT.md 实测）。
- `master/`（旧）：源 `master_19_hbvo.mdb`（45,785,088 B，SHA-256 `5025d7cf8a448d6edfdc54ece62e472e5d249c36c4373252a830a2619e82b47d`，639 表），服务器/客户端版本/提取日未知。skill_data 2,223、card_data 274、support_card_data 566、race_course_set 140。
- `master-cdn.mdb`（新，2026-12-22 CDN 直拉）：644 表，skill_data 2,255、card_data 278、support_card_data 572、race_course_set 140、race_track 17。比旧版多（技能 +32、卡 +4、支援卡 +6），推断为更新版本；客户端 versionName 未知。`race_course_set` 与 `race_track` 两表新旧 JSON 哈希完全相同（赛道集合未变）。
- `ura/`：用户称从游戏取得，服务器/版本未知，日文，候选日服未证实。skill_data 1,484 / factor_ids 1,716 / talent_skill_sets 185。
- 未全量下载 CDN（60 GiB）；仅按需拉 master 一件（vol044 口径，15.6 MB）。

## 719 静态信息【事实，只静态查看未运行】

| 对象 | 大小 B | SHA-256 / 说明 |
|---|---:|---|
| `uma-719/base719.apk` | 151,166,206 | `62c9206c6d02b624b9bbc0b4d8f9cfe62a54de2b7b066062c4db2b2f325d53ca`；4,868 条目，assets 4,103 / res 657 / dex×3 |
| config 分包 `jp.co.cygames.umamusume-719-config.arm64_v8a-86775890-1796361865_39_g4sj.apk` | 86,775,890 | `365755f62821a1dcc99a8bbed6230ed2eccae0b27f9ae579654e7079080f838d`；27 条目，lib/arm64-v8a 共 22 个 .so |
| `lib/arm64-v8a/libil2cpp.so`（config 内） | 243,506,672 | `e6ca38d10a89c425650537db9bbda252c24bd57c488277f5935e11e45f1c645b`（流式读出哈希，未落盘未运行） |
| base 分卷 `.zip`（31,601,390）+ `.z01` + `.z02`（各约 50 MB） | 合计约 151 MB | zip 内单条目 `jp.co.cygames.umamusume-719-151166206-1796361865.apk`，与 base719.apk 大小 151,166,206 对应（推断为同一 base 的分卷包，未拼接验证） |
| global-metadata.dat | — | base 内无明文此文件；`assets/bin/Data/Managed/` 下仅 3 个 dll-resources.dat。`assets/bin/Data/globalgamemanagers` 93,475,756 B（异常大，推断 metadata 内嵌/加密于此或哈希名资产中，未证实） |

719 身份口径：包名 `jp.co.cygames.umamusume`、719 含义与 versionName/versionCode 仍待用户确认（候选 2.33.5，未证实）。

## 缺什么

1. 逐帧比赛验证数据（真实比赛日志/回放帧）——无，模型无法校准。
2. 公式层：paramdefine 只有数值，公式如何用参数需 IL2CPP 定向还原（libil2cpp 已定位，metadata 明文缺失是阻塞点之一）。
3. courses keep_zone 全空、2 条无 segments；坡道/弯道半径等更细几何未在该源中确认。
4. 各数据客户端版本登记（courses/master/URA/719 均未知或候选），按用户口径暂不对齐。
5. skill 条件表达式语义（skill_data 内 condition 字段的完整解析规则）未随数据附带。

## 附录：master-cdn-extra/ 补导出（2026-12-22）

源：`data/master-cdn.mdb`（46,325,760 B，SHA-256 `7366de2c2a3186a320d647f19cd50defd05d54c0583ff2faf26de94726e59b38`，644 表）只读打开，逐表 `SELECT *` 按主键排序导出为 JSON 数组（UTF-8，`ensure_ascii=False`，与 `master-cdn/` 既有导出同格式）。此前未导出、本次补齐的实物表如下：

| 文件 | 大小 B | 行数 | SHA-256 | 源表 / 列 |
|---|---:|---:|---|---|
| `master-cdn-extra/race_proper_distance_rate.json` | 586 | 9 | `a99456a0f1269c6f2e5aa41d2c0c940abe22e104c673847510cb70df163eab99` | `race_proper_distance_rate`（id, proper_rate_speed, proper_rate_power） |
| `master-cdn-extra/race_proper_ground_rate.json` | 287 | 9 | `fcddd02e925109cf0cd06c7962bf35dd4e49a11ceaafebf928b05c93f784a7c0` | `race_proper_ground_rate`（id, proper_rate） |
| `master-cdn-extra/race_proper_runningstyle_rate.json` | 287 | 9 | `90ccffcf87eb5a1cf30e1127340df7fbb8c0d7229e89bba1929a11b60dda0cc9` | `race_proper_runningstyle_rate`（id, proper_rate） |
| `master-cdn-extra/race_motivation_rate.json` | 183 | 5 | `935c256f1e4bf817afe4663d820e46f2da1532018888ad9121deb9e9908b7ab3` | `race_motivation_rate`（id, motivation_rate） |
| `master-cdn-extra/race_condition.json` | 14,072 | 119 | `92caa5b3d3be758acdbd4900b82d158cb8e04c2bc08bb1ba5bf65d75719f63a7` | `race_condition`（id, area, season, weather, sub_weather, ground_type, ground, rate） |
| `master-cdn-extra/skill_level_value.json` | 26,316 | 331 | `0547004e916e7ec8d2f52197d0ee82e957d3eb10965d44693c06509f2d862532` | `skill_level_value`（id, ability_type, level, float_ability_value_coef） |
| `master-cdn-extra/succession_factor.json` | 529,130 | 2,679 | `0345de38fe4c1fe50b8b782f43301cab0a33e786ae37c71a62eb9aa977fb2dac` | `succession_factor`（factor_id, factor_group_id, rarity, grade, factor_type, effect_group_id, succession_search_hidden, start_date, end_date） |
| `master-cdn-extra/text_data_category_147.json` | 211,512 | 2,679 | `6de70bea0ef74704a3566397820ad32bb7eb87d8055354738051634414b5eb2f` | `text_data WHERE category=147`（因子名，id/category/index/text） |
| `master-cdn-extra/text_data_category_172.json` | 409,056 | 2,679 | `6f59722bb2134aa2315cccfce6706342c40dcbb0746a8870db6e610d1e5b0830` | `text_data WHERE category=172`（因子说明，id/category/index/text） |

对账【实测】：

- 9 个文件合计 1,191,429 B、8,519 行；导出后逐文件 JSON 回读与源表行逐条相等。
- `text_data` category 147/172 各 2,679 行，`index` 集合与 `succession_factor.factor_id` 集合完全相等（因子名/说明与因子表一一对应，无缺无多）。
- `master-cdn-extra/succession_factor.json` 与既有 `data/succession/succession_factor.json` 逐字节相同（同哈希），互为同源印证。
- 适性/干劲率原值示例（万分比口径为推断，表内仅整数）：距离适性 id 1–8 的 proper_rate_speed 1000→10500、proper_rate_power 4000→10000；场地适性 1000→10500；跑法适性 1000→11000；干劲 id 1–5 为 9600/9800/10000/10200/10400。
