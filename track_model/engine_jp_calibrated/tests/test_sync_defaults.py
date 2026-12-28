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
        # 取位/持久力温存候选默认开【候选未定版，2026-12-27
        # 本地1000场四组消融 MAE 1.4722→1.4470/命中417→419】
        self.assertTrue(
            sig.parameters["enable_compete_before_spurt"].default)
        self.assertTrue(sig.parameters["enable_stamina_keep"].default)
        # 取位 type8 新候选默认开【未定版，2026-12-27 本地1000场
        # MAE 1.4470→1.4001】；领先 type10 MAE 退化默认关
        self.assertEqual(
            sig.parameters["compete_before_spurt_formula"].default, "new")
        self.assertTrue(sig.parameters["enable_secure_lead"].default)
        self.assertTrue(sig.parameters["enable_pm_speedup"].default)
        self.assertTrue(sig.parameters["enable_pm_overtake"].default)
        self.assertEqual(sig.parameters["pm_latch_down"].default, "continue")
        # 绿修复候选子集默认开【候选未定版】，其余三项保持关
        self.assertEqual(
            sig.parameters["green_fixes"].default,
            frozenset({"wiz_aptitude_order", "mixed_green",
                       "ground_separate", "extra_power"}))

    def test_fast_solver_defaults(self):
        # fast 与实验求解器同默认（积蓄/耐力/坡度候选默认开，
        # SK/type8 新候选默认开、type10 默认关）；
        # 无 numba 环境 fast_solver 导入失败则如实 skip
        try:
            from uma_race_jp import fast_solver
        except ImportError:
            self.skipTest("numba/numpy 未安装")
        sig = inspect.signature(fast_solver.simulate_fast)
        self.assertTrue(sig.parameters["enable_conserve_power"].default)
        self.assertTrue(sig.parameters["enable_stamina_limit"].default)
        self.assertTrue(sig.parameters["enable_slope"].default)
        self.assertTrue(sig.parameters["enable_wiz_limit_break"].default)
        self.assertTrue(sig.parameters["enable_stamina_keep"].default)
        self.assertTrue(
            sig.parameters["enable_compete_before_spurt"].default)
        self.assertEqual(
            sig.parameters["compete_before_spurt_formula"].default, "new")
        self.assertTrue(sig.parameters["enable_secure_lead"].default)
        self.assertTrue(sig.parameters["enable_pm_speedup"].default)
        self.assertTrue(sig.parameters["enable_pm_overtake"].default)
        self.assertEqual(sig.parameters["pm_latch_down"].default, "continue")

    def test_base_solver_defaults(self):
        sig = inspect.signature(base.simulate)
        self.assertTrue(sig.parameters["enable_compete_fight"].default)
        self.assertTrue(sig.parameters["enable_extra"].default)
        # 基础 simulate 绿修复默认空集（旧口径，黄金哈希不变）
        self.assertEqual(sig.parameters["green_fixes"].default,
                         frozenset())


if __name__ == "__main__":
    unittest.main()

