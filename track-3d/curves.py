"""赛道中心线读取：优先原始 an_pos-curves.json.gz（12MB，未入仓），
否则用随仓的降采样 curves.json.gz。"""
import functools
import gzip
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
RAW = HERE.parent / "track_model" / "data" / "course-official" / "an_pos-curves.json.gz"
PACKED = HERE / "curves.json.gz"


@functools.lru_cache(maxsize=None)
def _load(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def load_points(name, step):
    """[[x, y, z]…]，原始曲线每 step 点取 1 并保留末点。随仓数据全部赛道
    只有 step=8；没有所需密度时退回 step=8。"""
    if not RAW.is_file():
        packed = _load(PACKED)
        return packed.get(f"step{step}", {}).get(name) or packed["step8"][name]
    c = _load(RAW)[name]
    n = len(c["x"])
    idx = list(range(0, n, step))
    if (n - 1) % step:
        idx.append(n - 1)
    return [[round(c["x"][i], 1), round(c["y"][i], 2), round(c["z"][i], 1)] for i in idx]
