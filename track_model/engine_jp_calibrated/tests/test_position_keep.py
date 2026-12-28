"""位置保持纵向修正候选结构件测试（2026-12-28）。
SpeedUp/Overtake/pace_down锁存(continue与exit读法)/开关全关旧路径。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from uma_race_jp import Params, position_keep as pk
from uma_race_jp.horse import HorseSpec, HorseState

PARAMS = Params.load()
OFF = dict(speedup=False, overtake=False, latch_down=False,
           latch_up=False, latch_mode="exit")


class _Rng:
    def random(self, i, k, c):
        return 0.0  # 检定恒过


def mk(style, pos, idx=0, oonige=False):
    h = HorseState(spec=HorseSpec(name=str(idx), style=style, speed=1000,
                                  stamina=1000, power=1000, guts=1000,
                                  wisdom=1000, oonige=oonige),
                   index=idx, gate=idx)
    h.pos_m = pos
    return h


def test_speedup_marker_and_overtake():
    flags = dict(OFF, speedup=True, overtake=True)
    a, b, c = mk(1, 100, 0), mk(1, 97, 1), mk(2, 90, 2)
    pk.update(PARAMS, a, [a, b, c], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert a.pk_mode == "speed_up"
    pk.update(PARAMS, b, [a, b, c], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert b.pk_mode == "overtake"
    assert pk.target_speed_multiplier(PARAMS, a, 0) > 1.03
    assert pk.target_speed_multiplier(PARAMS, b, 0) > 1.04


def test_speedup_single_nige_end_distance():
    flags = dict(OFF, speedup=True)
    a, b = mk(1, 100, 0), mk(2, 90, 1)  # 后方10m < 单逃结束距12.5
    pk.update(PARAMS, a, [a, b], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert a.pk_mode == "speed_up"
    a2, b2 = mk(1, 100, 0), mk(2, 80, 1)  # 后方20m
    pk.update(PARAMS, a2, [a2, b2], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert a2.pk_mode == "none"


def test_flags_off_old_path():
    a, b = mk(1, 100, 0), mk(1, 97, 1)
    pk.update(PARAMS, a, [a, b], 5, 2400, 10.0, _Rng(), 1, flags=OFF)
    assert a.pk_mode == "none"
    pk.update(PARAMS, b, [a, b], 5, 2400, 10.0, _Rng(), 1, flags=OFF)
    assert b.pk_mode == "none"


def test_latch_down_exit():
    # 先马2400m带6.36-10.60，退出界 lo+0.5带宽=8.48
    flags = dict(OFF, latch_down=True, latch_mode="exit")
    m, s = mk(1, 100, 0), mk(2, 93, 1)
    s.pk_mode = "pace_down"
    pk.update(PARAMS, s, [m, s], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert s.pk_mode == "pace_down"  # gap7 带内但锁存保持
    s2 = mk(2, 91, 1)
    s2.pk_mode = "pace_down"
    pk.update(PARAMS, s2, [m, s2], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert s2.pk_mode == "none"  # gap9 越退出界


def test_latch_down_continue():
    flags = dict(OFF, latch_down=True, latch_mode="continue")
    m, s = mk(1, 100, 0), mk(2, 95, 1)
    pk.update(PARAMS, s, [m, s], 5, 2400, 10.0, _Rng(), 1, flags=flags)
    assert s.pk_mode == "pace_down" and s.pk_until_s == 6.0
    s.pos_m = 85
    s.pk_next_check_s = 0
    pk.update(PARAMS, s, [m, s], 5, 2400, 12.0, _Rng(), 2, flags=flags)
    assert s.pk_mode == "pace_down"  # 锁存期内不看间距
    s.pk_next_check_s = 0
    pk.update(PARAMS, s, [m, s], 6, 2400, 14.0, _Rng(), 3, flags=flags)
    assert s.pk_mode == "pace_up"  # section到期释放后重判


import unittest


class PositionKeepCandidateTest(unittest.TestCase):
    def test_speedup_marker_and_overtake(self):
        test_speedup_marker_and_overtake()

    def test_speedup_single_nige_end_distance(self):
        test_speedup_single_nige_end_distance()

    def test_flags_off_old_path(self):
        test_flags_off_old_path()

    def test_latch_down_exit(self):
        test_latch_down_exit()

    def test_latch_down_continue(self):
        test_latch_down_continue()


if __name__ == "__main__":
    unittest.main()
