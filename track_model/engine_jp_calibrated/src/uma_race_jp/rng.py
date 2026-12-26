"""确定性随机：按 (马, 用途, 计数) 分流，种子可复现。
对照 GlobalSim retail_random 的 seeded runs。"""
import hashlib

from .constants import HASH_BYTES, HASH_SPACE

_HASH_BYTES = HASH_BYTES
_HASH_SPACE = HASH_SPACE


class Rng:
    def __init__(self, seed):
        self.seed = seed

    def random(self, horse_index, purpose, counter):
        key = f"{self.seed}:{horse_index}:{purpose}:{counter}".encode()
        digest = hashlib.sha256(key).digest()[:_HASH_BYTES]
        return int.from_bytes(digest, "big") / _HASH_SPACE

    def uniform(self, horse_index, purpose, counter, lo, hi):
        return lo + (hi - lo) * self.random(horse_index, purpose, counter)
