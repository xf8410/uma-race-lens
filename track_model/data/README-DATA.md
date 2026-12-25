# 赛道数据（随仓打包）

克隆后在 `track_model/` 直接跑：

```bash
python3 simulate.py --demo
python3 simulate.py --demo --seed 7 --course-id 10611
```

## 包含

- `courses.json` 140 赛道几何；`course-official/` 官方坡度/赛段
- `race-paramdefine.json` 比赛参数；`race-courseparam.json`
- `master-cdn/` master 表导出（技能 2255、赛道集、比赛、卡、支援卡等）
- `master-cdn-extra/` 适性/干劲/技能等级等补表 + 优化器可习得性导出表
- `ura/`、`succession/` 因子与技能名表；`cdn-extra/` 回放样本（已剔除含 viewer_id 的 3 个文件）
- `vol-029-race-index.json` race 卷索引

## 未入仓（明示）

- `master-cdn.mdb`（46MB）与 `.lz4` 本体：所需表已导出 JSON，优化器自动回退
- CDN bundle 原包、fetch 脚本、含 viewer_id/sid/key 的文件：不放 key
- 旧版 `master/` 表：已被 `master-cdn/` 取代，不重复打包

## 文件清单（大小 B / SHA-256）

- `cdn-extra/an_pos_race10006_00_1600_00_0_0.json` 242150 `14e81348148090e52185987ae296d399212e6e9d83f81f1ada6586de6e11b1ac`
- `cdn-extra/ast_race_mob_capture.json` 3328 `1d7744bc363fe907115eb8c2065b2d03489be16f887cb6c740cf95688ee35065`
- `cdn-extra/ast_race_mob_capture_landscape.json` 3366 `9d47d5ff5205f90e5dc69c06cdf6166865be4c635d6d4d712153f0961d70e84b`
- `cdn-extra/ast_race_mob_table.json` 2259 `45718ebd14e710c951587b53e43988c5eb2d4d951708cfc70d079f26da0d4710`
- `cdn-extra/ast_weatherdata.json` 18651 `8e28f02e21bcd111abd13ff5d733fa08adea6dbd5d55c68ccf0e15a878203422`
- `cdn-extra/pfb_prm_race10101.json` 5136 `879de8ed60e75b4151d44c5622e94f1a0549f85d1fa7e7f16dcaf475056f3b71`
- `cdn-extra/pfb_prm_race10501.json` 5160 `6888a54c7254587da757724cd276d9dc7ceff66dc06a43f7928c18f08abfe42f`
- `cdn-extra/pfb_prm_race10802.json` 5526 `9f87ae25a4c26b738e35b009a86a9cf7df9bdc037b79f2ed2754e4402936cef1`
- `cdn-extra/pfb_prm_race11101.json` 5144 `d9fc19f5c466048b499f1e7c5ead4a1ab28afd7e89fe6269b6054660bb197a55`
- `cdn-extra/pfb_prm_race11709.json` 5888 `52a5763655c84cfa5c99b6dc9f79aa136533ca49c592041f70d5bc5b96c23a6f`
- `cdn-extra/summary.json` 8504 `225bd39619d6eb3ef76df4688f5a487e82cad4728dbd4abe667fc81d2cd126dd`
- `course-official/an_pos-index.json` 205981 `4543ea4646170a2636a43fbd52db4ed3f4f348916fceaba57f60da69d53b6a5f`
- `course-official/course-segments.json` 598402 `0408c961b58d261d0b26b870b199edab5199b544f0ef5f97a5699c57bd43928a`
- `course-official/reconcile.json` 5231 `ded2a21f07189482b6d8b81f34cfc009cdbe9874dabaf57bb2f2186fe1a9f8cf`
- `course-official/slope-table.json` 38812 `80f61e6aa09b96aed6c7b385d464b57c8cc8ebf874db897dc5723c6a50ce358d`
- `courses.json` 272731 `c94977b131f194c0391a3f5ae31aced53b709689cb507f9fd826dad4d5da22be`
- `master-cdn/available_skill_set.json` 171248 `f247ec5aeaa69ef859e84c1eb9398eb27aeb11b97434357f8895e377b7e3e830`
- `master-cdn/card_data.json` 79939 `6bf1213c34fc5a7397c634d58b5d29e24a73c9d935553aa49db99787887d9c28`
- `master-cdn/card_rarity_data.json` 512122 `7a0dbfc200065bb3c020fe4a97041e49cf44d64d24fbe6be06f0bcbb6a26184b`
- `master-cdn/race.json` 1544556 `4fd619d5c2e55a19e1551308588e2a0da282a1988ea7487b0097bbc2dbe853c3`
- `master-cdn/race_course_set.json` 50875 `aaa3146f64a0fdbaecc438e24d8b8980e6a19e909d5c7f92a3635b6c95ef7de0`
- `master-cdn/race_track.json` 4930 `cb544560099a767e07e8deef5427e711443f57dfd39e450b6b3b5fb5c9c7cb74`
- `master-cdn/single_mode_skill_need_point.json` 118657 `2d31e40ae7ef75e728e24c289619704ac8c6b4cc5c0a0a2d2a721e38f3680878`
- `master-cdn/skill_data.json` 6457903 `735ce15b981026056f26a9dde759abbecedd3bee6fb5b626efedb99f5e74099f`
- `master-cdn/skill_set.json` 5049056 `3fe038c5acf5f75ab14b0207b5ed8c11b1431a13e97b774a0c203d4fb4be7151`
- `master-cdn/skill_upgrade_condition.json` 240340 `6ee217412cdf5c5aeb5ac36cfc485414a293fd1172e852252de7d9f000a48989`
- `master-cdn/skill_upgrade_description.json` 63406 `e187038a6309d02f2dd4f19d76e70684e107ed9bb14d43f6e5fd8c92edbacd45`
- `master-cdn/support_card_data.json` 231021 `1239de3d845e097b75516fc50b596ba5a2db9293faa793d5b8df157ef0cac6b0`
- `master-cdn-extra/heroes_skill.json` 744 `a5fa3a17d3e046d717d34554c94ef59a66057a5569d4b11302b684c33ba5b594`
- `master-cdn-extra/race_condition.json` 14072 `92caa5b3d3be758acdbd4900b82d158cb8e04c2bc08bb1ba5bf65d75719f63a7`
- `master-cdn-extra/race_motivation_rate.json` 183 `935c256f1e4bf817afe4663d820e46f2da1532018888ad9121deb9e9908b7ab3`
- `master-cdn-extra/race_proper_distance_rate.json` 586 `a99456a0f1269c6f2e5aa41d2c0c940abe22e104c673847510cb70df163eab99`
- `master-cdn-extra/race_proper_ground_rate.json` 287 `fcddd02e925109cf0cd06c7962bf35dd4e49a11ceaafebf928b05c93f784a7c0`
- `master-cdn-extra/race_proper_runningstyle_rate.json` 287 `90ccffcf87eb5a1cf30e1127340df7fbb8c0d7229e89bba1929a11b60dda0cc9`
- `master-cdn-extra/single_mode_14_finals_gain_skill.json` 446 `c5eba6ce3298964c086a2f642274118df2541eccd289c51fc6f5edfe56c8e8d1`
- `master-cdn-extra/single_mode_hint_gain.json` 1147727 `20a693ead688d97319ea9e333785700adff72991083d48e67755443a2ef1ff94`
- `master-cdn-extra/skill_level_value.json` 26316 `0547004e916e7ec8d2f52197d0ee82e957d3eb10965d44693c06509f2d862532`
- `master-cdn-extra/skill_upgrade_speciality.json` 6343 `e6fb5cd17d4cb60cbe2e0bbdb8153b60fb4e6b6a0051a8d41e629db7b9b67a90`
- `master-cdn-extra/succession_factor.json` 529130 `0345de38fe4c1fe50b8b782f43301cab0a33e786ae37c71a62eb9aa977fb2dac`
- `master-cdn-extra/text_data_category_147.json` 211512 `6de70bea0ef74704a3566397820ad32bb7eb87d8055354738051634414b5eb2f`
- `master-cdn-extra/text_data_category_172.json` 409056 `6f59722bb2134aa2315cccfce6706342c40dcbb0746a8870db6e610d1e5b0830`
- `race-courseparam.json` 22634 `66ef60a8229a18aece600a631c95093308b3cc8bcf6ed5c3140d7f6b8c227c3d`
- `race-paramdefine.json` 57066 `f2a1bf8ca6f44e1db02f4cabf7be07f48d7f37a030d97314c3d61aee87169cc6`
- `succession/skill_upgrade_succession_skill.json` 324 `c25b12a6514cd71dcb34700a21ec263eb7d144075c3d729dd71730834faa28a2`
- `succession/succession_factor.json` 529130 `0345de38fe4c1fe50b8b782f43301cab0a33e786ae37c71a62eb9aa977fb2dac`
- `succession/succession_factor_effect.json` 738520 `7046761b408612a10782ced3dd215f68d4d60e36f2e3ea59b4bf8dc2da7a2883`
- `succession/succession_initial_factor.json` 959 `b75af30c1b717cf8338a57bc799f4a2cb2e30605e7f01d45e2bf3c7acdcee261`
- `succession/succession_relation.json` 162060 `4908370ae21e9d40188c9805818592bc1edf68ecc559ca05d0502ce56ac592ec`
- `succession/succession_relation_member.json` 429431 `c51c6cb9b5d5b08385519639f609a704a54aac249c08755ede51001fdcdb9843`
- `succession/succession_relation_rank.json` 201 `9c08be2879ff0a7124ba2d929f0aa1cc4ca57e661482dcee4185f3962cda663e`
- `ura/factor_ids.json` 70454 `1ba96d7e63bfc43cae00c32a2fbb174000620898f20ff339cb5f8364934b7939`
- `ura/skill_data.json` 380904 `224b56357e01fc4631e72eea5bbb9a80f0c7eaaa72d241282d279a9796a29137`
- `ura/talent_skill_sets.json` 246972 `2069d18debe0091371f8f80c5f11b62a4f301c6b7a6a8bdb95897071878de431`
- `vol-029-race-index.json` 1212141 `767dfab80ceed5d0e8800a5ac16326fd821e9e8af6d88d6e28dee7d103418821`
