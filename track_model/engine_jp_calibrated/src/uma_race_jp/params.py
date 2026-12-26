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

    @classmethod
    def load(cls, path=None):
        path = path or DEFAULT_PARAMDEFINE
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("data", doc)
        if "PositionKeep" not in raw:
            raise ValueError(f"paramdefine 结构不符: {path}")
        return cls(raw, path)

    def get(self, dotted_key):
        node = self._raw
        for part in dotted_key.split("."):
            if part == "Array" and isinstance(node, list):
                continue  # JP paramdefine 数组为裸列表，兼容 Array 写法
            if isinstance(node, list) and part.isdigit():
                node = node[int(part)]
            elif isinstance(node, dict) and "Array" in node and part.isdigit():
                node = node["Array"][int(part)]
            elif isinstance(node, dict) and part in node:
                node = node[part]
            else:
                raise KeyError(f"paramdefine 缺键: {dotted_key}")
        return node

    def num(self, dotted_key):
        if dotted_key in self._num_cache:
            return self._num_cache[dotted_key]
        value = self.get(dotted_key)
        if not isinstance(value, (int, float)):
            raise TypeError(f"paramdefine 非数值: {dotted_key}={value!r}")
        result = float(value)
        self._num_cache[dotted_key] = result
        return result
