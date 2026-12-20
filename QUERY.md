# 图文查询与技能分类

下面统计的是固定社区快照的 ID 并集，不是某一服的游戏技能总数，也不是 Wiki 页数。先按 README 获取基础表，再运行：

```sh
python3 catalog.py --fetch
python3 catalog.py --skill 100011
python3 ask.py --catalog --course 10602 --runners 9 --text シューティングスター
python3 ask.py --catalog --course 10602 --runners 9 --text 余裕綽々 --style 2
python3 -m unittest -v
```

`--catalog` 使用扩展目录。不加时仅查 uma-ps。日文名用 NFKC 精确匹配；同名要看 ID，例如 100011 固有、900011 继承固有。先核对再加 `--confirm 100011`。也可直接输入 ID。

安装 Pillow 后可用仓库外、浅底深字的单行日文技能名裁图（静态 PNG、JPEG、WebP，最大 8 MB、400 万像素）。只在本机读取，不上传。文字提示可省略；图片必须确认候选 ID。若无正确选项，不要确认。

```sh
python3 ask.py --catalog --course 10602 --runners 9 --crop ../private/name.png --font /system/fonts/NotoSansCJK-Regular.ttc --hint マイル
```

## 口径与边界

- [实验室明文快照](https://github.com/uma-shiyanshi/uma-data/tree/dc41a5bf1f0c50fa2652c2f58c5721fb2182b12b) 的 skill_data 有 2,099 个 ID，uma_skills 的 2,008 个 ID 都在其中。[umasim](https://github.com/mee1080/umasim/blob/38c8759a5d4a24f9485d6c36d15eb5edbf7b66bc/data/skill_data.txt) 有 2,194 个。与 uma-ps 按 ID 合并共 2,255，7 个无名，2,248 个有名。仅用名字校验，不用名字合并。
- 赛道端保守隔离 64 个 ID：49 个 minus，另 15 个 special 有负分、负组阶或使用本快照的负面图标。后者待核，不声称全部为紫技。不是按名字里有 × 或效果值为负来判断。此筛选是分析约定，不是继承规则。
- 2,184 个分类条目：固有 298、继承固有 276、进化 647、金 353、普通 529、剧本 53、特殊 28。○ 单圈 69、◎ 双圈 65 是子集。右回单圈为速度属性 +40，双圈 +60，不是移动速度。分类优先用 umasim，缺的 54 条用 uma-ps 的稀有度及效果，保留原始目标范围。
- `branches` 分支独立，umasim 的 `conditions` 外层或、内层且；`preConditions` 另外保留。分开看草泥、马场状态、赛场、方向、距离类型和跑法。无标签不表示一定适用。`duration` 是基础秒数，不是实战持续时间。特殊修正保留原码，不擅自相加。`targetSpeed` 目标速度、`currentSpeed` 当前速度、`speedWithDecel` 带衰减的当前速度和 `acceleration` 加速度分开；`heal` 为体力百分比，负值表示消耗。也记录视野、横移、起跑及被动属性等。参照 [效果定义](https://github.com/mee1080/umasim/blob/38c8759a5d4a24f9485d6c36d15eb5edbf7b66bc/race/src/commonMain/kotlin/io/github/mee1080/umasim/race/data2/SkillData.kt) 与 [回复换算](https://github.com/mee1080/umasim/blob/38c8759a5d4a24f9485d6c36d15eb5edbf7b66bc/race/src/commonMain/kotlin/io/github/mee1080/umasim/race/calc2/SkillChecker.kt#L604)。
- `effect_check` 对照分支顺序、效果类型、原值和时间，差异需复核，空列表不保证所有字段一致。例：910301 的 uma-ps 还包含针对其他目标的体力减少。`comparison` 单列实验室条件和时间原值。不同来源不拼成一个技能版本。目录不会扩大赛道推断范围：647 个进化技能仅提供资料，`catalog_only` 不算触发。`candidate` 仅是位置候选，`undetermined` 未定，`not_applicable` 为空区间。`activation_observed` 不提供实战证据。

## 离线复测

沿用 [基础实验](BENCHMARK.md) 的环境与字体，扩展目录去重后有 1,905 个名字，合成图无提示首选命中 1,880，前三命中 1,888。不是 ID 识别率或实图成绩。未使用私人样本。

```python
from pathlib import Path
import benchmark, catalog, lens, names
root = Path('local')
db = catalog.load(root, lens.load(root))
words = sorted({x['name'] for x in db.values() if x['name'] and not x['excluded']})
index = names.fit(words, names.ImageFont.truetype('/system/fonts/NotoSansCJK-Regular.ttc', 30))
font = names.ImageFont.truetype('/system/fonts/NotoSerifCJK-Regular.ttc', 25)
print(benchmark.score(index, ((s, names.render(s, font)) for s in words)))
```
