# Uma Race Lens · 赛马娘机制研究

用赛道位置、技能条件与来源证据解释比赛。不是育成模拟器。首版是离线规则分析和图片检索实验，尚未训练视觉语言模型，也没有实战胜率结论。

**先看 [图文查询与技能分类](QUERY.md)**：多份快照合并有 2,248 个具名 ID，隔离 64 个负面或待复核条目后分类 2,184 个。下文的 1,601 是基础表规模，不是游戏总量。分类不等于已验证发动。赛道检查先排除负面及待复核项，剩余 232 条有空比较数组。

## 快速复现

Python 3.10+；机制部分只用标准库。首次联网下载 5 份指定版本的公开资料，校验 SHA-256 后缓存在 local/，之后离线使用。若下载中断，可重新运行；若内容变化，单独审查版本，不覆盖旧证据。

```sh
python3 crosscheck.py --fetch
python3 -m unittest -v
python3 lens.py  # 原始双表审计
python3 check.py --find 'distance_type==2 &phase_laterhalf_random==0 &order_rate<=50'
python3 check.py --skill 200681 --course 10602 --runners 9
python3 check.py --skill 200561 --course 10602 --runners 9 --style 2
python3 evaluate.py --data local
```

请用 check.py 查询：它在双表比较之外检查第三份赛道资料，并拦截空比较项。`--style 1..5` 可对照固定 alpha123 参考模型加入马匹跑法；遗漏跑法时该条件仍未知，不给候选位置。lens.py 是底层双表工具，不能代替该检查。只解释部分整数 AND 表达式，不支持的分支、前置条件或有冲突的数据不做完整触发推断。`candidate_m` 为空列表表示无匹配区间；缺失或 null 表示未得出结论。`dynamic` 还需实际名次。条件满足也不等于必然发动。

## 英里支配者实例

[BWIKI 技能页](https://wiki.biligame.com/umamusume/マイルの支配者) 与两套技能表对照：200681 マイルの支配者（原值 2，Wiki 传说，速度 0.35）和前置 200682 積極策（原值 1，普通，速度 0.15）属于组 20068，触发式相同。保留 ID、名称、稀有度、效果和来源，不用条件当唯一键。这里是速度，不是加速度。

东京草地 1600 米 10602：英里类别、序盘后半随机位置，即 D/12 至 D/6，约 133.33–266.67 米，落在第一段直线（0–550 米）。按 [alpha123 的名次取整和随机区间实现](https://github.com/alpha123/uma-skill-tools/blob/8b3f5e27e939e77431679876403d3fb2f0709e2a/ActivationConditions.ts)，9 人前 5、12 人前 6。不是实测发动概率，也不据此断言某一跑法更强。

## 证据与差异 · 2026-12-20

- [uma-ps](https://github.com/xf8410/uma-ps/tree/4e02589a7480749a8f0bc911d87e94f736abe5f5/data)：121 条赛道、1601 条技能。与 [alpha123](https://github.com/alpha123/uma-skill-tools/tree/8b3f5e27e939e77431679876403d3fb2f0709e2a/data) 的 1963 条技能共享 1396 个 ID，稀有度无冲突。233 条技能至少有一个空比较数组，例如 100201 的 corner；不要当成无条件。1601 条里有 112 条在 10602 上通过无动态用户参数的基础区间检查；另外 54 条提供跑法后可检查位置，9 条只有跑法条件、没有位置窗口。这个数字是解析覆盖率，不是发动率、比赛验证数或准确率。见 [benchmark 说明](BENCHMARK.md)。
- [U-tools 2026-09-11 静态快照](https://github.com/uma-shiyanshi/uma-saidao-shuju/tree/e3f172b6b34057ddc6d1c926ab02d495d1310cae/raw) 实数 140 条赛道、317 个不同赛事 ID。[攻略站](https://ウマ娘.攻略.tools/race) 与其[镜像](https://github.com/uma-shiyanshi/uma-kouryaku-tools-mirror/tree/047bc8025456a092a2e708e05a95aba8ff53e88c) 不重复计票。镜像主分支 data/courses 只看到 3 个样例，未以其说明代替实数。
- 与 alpha123 共同 138 条：距离、地面、距离分类及坡道边界和方向一致，未验证坡度值。10613、11102 弯道有差异；11619、11707 存在 50 米、60 米助走区，原始坐标有偏移。uma-ps 与 alpha123 的 119 条交集中，50 条地面冲突，U-tools 均标泥地；保留分歧，不改原仓库。多表可能共享上游，不等于独立实测。
- [Ebot](https://ebot-uma.cn/) 和 [Umalator Global](https://alpha123.github.io/uma-tools/umalator-global/) 只确认入口；不同服务器与版本不能混用。[英文 Wiki](https://umamusu.wiki/Main_Page) 的 [Unique](https://umamusu.wiki/Module:Game/Supports/Data/Unique)、[Leveled](https://umamusu.wiki/Module:Game/Supports/Data/Leveled) 本次返回 403，尚未核实。天气、抽签、末脚、焦躁、封堵和省力机制均待独立验证。

## 可选图文检索实验

安装 Pillow，指定本机可用的日文字体。只接受裁剪好的浅底深色单行技能名。返回候选，需人工确认 ID 后再查机制。不要提交截图、个人信息、密钥或原始数据。

```sh
python3 -m pip install Pillow
python3 benchmark.py --font /system/fonts/NotoSansCJK-Regular.ttc --test-font /system/fonts/NotoSerifCJK-Regular.ttc
python3 names.py --font /system/fonts/NotoSansCJK-Regular.ttc --crop /path/to/name.png --hint マイル
```

本机 Pillow 13.0.0、FreeType 2.14.3，Sans 30 像素作模板、Serif 25 像素生成 1,149 个同词表测试名，无文字提示时首选命中 1,134、前三命中 1,136。旧记录中的前三命中 1,138 这次没有复现，原因待查。245 个名字对应多个技能 ID。实验只验证跨字体的**裁剪技能名检索**，没有 OCR 全页赛事文字、人数、赛段或比赛帧。真实图片测试尚需按服务器和游戏版本分组、留出人工标签；在获得授权和脱敏样本之前不做实图指标。
