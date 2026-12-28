"""取位(type8)/领先确保(type10)新方向候选守门测试（2026-12-27）。

口径：开关默认关；新公式 = 31-tick 网格 + SK 硬抑制（type8）+
far/near 分支概率 + type10 绝对距离连续门；old 公式为已证伪对照。
"""
import os
import sys
import unittest
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import compete_before_spurt as cbs
from uma_race_jp import experimental_conserve_solver as experiment
from uma_race_jp import secure_lead as sl
from uma_race_jp.constants import (COMPETE_BS_FAR_PROBABILITY,
                                  COMPETE_LEAD_CHECK_TICKS)
from uma_race_jp.horse import HorseState
from uma_race_jp.rng import Rng


def spec(style, name="0", oonige=False):
    return HorseSpec(name=name, style=style, speed=2300, stamina=1800,
                     power=1700, guts=1500, wisdom=1500, oonige=oonige)


def field(styles=(1, 2, 3, 4, 1, 2, 3, 4, 2), gap_m=3.0):
    horses = [HorseState(spec=spec(s, str(i)), index=i, gate=i + 1)
              for i, s in enumerate(styles)]
    for i, horse in enumerate(horses):
        horse.pos_m = 1000.0 - i * gap_m
        horse.hp = horse.hp_max = 1500.0
    return horses


class CompeteBeforeSpurtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()

    def test_far_thresholds_are_physical(self):
        horses = field()
        values = [cbs.far_from_top_threshold(self.params, horses[i])
                  for i in range(4)]
        self.assertEqual(values, [0.0, 2.5, 5.0, 10.0])

    def test_section_gate_blocks_outside_window(self):
        horses, events, rng = field(), [], Rng(3)
        for tick in range(200):
            for horse in horses:
                cbs.update(self.params, horse, horses, 2000.0, 10,
                           tick / 15.0, tick, rng, events, formula="new")
        self.assertEqual(events, [])

    def test_stamina_keep_hard_suppression(self):
        horses, events, rng = field(), [], Rng(3)
        for horse in horses:
            horse.stamina_keep_active = True
        for tick in range(300):
            for horse in horses:
                cbs.update(self.params, horse, horses, 2000.0, 12,
                           tick / 15.0, tick, rng, events, formula="new")
        self.assertEqual(events, [])
        self.assertTrue(all(h.compete_bs_sk_suppressed_checks > 0
                            for h in horses))

    def test_grid_spacing_and_probabilities(self):
        self.assertEqual(cbs.activation_probability(True, 0),
                         COMPETE_BS_FAR_PROBABILITY)
        self.assertEqual(cbs.activation_probability(False, 0), 0.0)
        self.assertGreater(cbs.activation_probability(False, 5),
                           cbs.activation_probability(False, 1))
        horses, events, rng = field(), [], Rng(3)
        for tick in range(400):
            for horse in horses:
                cbs.update(self.params, horse, horses, 2000.0, 12,
                           tick / 15.0, tick, rng, events, formula="new")
        self.assertGreater(len(events), 0)
        per_horse = defaultdict(list)
        for event in events:
            per_horse[event["horse"]].append(event["time_s"])
            self.assertFalse(event["stamina_keep_active"])
        for times in per_horse.values():
            for a, b in zip(times, times[1:]):
                # 发动后跳过一格：间隔至少两格（62 tick）
                self.assertGreaterEqual(
                    b - a, 2 * COMPETE_LEAD_CHECK_TICKS / 15.0 - 1e-9)


class SecureLeadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()

    def test_gate_probability_shape(self):
        self.assertEqual(sl.gate_probability(0.0), 0.65)
        self.assertEqual(sl.gate_probability(1.5), 0.65)
        self.assertLess(sl.gate_probability(2.0), sl.gate_probability(1.6))
        self.assertEqual(sl.gate_probability(3.0), 0.0)

    def test_chase_style_never_fires_and_sk_does_not_suppress(self):
        horses, events, rng = field(), [], Rng(3)
        for horse in horses:
            horse.stamina_keep_active = True  # SK 不抑制 type10
        for tick in range(400):
            for horse in horses:
                sl.update(self.params, horse, horses, 2000.0, 12,
                          tick / 15.0, tick, rng, events, formula="new")
        self.assertGreater(len(events), 0)
        fired_styles = {horses[e["horse"]].spec.style for e in events}
        self.assertNotIn(4, fired_styles)

    def test_absolute_distance_counts_front_opponent(self):
        # 先行马前方 6m 有差马（base=5）：r=1.2，旧式仅后方不触发。
        horses = field(styles=(3, 2), gap_m=6.0)
        found = sl.min_distance_ratio(self.params, horses[1], horses)
        self.assertAlmostEqual(found[0], 6.0 / 5.0)
        self.assertIsNone(sl.condition_met_old(
            self.params, horses[1], horses, 2000.0))


class SolverSwitchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.course = next(iter(load_courses().values()))

    def _specs(self):
        return [spec(1 + i % 4, str(i)) for i in range(9)]

    def test_default_is_current_candidate(self):
        # 现默认：SK+type8 新候选+type10定额候选默认开、formula=new
        # （2026-12-28全量消融合法，未定版）。
        res = experiment.simulate(self.params, self.course, self._specs(),
                                  seed=1)
        types = {e["type"] for e in res["events"]}
        self.assertIn("secure_lead", types)
        self.assertTrue(res["enable_compete_before_spurt"])
        self.assertTrue(res["enable_stamina_keep"])
        self.assertTrue(res["enable_secure_lead"])  # 候选默认开2026-12-28
        self.assertEqual(res["compete_before_spurt_formula"], "new")
        self.assertEqual(res["secure_lead_formula"], "new")
        for e in res["events"]:
            if e["type"] == "compete_before_spurt":
                self.assertEqual(e["formula"], "new")

    def test_new_formula_switchable(self):
        res = experiment.simulate(
            self.params, self.course, self._specs(), seed=1,
            compete_before_spurt_formula="new", enable_secure_lead=True)
        self.assertEqual(res["compete_before_spurt_formula"], "new")
        for e in res["events"]:
            if e["type"] in ("compete_before_spurt", "secure_lead"):
                self.assertEqual(e["formula"], "new")


if __name__ == "__main__":
    unittest.main()
