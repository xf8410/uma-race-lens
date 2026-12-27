"""StaminaKeep 两段式候选 + 取位 type8 抑制的单元测试（候选未定版）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import compete_before_spurt as cbs
from uma_race_jp import experimental_conserve_solver as experiment
from uma_race_jp import physics, stamina_keep as sk
from uma_race_jp.horse import HorseState


class FixedRng:
    def __init__(self, value=0.0):
        self.value = value

    def random(self, horse_index, purpose, counter):
        return self.value

    def uniform(self, horse_index, purpose, counter, lo, hi):
        return (lo + hi) / 2.0


def spec(wisdom=1200, stamina=900, style=2):
    return HorseSpec(name="0", style=style, speed=1600, stamina=stamina,
                     power=1300, guts=900, wisdom=wisdom)


class StaminaKeepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()
        cls.distance = 3200.0
        cls.base_ms = physics.base_speed(cls.params, cls.distance)

    def horse_at(self, pos_m, hp, wisdom=1200):
        horse = HorseState(spec=spec(wisdom=wisdom), index=0, gate=1)
        horse.pos_m = pos_m
        horse.hp = horse.hp_max = hp
        horse.freeze_stats()
        return horse

    def update(self, horse, section=11, tick=100, rng=None, coef=1.09):
        events = []
        sk.update(self.params, horse, self.distance, self.base_ms, section,
                  tick / 15.0, tick, rng or FixedRng(0.0), events, coef)
        return events

    def test_need_ratio_falls_as_hp_falls(self):
        pos = self.distance * 10 / 24
        rich = self.horse_at(pos, 4000.0)
        poor = self.horse_at(pos, 1000.0)
        self.assertGreater(
            sk.need_ratio(self.params, rich, self.distance, self.base_ms),
            sk.need_ratio(self.params, poor, self.distance, self.base_ms))
        self.assertGreater(
            sk.need_hp(self.params, rich, self.distance, self.base_ms), 0.0)

    def test_low_hp_activates_high_hp_does_not(self):
        pos = self.distance * 10 / 24
        poor = self.horse_at(pos, 500.0)
        events = self.update(poor)
        self.assertTrue(poor.stamina_keep_active)
        self.assertEqual(poor.stamina_keep_count, 1)
        self.assertEqual(events[0]["type"], "stamina_keep")
        rich = self.horse_at(pos, 6000.0)
        self.assertEqual(self.update(rich), [])
        self.assertFalse(rich.stamina_keep_active)

    def test_check_grid_is_entry_plus_31_ticks(self):
        pos = self.distance * 10 / 24
        rich = self.horse_at(pos, 6000.0)
        self.update(rich, tick=100)
        self.assertEqual(rich.stamina_keep_next_check_tick, 131)
        self.assertEqual(rich.stamina_keep_check_count, 1)
        # 格点之间不检查
        self.update(rich, tick=115)
        self.assertEqual(rich.stamina_keep_check_count, 1)
        self.update(rich, tick=131)
        self.assertEqual(rich.stamina_keep_check_count, 2)
        self.assertEqual(rich.stamina_keep_next_check_tick, 162)

    def test_no_check_outside_sections_11_to_15(self):
        poor = self.horse_at(self.distance * 9 / 24, 100.0)
        self.assertEqual(self.update(poor, section=10), [])
        self.assertFalse(poor.stamina_keep_active)
        late = self.horse_at(self.distance * 16 / 24, 100.0)
        self.assertEqual(self.update(late, section=16), [])
        self.assertFalse(late.stamina_keep_active)

    def test_notice_probability_segments(self):
        self.assertEqual(sk.notice_probability(self.horse_at(0, 1, 200)), 0.67)
        self.assertEqual(sk.notice_probability(self.horse_at(0, 1, 1200)), 0.99)
        # 低智力掷骰 0.8 >= 0.67 不启动
        pos = self.distance * 10 / 24
        low = self.horse_at(pos, 100.0, wisdom=200)
        self.assertEqual(self.update(low, rng=FixedRng(0.8)), [])
        self.assertFalse(low.stamina_keep_active)

    def test_heal_ends_and_rechecks_same_tick(self):
        pos = self.distance * 10 / 24
        horse = self.horse_at(pos, 100.0)
        self.update(horse, tick=100)
        self.assertTrue(horse.stamina_keep_active)
        horse.fired_heal_count += 1
        events = self.update(horse, tick=140)
        kinds = [e["type"] for e in events]
        self.assertIn("stamina_keep_end", kinds)
        # hp 仍低，同 tick 重检再次启动
        self.assertIn("stamina_keep", kinds)
        self.assertEqual(horse.stamina_keep_count, 2)

    def test_type8_active_defers_sk(self):
        pos = self.distance * 10 / 24
        horse = self.horse_at(pos, 100.0)
        horse.compete_bs_active = True
        self.assertEqual(self.update(horse, tick=100), [])
        self.assertFalse(horse.stamina_keep_active)
        horse.compete_bs_active = False
        self.update(horse, tick=131)
        self.assertTrue(horse.stamina_keep_active)

    def test_sk_suppresses_type8_start(self):
        horses = []
        for i in range(9):
            h = HorseState(spec=spec(style=1 + i % 4), index=i, gate=i + 1)
            h.pos_m = self.distance * 10 / 24 + i
            h.hp = h.hp_max = 3000.0
            h.freeze_stats()
            horses.append(h)
        horse = horses[0]
        events = []
        cbs.update(self.params, horse, horses, self.distance, 11, 50.0,
                   750, FixedRng(0.0), events, suppressed=True)
        self.assertEqual(horse.compete_bs_count, 0)
        self.assertEqual(events, [])
        # 未抑制且掷骰 0 时新候选启动（对照）
        horse.compete_bs_next_check_s = 0.0
        horse.compete_bs_next_check_tick = -1
        cbs.update(self.params, horse, horses, self.distance, 11, 50.0,
                   750, FixedRng(0.0), events, suppressed=False)
        self.assertEqual(horse.compete_bs_count, 1)

    def test_solver_candidate_defaults_on_and_sk_alone_is_neutral(self):
        course = max(self.courses.values(), key=lambda c: c.distance_m)
        specs = [HorseSpec(name=str(i), style=1 + i % 4, speed=1600,
                           stamina=700, power=1300, guts=900, wisdom=1200)
                 for i in range(9)]
        common = dict(seed=3, enable_conserve_power=True,
                      enable_stamina_limit=True, enable_slope=True)
        base = experiment.simulate(
            self.params, course, specs, enable_stamina_keep=False,
            enable_compete_before_spurt=False, **common)
        default = experiment.simulate(self.params, course, specs, **common)
        self.assertTrue(default["enable_stamina_keep"])
        self.assertTrue(default["enable_compete_before_spurt"])
        sk_only = experiment.simulate(self.params, course, specs,
                                      enable_stamina_keep=True, **common)
        # SK 本身无速度/耗体效果：完赛时间与基准逐匹全等
        self.assertEqual(
            [r["finish_time_s"] for r in base["results"]],
            [r["finish_time_s"] for r in sk_only["results"]])
        self.assertGreater(
            sum(r["stamina_keep_count"] for r in sk_only["results"]), 0)


if __name__ == "__main__":
    unittest.main()
