"""日服赛道模拟器：按 GlobalSim 架构、吃日服 paramdefine/master 数据。"""
from .course import load_courses
from .horse import HorseSpec
from .params import Params
from .solver import simulate

__all__ = ["Params", "HorseSpec", "load_courses", "simulate", "simulate_fast"]


def __getattr__(name):
    # simulate_fast 懒加载：fast_solver 依赖 numba/numpy，纯 Python 环境
    # （无 numba）import 本包与用 simulate 不受影响；真用到 simulate_fast
    # 且 numba 缺失时保底回退实验求解器（同默认口径含贤さ/绿，
    # 只是慢），不让调用方因缺依赖直接崩。需要确认是否真走了快速路径
    # 时直接 import uma_race_jp.fast_solver，缺依赖会如实抛 ImportError。
    if name == "simulate_fast":
        try:
            from .fast_solver import simulate_fast
        except ImportError:
            from .experimental_conserve_solver import simulate as _exp
            return _exp
        return simulate_fast
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(__all__)
