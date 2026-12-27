# 蒸馏数据（distill/）

口径（2026-12-27 用户定）：**跑局不在工作流里，工作流只跑蒸馏后的数据，不然全是垃圾。**

## 流水线

1. 云电脑本地跑局/消融（1000 局校准、合成蒙特卡洛都在本地）。
2. 逐场 rows、原始样本留本地/私有数据仓 `xf8410/uma-race-data`，**永不进公开仓**。
3. 本地用 `tools/distill/distill.py` 把聚合表蒸馏成 `distill/data/<批次>.json`：
   只留聚合指标（MAE/命中/精确率/召回/配对差等），剥离逐场字段，
   带口径头（机制版本、开关、样本口径、结论口径）与内容 sha256。
4. 蒸馏文件同步进本仓，工作流 `distill-check` 只做校验/汇总/发布检查，不跑比赛。

## 蒸馏格式 uma-distilled/1

```json
{
  "format": "uma-distilled/1",
  "meta": {"name": "批次名", "mechanism_version": "引擎提交",
           "switches": "开关口径", "sample_source": "样本口径",
           "note": "结论口径", "rows_included": false},
  "sample": {"n": 200, "stride": 5},
  "modes": {"组名": {"finish_mae_mean": 1.4323, "winner_match": 97, "...": "..."}},
  "sha256": "除本字段外全部内容的规范化哈希"
}
```

校验器拒绝：口径头缺失、逐场/原始字段、非数值指标、哈希不自洽。
