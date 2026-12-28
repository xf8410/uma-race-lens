"""SecureLead(type10) 2026-12-28 方向结构新候选守门测试。

口径：日服 1000 场首检拟合候选，非官方公式；2026-12-28 新口径默认开。
- 任一适用后追跑法对手在前方（不论距离）→ 条件恒成立，概率 p0≈0.625；
- 仅后方对手时按 T=1.55×base+3×coef-1.0m、宽0.3m 的 sigmoid 衰减；
- 全场无适用对手 → None（严格不触发）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params
from uma_race_jp import secure_lead as sl
from uma_race_jp.constants import (
    SECURE_LEAD_TRIGGER_P0, SECURE_LEAD_BEHIND_BASE_MULT,
    SECURE_LEAD_BEHIND_COEF_MULT, SECURE_LEAD_BEHIND_OFFSET_M)
from uma_race_jp.horse import HorseState
from uma_race_jp.rng import Rng


def spec(style, name="0", oonige=False):
    return HorseSpec(name=name, style=style, speed=2300, stamina=1800,
                     power=1700, guts=1500, wisdom=1500, oonige=oonige)


def two_horses(own_style, opp_style, gap_m):
    """own 在 pos=1000；gap_m>0 表示对手在后方，<0 表示对手在前方。"""
    own = HorseState(spec=spec(own_style, "own"), index=0, gate=1)
    opp = HorseState(spec=spec(opp_style, "opp"), index=1, gate=2)
    own.pos_m = 1000.0
    opp.pos_m = 1000.0 - gap_m
    for h in (own, opp):
        h.hp = h.hp_max = 1500.0
    return own, opp


class SecureLeadTriggerNewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()

    def test_ahead_opponent_any_distance_gives_platform_probability(self):
        for gap in (3.0, 10.0, 60.0, 500.0):
            own, opp = two_horses(2, 3, -gap)  # 差马在先行马前方
            found = sl.trigger_probability_new(
                self.params, own, [own, opp], 2000.0)
            self.assertIsNotNone(found)
            p, abs_gap, ratio, ahead, base, style = found
            self.assertTrue(ahead)
            self.assertAlmostEqual(p, SECURE_LEAD_TRIGGER_P0)
            self.assertAlmostEqual(abs_gap, gap)
            self.assertEqual(base, 5.0)
            self.assertEqual(style, 3)

    def test_soon_behind_has_high_probability_far_behind_low(self):
        own, near = two_horses(2, 3, 4.0)
        p_near = sl.trigger_probability_new(
            self.params, own, [own, near], 2400.0)[0]
        own2, far = two_horses(2, 3, 20.0)
        p_far = sl.trigger_probability_new(
            self.params, own2, [own2, far], 2400.0)[0]
        self.assertGreater(p_near, 0.55)
        self.assertLess(p_far, 0.02)
        self.assertGreater(p_near, p_far)

    def test_threshold_center_matches_fitted_formula(self):
        base = 5.0
        coef = 0.0003 * (2400.0 + 1000.0)
        threshold = (SECURE_LEAD_BEHIND_BASE_MULT * base
                     + SECURE_LEAD_BEHIND_COEF_MULT * coef
                     + SECURE_LEAD_BEHIND_OFFSET_M)
        own, opp = two_horses(2, 3, threshold)
        p = sl.trigger_probability_new(
            self.params, own, [own, opp], 2400.0)[0]
        self.assertAlmostEqual(p, SECURE_LEAD_TRIGGER_P0 * 0.5, places=5)

    def test_no_applicable_opponent_returns_none(self):
        own, opp = two_horses(4, 3, 2.0)  # 追马对后方先行马无表行
        self.assertIsNone(sl.trigger_probability_new(
            self.params, own, [own, opp], 2000.0))

    def test_integration_marks_ahead_fire(self):
        own, opp = two_horses(2, 3, -100.0)  # 前方 100m 的差马
        events, rng = [], Rng(11)
        # 推进到 section 11，在首次网格点冲概率；足够多次直到命中
        for tick in range(1200):
            sl.update(self.params, own, [own, opp], 2000.0, 11,
                      tick / 15.0, tick, rng, events, formula="new")
            if events:
                break
        self.assertTrue(events)
        ev = events[0]
        self.assertTrue(ev["opponent_ahead"])
        self.assertAlmostEqual(ev["probability"], SECURE_LEAD_TRIGGER_P0)
        self.assertEqual(ev["formula"], "new")


if __name__ == "__main__":
    unittest.main()