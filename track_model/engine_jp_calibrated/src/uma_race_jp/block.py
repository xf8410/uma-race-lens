"""封堵/跟车。对照 GlobalSim overtaking + retail_lane。
[验证] 日服1000包：梯形包络 + 按间距限速，身份一致 99.99%。"""
from .constants import BLOCK_ENVELOPE_SLOPE


def front_blocker(params, horse, horses):
    """返回 (封堵马, 纵向间距m) 或 (None, None)：取包络内最近者。"""
    max_gap = params.num("Block.FrontBlockDistanceGap")
    lane_gap = params.num("Block.FrontBlockLaneGap")
    best, best_gap = None, None
    for other in horses:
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
    max_gap = params.num("Block.FrontBlockDistanceGap")
    rate_min = params.num("Block.FrontBlockMaxSpeedRateMin")
    rate_max = params.num("Block.FrontBlockMaxSpeedRateMax")
    rate = rate_min + (rate_max - rate_min) * (gap_m / max_gap)
    return blocker.velocity * rate
