# method_map 比 skeleton 多最后一槽（差 1）核对（2026-12-22 夜）

结论先行：**差 1 不是缺失的原生方法，而是 Cpp2IL 注入的辅助方法。skeleton 完整，
`method-map-filled.tsv` 丢弃该行的做法正确，不存在整体错位，无需补槽、无需重跑填名。**

## 核对对象（实物哈希）

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `artifacts-719/uma_method_map.tsv` | 11,909,320 B | `4b5d0f7ceb10be7d377d754776791d789028042a018fc8761f64121f58342e0a` |
| `artifacts-719/method-map-filled.tsv` | 24,087,750 B | `1af1d458e5d7304099f8fbe0b0404774c09510419a77c1a52d9ef2b44906b317` |
| `alt-test/method-map-skeleton.tsv` | 13,597,960 B | `62d780fbc89183adab9a4c41f57d1faeaded8eb2fb84bf3400ed192d44afc8f9` |
| `artifacts-719/uma719_global-metadata.dat` | 38,362,508 B | `27301d3f31d1db03d95b95e52629300c135f524a6e5a35b3fe3ab6edd7926e0e` |

## 行数与尾槽

- skeleton：表头 + 342,270 数据行，96 个有方法的程序集（metadata 99 个 image 中
  `UnityEngine.dll` / `UnityEngine.SpriteShapeModule.dll` / `System.Xml.Linq.dll`
  方法数为 0，故不在 skeleton 中）；各程序集槽号均从 0 连续无缺口。
- skeleton 中 `umamusume.dll`：208,095 槽（0–208,094），RVA 非空 202,430、空 5,665；
  尾槽 208,094 RVA `0x9eaf7fc`、invoker 29947。
- method_map：208,096 行，index 0–208,095 连续。尾部四行：

  | index | TypeName | MethodName |
  |---|---|---|
  | 208092 | `Gallop.ImageEffect.VortexParam` | `Lerp` |
  | 208093 | `Gallop.ImageEffect.VortexParam` | `.ctor` |
  | 208094 | `<PrivateImplementationDetails>` | `ComputeStringHash` |
  | 208095 | `Cpp2ILInjected.Cpp2ILHelpers` | `NoteDecompilerIssue` |

  最后一行是全表唯一属于 `Cpp2ILInjected.Cpp2ILHelpers` 的行。
- filled：表头 + 342,270 行，与 skeleton 逐格比较仅 `type_fqn` / `method_name`
  两列各改 208,095 格（即 umamusume 全部槽位），其余程序集未填名；
  filled 名字与 `method_map[slot]` 逐槽一致 208,095/208,095，尾槽为
  208,094 `<PrivateImplementationDetails>.ComputeStringHash`（RVA `0x9eaf7fc`）。

## metadata 方法序核对（合成 metadata 本体解析）

- 头部 v31、55,579 types / 342,270 methods / 99 images，与 skeleton 总槽数
  342,270 精确相等；逐 image 的 `sum(type.methodCount)` 与 skeleton 各程序集
  槽数逐一相等（3 个 0 方法 image 除外，见上）。
- `umamusume.dll` 为 image 0，type 0–32,570（32,571 个），方法合计 208,095，
  与 skeleton 槽数相等。最后一个 type（32570）即
  `<PrivateImplementationDetails>`，`methodStart=208094, methodCount=1`，
  其唯一方法就是尾槽 `ComputeStringHash`。
- metadata 内 `Cpp2ILInjected` / `Cpp2ILHelpers` / `NoteDecompilerIssue`
  三个字符串出现次数均为 0，类型表与方法表亦无此项；`libil2cpp.so` 中
  `NoteDecompilerIssue` 亦为 0。反之，工具侧
  `artifacts-719/cpp2il-patched/Cpp2IL.Core.dll` 内含这三个字符串（UTF-16），
  Cpp2IL 产物 `gallop-slice/manager/umamusume.dll` 内亦含之。
  即该方法是 Cpp2IL 输出 DLL 时注入的标记辅助方法（切片源码中
  `Cpp2ILHelpers.NoteDecompilerIssue(...)` 调用即其用途），被 method_map
  从产物 DLL 的 MethodDef 展平中一并收录，故比原生槽位多 1。
- 顺序口径（重要，防误修）：method_map 顺序 = metadata **类型序展平**
  （按 type 0–32,570 依次展开各 type 的 `methodStart..+methodCount`），
  与 method_map[0–208,094] 逐位完全一致（0 处不一致），集合（多重集）亦相等。
  但 metadata **methods 数组序**与 method_map 序不同：同位完全一致仅
  47,474/208,095，方法名同位一致仅 51,225/208,095（例：method_map[112655]=
  `Gallop.SkillEffectPool.CreatePool`，其在 methods 数组中位于 112652；
  112727/112728 `Compress`/`UnCompress` 与尾槽 208094 则两序恰好同位）。
  因此禁止用 methods 数组序对位填名——既有登记
  （`synthetic-metadata-fetch.md`）的口径正确，本次复核无误。

## 影响结论

1. **无缺失、无错位**：多出的 208,095 位于全部真实方法之后，删除它不移动
   0–208,094 任何一行；skeleton 尾槽与 method_map 最后一个真实方法同为
   `<PrivateImplementationDetails>.ComputeStringHash`，头尾与探针
   （112727/112728）均对齐。
2. **filled 产物有效**：208,095 行填名计数正确，不需要为差 1 重跑或补行；
   后续按 method_map index 切片时，208,095 不对应任何原生 RVA，
   不可作为切片目标（其余 index 不受影响）。
3. **边界**：本核对证明的是计数、集合、尾槽与顺序口径；filled 中
   `slot = method_map index` 的 RVA↔名字逐槽绑定沿用既有生成口径，
   本次未逐槽独立验证每个 RVA 的方法体归属——差 1 本身不引入新的错位风险，
   但也不构成对该绑定的新增背书。
4. `synthetic-metadata-fetch.md` 中「差 1 登记待核」可关闭，指向本报告。

未推仓，未改动任何数据文件（仅新增本报告并更新登记行）。
