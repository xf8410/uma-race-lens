# 合成 metadata 取回验证与 106 类切片推进（2026-12-22）

来源：`xf8410/uma-il2cpp-dump` `recovery719/artifacts/`，GitHub API 串行取回（blob raw），无 429。

## 取回与验证【实物】

| 文件 | 大小 | SHA-256 | 结论 |
|---|---|---|---|
| `uma719_global-metadata.dat` | 38,362,508 B | `27301d3f31d1db03d95b95e52629300c135f524a6e5a35b3fe3ab6edd7926e0e` | 与宣称 HEAD 精确吻合 |
| `libil2cpp_original_719.so.gz` → `libil2cpp.so` | 243,506,672 B | `e6ca38d10a89c425650537db9bbda252c24bd57c488277f5935e11e45f1c645b` | 与宣称精确吻合 |
| `workbench/uma_method_map.tsv.gz` → `uma_method_map.tsv` | 208,096 行 | `4b5d0f7ceb10be7d377d754776791d789028042a018fc8761f64121f58342e0a` | index/TypeName/MethodName |
| `patches/cpp2il_local_changes.patch` | 331,518 B | `337284611d419883e6e92b9f416c1ac90b1020435b98ae01c29bb45215ccc11f` | 补丁源码 diff |
| `workbench/tools/cpp2il_bin_linux-x64.tgz` | 9,282,359 B | `10eb9850487c0238418ea7010c93c7e952ec8bb6a4e7aaf8eabda04c68878dc7` | 补丁版构建产物 |

落盘：`il2cpp/artifacts-719/`（metadata、so、method_map、补丁、cpp2il-patched/、test-unc/）。
metadata 解析：magic `0xfab11baf`、v31、55,579 types / 342,270 methods / 265,728 fields / 99 images，umamusume.dll type 0–32,570。
注：`uma719_metadata_report.final.json` 内哈希为旧版 `71186d41…`，与本体 HEAD 不一致，以本体实测为准。

## method_map 填名【完成】

- skeleton `alt-test/method-map-skeleton.tsv` 342,270 行，umamusume.dll 208,095 槽（0–208,094）。
- 按 method_map index=槽位填名 208,095 行，产物 `artifacts-719/method-map-filled.tsv`。
- 校验：method_map[112728]=Gallop.CompressUtil.UnCompress 与 workbench README 一致。
- 注意：metadata 方法定义序与槽序不一致（前 208,095 中方法名不一致 156,870），填名以 method_map 槽位定义为准，禁止用 metadata 顺序对位。
- method_map 有 208,096 条（0–208,095），skeleton 少最后一槽，差 1 已核：208,095 为 Cpp2IL 注入的 `Cpp2ILInjected.Cpp2ILHelpers.NoteDecompilerIssue`，非原生方法，filled 丢弃正确、无错位，见 `method-map-diff1-check.md`。

## 106 类定向切片【关键修正】

- 106 类按 FQN 在合成 metadata 命中 0/106，按短名命中 8/106。
- 原因【实物】：StandaloneSimulator 命名空间在 metadata 内只有接口/Null/数据类（type 137–455 段），HorseAccelCalculator、PositionKeepStrategy*、SkillManagerSimulate 等实现类名在 metadata 与 method_map 中均不存在（字符串计数 0–1），185 名单源自 Unity 资产类型表，非 IL2CPP 类型名。实现本体在 Gallop 命名空间具名类中。
- 公式实现候选（method_map 索引区间）：Gallop.HorseRaceAIBase 104489–104613、Gallop.HorseRaceInfo 104644–104938、Gallop.HorseRaceInfoSimple 104990–105208、Gallop.HorseData 104351–104461、Gallop.RaceManager 113329–113559、Gallop.RaceUtil 114149–114394、StandaloneSimulator 接口/Null 528–1631。
- 解析结果落盘 `slice-targets-106.resolved.json`（含 candidates）。

## 流水线实测【通过】

补丁 Cpp2IL + 本地 .NET 10 运行时，单方法 UnCompress（index 112728）：
`CPP2IL_ONLY_ASSEMBLIES=umamusume CPP2IL_START_INDEX=112728 CPP2IL_COUNT=1`，
342,270 方法指针映射 OK，1/1 成功，产物 `artifacts-719/test-unc/umamusume.dll`（15M）。
每跑约 97 秒（模型创建+key function 占大头），批量切片须按方法索引区间一次跑完，禁止逐方法重跑。

## 下一步

1. 按 Gallop 实现类方法区间批量切片（HorseRaceAIBase/HorseRaceInfo/RaceManager/RaceUtil + Standalone 528–1631），一次运行多区间或整段 104351–105227。
2. csdecomp 反编译 DLL 读公式，对照引擎 STUB 逐项替换。
3. 106 名单口径修正：以 Gallop 实现类为准重登记，185 资产表名仅作别名对照。
