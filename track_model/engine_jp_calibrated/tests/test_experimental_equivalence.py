"""校准求解器守门（同步版积蓄/耐力默认开）：显式全关时必须与基础 simulate 逐项一致；
单独开积蓄/耐力时只允许对应事件出现（同马对照，防复制求解器漂移）。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses, simulate
from uma_race_jp import experimental_conserve_solver as experiment


def specs(power=1800, stamina=1850):
    return [HorseSpec(name=str(i), style=1 + i % 4, speed=2300,
                      stamina=stamina, power=power, guts=1500,
                      wisdom=1500) for i in range(9)]


class ExperimentalEquivalenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()

    def test_switches_off_matches_calibrated_solver(self):
        course = self.courses[10602]  # 东京 1600
        base = simulate(self.params, course, specs(), seed=7, sample=True)
        exp = experiment.simulate(self.params, course, specs(), seed=7,
                                  sample=True, enable_conserve_power=False,
                                  enable_stamina_limit=False,
                                  enable_lane_move=False, enable_slope=False,
                                  enable_wiz_limit_break=False,
                                  green_fixes=frozenset(),
                                  enable_compete_before_spurt=False,
                                  enable_stamina_keep=False,
                                  enable_secure_lead=False,
                                  enable_pm_speedup=False,
                                  enable_pm_overtake=False,
                                  pm_latch_down=None)
        self.assertEqual(
            [(r["name"], r["finish_time_s"], r["order"])
             for r in base["results"]],
            [(r["name"], r["finish_time_s"], r["order"])
             for r in exp["results"]])
        self.assertEqual(base["samples"], exp["samples"])
        self.assertTrue(all(r["conserve_release_count"] == 0
                            and r["stamina_limit_count"] == 0
                            for r in exp["results"]))

    def test_conserve_only_adds_release_events(self):
        course = self.courses[10602]
        exp = experiment.simulate(self.params, course, specs(), seed=7,
                                  enable_conserve_power=True, enable_stamina_limit=False)
        self.assertTrue(all(r["stamina_limit_count"] == 0
                            for r in exp["results"]))
        self.assertGreater(
            sum(r["conserve_release_count"] for r in exp["results"]), 0)

    def test_low_power_never_releases(self):
        course = self.courses[10602]
        exp = experiment.simulate(self.params, course, specs(power=1200),
                                  seed=7, enable_conserve_power=True)
        self.assertTrue(all(r["conserve_release_count"] == 0
                            for r in exp["results"]))

    def test_stamina_limit_long_distance_only(self):
        long_course = next(c for c in self.courses.values()
                           if c.distance_m == 3200)
        exp = experiment.simulate(self.params, long_course, specs(),
                                  seed=7, enable_stamina_limit=True,
                                  enable_conserve_power=False)
        self.assertTrue(all(r["conserve_release_count"] == 0
                            for r in exp["results"]))
        short = next(c for c in self.courses.values()
                     if c.distance_m == 1600)
        exp_short = experiment.simulate(self.params, short, specs(),
                                        seed=7, enable_stamina_limit=True)
        self.assertTrue(all(r["stamina_limit_count"] == 0
                            for r in exp_short["results"]))


if __name__ == "__main__":
    unittest.main()

