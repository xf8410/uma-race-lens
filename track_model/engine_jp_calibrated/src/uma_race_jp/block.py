"""封堵/跟车。对照 GlobalSim overtaking + retail_lane。
[验证] 日服1000包：梯形包络 + 按间距限速，身份一致 99.99%。"""
from .constants import BLOCK_ENVELOPE_SLOPE


_CACHE = {}
def _consts(params):
    c = _CACHE.get(id(params))
    if c is None:
        c = (params.num("Block.FrontBlockDistanceGap"),
             params.num("Block.FrontBlockLaneGap"),
             params.num("Block.FrontBlockMaxSpeedRateMin"),
             params.num("Block.FrontBlockMaxSpeedRateMax"))
        _CACHE[id(params)] = c
    return c


def front_blocker(params, horse, horses, candidates=None):
    """返回 (封堵马, 纵向间距m) 或 (None, None)：取包络内最近者。"""
    max_gap, lane_gap, _, _ = _consts(params)
    best, best_gap = None, None
    for other in (candidates if candidates is not None else horses):
        if other is horse or other.finished:
            continue
        gap = other.pos_m - horse.pos_m
        if gap <= 0 or gap >= max_gap:
            continue
        envelope = lane_gap * (1.0 - BLOCK_ENVELOPE_SLOPE * gap / max_gap)
        if abs(other.lane - horse.lane) <= envelope:
            if best_gap is None or gap < best_gap:
                best, best_gap = other, gap
    return best, best_gap


def speed_cap_ms(params, horse, blocker, gap_m):
    """封堵限速：前马速度 × 间距插值倍率（paramdefine Block 组）。"""
    max_gap, _, rate_min, rate_max = _consts(params)
    rate = rate_min + (rate_max - rate_min) * (gap_m / max_gap)
    return blocker.velocity * rate
