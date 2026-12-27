"""参数层：只从日服 race-paramdefine.json 读数值，缺键即报错，不静默回退。

对照 GlobalSim 的 Parameters::from_value：参数注入、逻辑零裸数值。
"""
import json
import os

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data")  # 同步入 lens 后复用 track_model/data（与 jp-sim data 逐字节相同）
DEFAULT_PARAMDEFINE = os.path.join(_DATA_DIR, "race-paramdefine.json")
DEFAULT_COURSES = os.path.join(_DATA_DIR, "courses.json")


class Params:
    """paramdefine 的只读视图。get('PositionKeep.PositionKeepCheckIntervalSec')"""

    def __init__(self, raw, source):
        self._raw = raw
        self.source = source
        self.version = raw.get("paramDefineVersion", "unknown")
        self._num_cache = {}
        # 提速: 加载时扁平化全部 dotted 路径, num/get 直绑 dict.__getitem__
        flat, nums = {}, {}
        def walk(node, prefix):
            if prefix:
                flat[prefix] = node
                if isinstance(node, (int, float)) and not isinstance(node, bool):
                    nums[prefix] = float(node)
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{prefix}.{k}" if prefix else str(k))
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{prefix}.{i}")
                    walk(v, f"{prefix}.Array.{i}")
        walk(raw, "")
        self._flat = flat
        self.get = flat.__getitem__
        self.num = nums.__getitem__

    @classmethod
    def load(cls, path=None):
        path = path or DEFAULT_PARAMDEFINE
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("data", doc)
        if "PositionKeep" not in raw:
            raise ValueError(f"paramdefine 结构不符: {path}")
        return cls(raw, path)

