"""同步守门：校准版默认开关口径（2026-12-27 同步入 lens）。"""
import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import experimental_conserve_solver as calibrated
from uma_race_jp import solver as base


class TestSyncDefaults(unittest.TestCase):
    def test_calibrated_defaults(self):
        sig = inspect.signature(calibrated.simulate)
        self.assertTrue(sig.parameters["enable_compete_fight"].default)
        self.assertTrue(sig.parameters["enable_extra"].default)
        # 积蓄/耐力候选默认开【候选未升定版】
        self.assertTrue(sig.parameters["enable_conserve_power"].default)
        self.assertTrue(sig.parameters["enable_stamina_limit"].default)
        # 变道与封堵耦合净退化，默认关
        self.assertFalse(sig.parameters["enable_lane_move"].default)
        # 贤さ突破候选默认开【候选未升定版，2026-12-27 用户批准】
        self.assertTrue(sig.parameters["enable_wiz_limit_break"].default)

    def test_base_solver_defaults(self):
        sig = inspect.signature(base.simulate)
        self.assertTrue(sig.parameters["enable_compete_fight"].default)
        self.assertTrue(sig.parameters["enable_extra"].default)


if __name__ == "__main__":
    unittest.main()
