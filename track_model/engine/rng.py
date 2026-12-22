"""时间一致 CRN（common random numbers）子流派生。

旧实现：单个 random.Random(seed) 顺序消费全部抽取，给焦点马加一个技能会使
其后所有马的随机流整体错位，配对 Δ 混入纯 RNG 噪声（research/OPTIMIZATION-LOOP.md §3.1）。

新实现：每个随机量由 (seed, slot, stream, counter) 哈希派生，无状态、不顺序消费：
- slot    出场槽位（horses 列表下标；对手槽位在所有配对臂中须恒定）
- stream  随机量种类，如 "start_delay" / "skill_lot:<skill_id>" /
          "skill_random_point:<skill_id>:<detail>:<var>=<value>" / "section_random"
- counter 同一种类内的序号：逐帧类用 tick、赛段类用赛段号、冲刺规划用规划次数，
          一次性抽取用 0。键控到时间/事件而非消费顺序（时间一致）。

不变量：增删焦点马技能不改变任何其他 (slot, stream, counter) 的抽取；
同一技能的发动率抽签/触发点按 skill_id 键控，不按技能列表下标。
哈希用 blake2b（跨进程/平台确定，不用内置 hash()）。
"""
import hashlib

_SEP = "\x1f"


class SubstreamRng:
    """(seed, slot, stream, counter) -> [0,1) 的确定性派生。"""

    def __init__(self, seed):
        self.seed = seed

    def unit(self, slot, stream, counter=0):
        """返回 [0, 1) 均匀量。counter 可为 int/str/tuple。"""
        key = _SEP.join((str(self.seed), str(slot), str(stream), str(counter)))
        digest = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
        return int.from_bytes(digest, "big") / 18446744073709551616.0  # 2**64

    def random(self, slot, stream, counter=0):
        return self.unit(slot, stream, counter)

    def uniform(self, slot, stream, counter, a, b):
        return a + (b - a) * self.unit(slot, stream, counter)

    def randint(self, slot, stream, counter, a, b):
        """含两端整数（同 random.randint 语义）。"""
        return a + min(b - a, int(self.unit(slot, stream, counter) * (b - a + 1)))

    def choice_index(self, slot, stream, counter, n):
        return min(n - 1, int(self.unit(slot, stream, counter) * n))
