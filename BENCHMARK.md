# 技能名检索复测 · 2026-12-21

在手机 CPU 上用 Pillow 13.0.0、FreeType 2.14.3、布局引擎 1 复测。先按 README 下载并校验快照，再运行：

```sh
python3 benchmark.py --font /system/fonts/NotoSansCJK-Regular.ttc --test-font /system/fonts/NotoSerifCJK-Regular.ttc
```

同一词表、不同字体，无文字提示。1,149 个名字中，首选命中 1,134，前三命中 1,136。此前 README 的 1,138 本次未复现，原因未确认。245 个名字对应不止一个技能 ID，不能按名字自动选 ID。分数不代表真实截图表现。

- 模板 30 px，SHA-256 `3e7e5afaac2c6d872592d76abedac03a51c6f0fc42d11e311ff2816a6c368afe`
- 测试 25 px，SHA-256 `5dec6bbce13a3bbf1487a022392c23e571abd0696a102f3715697420dd94b47a`

## 跑法条件覆盖

`python3 evaluate.py` 在东京 1600 米（10602）、9 人下为每条技能分别提供匹配的跑法。1,601 条记录里，112 条原本可判断区间；新增 54 条（46 条非空，8 条不适用），合计 166 条。另有 9 条只判断跑法，不生成位置。该实验不代表同一匹马同时满足这些条件，也不预测发动率。

`--style` 使用 [alpha123 的跑法枚举和匹配规则](https://github.com/alpha123/uma-skill-tools/blob/8b3f5e27e939e77431679876403d3fb2f0709e2a/HorseTypes.ts#L24-L26)：1 逃、2 先行、3 差、4 追、5 大逃。仅在这一参考模型里将 1 和 5 作为同族。以 200561 为例，先行时序盘后半候选区间是 [133.333, 266.667) 米（显示值取三位小数），另需满足名次门槛；差时为空；缺跑法时未知。随机窗口没有实际抽取。

## 本地人工标注

只使用获准的脱敏单行技能名裁图。按服务器和游戏版本分别建目录，留出的图片不用来调参。把图片和 JSONL 清单留在仓库外，清单每行示例：

```json
{"crop":"001.png","name":"マイルの支配者"}
```

```sh
python3 benchmark.py --font /system/fonts/NotoSansCJK-Regular.ttc --labels ../private/labels.jsonl
```

清单与图片路径按真实位置检查，图片须在清单目录内。重复灰度图、空清单或坏图会中止本次评测。只输出环境与汇总，不输出文件名、图片或标签。命中率分母为 total，词表外和空白样本均计入总数，优先记为词表外。不要上传私有样本。
