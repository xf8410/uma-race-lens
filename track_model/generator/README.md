# 马娘生成器（uma-track-model/generator）

Python 零依赖，按配置生成合法马 JSON。数据只读引用同级目录：
`../../uma-masterdb-decoded/`（card_data、skill_data、single_mode_skill_need_point）、
`../../uma-ura-data/`（skill_data 含 Cost/Grade、talent_skill_sets、factor_ids）。

## 自测与生成

```bash
cd ~/workspace/projects/uma-track-model/generator
python3 generator.py --self-test
python3 generator.py --out horses/example_horse.json --field9 horses/field9.json
python3 generator.py --config my.json          # 自定义配置，输出到 stdout
```

## 默认马（用户属性）

速度 2200 / 耐力 1700 / 力量 1700 / 根性 1300 / 智力 1700（区间 1600–1800 可配，越界报错）。
默认 `card_id=100101`（card_data 第一行，chara_id 1001，跑法 差し），可配。
适性距离/场地/跑法均为 S/A 可配（非 S/A 报错）。技能点预算默认 1500 可配，超预算报错退出码 1。

技能示例（均真实 ID、属该卡 talent_skill_sets）：固有 100101 ヴィクトリーショット！(0) +
金 200511 全身全霊(170)、201351 食いしん坊(180) + 普通 200732 食い下がり(160)、200612 外差し準備(180)，
合计 690。成本取 ura `Cost`，与 master `need_skill_point` 交叉校验不一致时报错；
仅 master 有的技能回退 need_point。同 group 金/普通冲突、重复技能、未知 card/skill/factor 均报错。

种马因子为占位：`factors.example_only=true`，白因子示例 2005103 末脚★★★（factor_ids 真实条目），非真实种马记录。

## 智力增幅建模（intelligence_bonus）

来源：用户图片 `workspace/user/files/1001114526_44_kk2y.jpg`《赛马娘5周年智力增幅系数一览》，
1600/1700/1800 三档已与用户转录逐项核对一致；全表（1300–2000）转录进
`generator.py` 的 `INTELLIGENCE_BONUS_TABLE`。智力系数：
1300:0.1、1400:0.2、1500:0.5、1600:0.8、1700:0.85、1800:0.9、1900:1.0、2000:1.01。

`intelligence_bonus` 不再是 null，也不可在配置中覆盖（传了报错），由智力与跑法查表生成：

```json
"intelligence_bonus": {
  "source": "user image .../1001114526_44_kk2y.jpg (赛马娘5周年智力增幅系数一览), ...",
  "intelligence": 1700, "table_tier": 1700, "coefficient": 0.85,
  "running_style": {"id": 3, "name": "差し"},
  "applies_to": "only 3 major skill categories (icons in image; category names unknown, not identified)",
  "phase_bonus_percent": {"early": 16.2, "middle": 15.3, "late": 19.6, "final": 20.4},
  "lookup_rule": "floor to highest 100-point table tier <= intelligence; ..."
}
```

四阶段 `early/middle/late/final` = 前期/中期/末期/最终阶段，增幅为百分比。
常用三档（前期/中期/末期/最终）：

| 智力(系数) | 逃げ | 先行(全段) | 差し | 追込 |
|---|---|---|---|---|
| 1600 (0.8) | 20.8/18.4/15.2/12.8 | 16.8 | 15.2/14.4/18.4/19.2 | 12.0/13.6/20.0/21.6 |
| 1700 (0.85) | 22.1/19.6/16.2/13.6 | 17.9 | 16.2/15.3/19.6/20.4 | 12.8/14.5/21.3/23.0 |
| 1800 (0.9) | 23.4/20.7/17.1/14.4 | 18.9 | 17.1/16.2/20.7/21.6 | 13.5/15.3/22.5/24.3 |

查表规则：图片只有每 100 点一档，档位之间（如智力 1670）向下取档（→1600 档）。
这是建模假设、图片未明示，已在输出 `lookup_rule` 与 `unknowns` 中标注，待实测/代码核对。
智力超出表范围（<1300 或 ≥2100）时系数与四阶段为 null 并在 `unknowns` 说明，不外推。

增幅仅适用于图片所示 3 大类技能（图标呈现）；图标对应的技能类别名称未知，
输出 `applies_to` 已标注 unknown，未臆测类别名，模拟器接入时勿默认对全部技能生效。

## 9 人测试场

`horses/field9.json`：逃2 先3 差2 追2，选原生跑法匹配的不同 card，属性确定性微扰（seed=42，
四维 ±30、智力 1600–1800 内随机），技能共用示例集。

## 未知项

- 智力增幅适用的 3 大类技能图标类别名称未知（图片仅图标）；档位之间向下取档为假设，待验证。见上节。
- 技能点预算 1500 为可配默认值，非游戏实测育成点数；按实际育成改 `skill_point_budget`。
- field9 技能为共享示例集，未按各跑法优化；适性同为默认 S/A 模板。
