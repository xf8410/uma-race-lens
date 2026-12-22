# 构筑优化闭环（optimizer V3：稀缺加权 + 构筑审计）

`research/OPTIMIZATION-LOOP.md` 的可运行闭环：输入赛道（场地/距离）/跑法/属性/技能点预算，
三限制合法池过滤 → 可习得性来源分层（master-cdn.mdb 实物表：支援卡提示/种马因子/
卡自带 talent/进化/剧本直给，direct/group_lower/unknown）→ CRN 配对单技能边际收益 →
稀缺分级加权（通用/支援卡限定代理/种马因子/进化，权重为设计参数）+ 联合卡/剧本锁定硬约束 →
真引擎贪心（效率型用稀缺加权成本）+ 局部搜索 → 确认块帕累托候选 → 推荐构筑逐技能审计 →
holdout 全 confirm 点终审量化选择偏差（只报不选）→ 与矩阵推荐同协议对比。
Δ/J 为模型内相对量，非真实胜率。第五批引擎口径为 patches01-06 全合并+Gallop 修正（`batch5-patches01-06+gallop-2026-12-22`），但优化器第五批**未重录**：`OPTIMIZER-V3.md`/v3 JSON 尚未产出，现有 V2/V1 报告与结果均为旧引擎口径，仅对照、**不与第五批穷举/验证混比**（见 `../DELIVERY.md` 第五批章节）。

```bash
# 在 track_model/ 目录下运行
# 东京芝1600 差马
python3 optimizer/optimizer.py run --ground turf --distance-type mile --style sashi \
    --stats 2200,1700,1700,1300,1700 --budget 1500 \
    --out optimizer/results/tokyo-turf-mile-sashi-v3.json
# 中山泥1200 逃马
python3 optimizer/optimizer.py run --ground dirt --distance-type short --style nige \
    --out optimizer/results/dirt-short-nige-v3.json
# 可习得性模式：--learnability filter（默认，unknown来源不进候选）/ annotate
# 稀缺加权强度：--scarcity-weight 0.5（默认）
# 报告
python3 optimizer/optimizer.py report \
    optimizer/results/tokyo-turf-mile-sashi-v3.json \
    optimizer/results/dirt-short-nige-v3.json \
    --out optimizer/OPTIMIZER-V3.md
# 测试
python3 optimizer/test_optimizer.py
```

种子登记（V2 起沿用）：screen 3000-3019（20）/ confirm 3100-3129（30）/ holdout 3200-3249（50），
与矩阵 0-4、V1 的 2000-2209 不重叠。代码备份：V2 `optimizer/backup/optimizer-v2-cc83f172.py`、V1 `optimizer/backup/optimizer-v1-20085c3c.py`。
