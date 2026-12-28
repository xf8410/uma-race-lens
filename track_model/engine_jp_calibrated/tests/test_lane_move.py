"""变道/封堵回归：静态 lane 下封堵包络永不触发（闸位间距 1/18 >
包络上限 0.0417，日服1000包真实轨迹验证）；开变道后 lane 必须
序盘向内收、终盘按跑法向外，且封堵能实际触发。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import experimental_conserve_solver as experiment


def specs():
    return [HorseSpec(name=str(i), style=1 + i % 4, speed=2300,
                      stamina=1850, power=1800, guts=1500,
                      wisdom=1500) for i in range(9)]


class LaneMoveTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()

    def test_lane_move_changes_lane_and_block_can_trigger(self):
        course = self.courses[10602]  # 东京 1600
        exp = experiment.simulate(self.params, course, specs(), seed=7,
                                  sample=True, enable_lane_move=True,
                                  enable_secure_lead=False,
                                  enable_pm_speedup=False,
                                  enable_pm_overtake=False,
                                  pm_latch_down=None)
        lanes = [h["lane"] for s in exp["samples"] for h in s["horses"]]
        self.assertGreater(max(lanes) - min(lanes), 0.1)
        # 终盘外道马 lane 应明显大于序盘收束后的最小值
        final = [h["lane"] for h in exp["samples"][-1]["horses"]]
        self.assertGreater(max(final), 0.15)
        self.assertGreater(
            sum(r["blocked_ticks"] for r in exp["results"]), 0)

    def test_lane_move_off_keeps_static_lane(self):
        course = self.courses[10602]
        exp = experiment.simulate(self.params, course, specs(), seed=7,
                                  sample=True)
        for s in exp["samples"]:
            for i, h in enumerate(s["horses"]):
                self.assertAlmostEqual(h["lane"], i / 18.0)


if __name__ == "__main__":
    unittest.main()
