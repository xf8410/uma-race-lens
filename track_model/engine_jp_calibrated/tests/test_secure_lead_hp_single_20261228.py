"""SecureLead(type10) HP 单次定额守门测试（2026-12-28 HP减半）。

口径：paramdefine 的 SecureLeadActiveSec=2 只表示持续窗口，不乘进 HP 消耗；
HP 公式 = ConsumeStaminaValue × 距离系数 × 跑法系数，一次性扣除，不乘 2。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params
from uma_race_jp import secure_lead as sl
from uma_race_jp.horse import HorseState


def spec(style, name="0"):
    return HorseSpec(name=name, style=style, speed=2300, stamina=1800,
                     power=1700, guts=1500, wisdom=1500)


class SecureLeadHpSingleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()

    def test_fire_deducts_single_flat_cost_not_active_sec(self):
        own = HorseState(spec=spec(2, "own"), index=0, gate=1)
        opp = HorseState(spec=spec(3, "opp"), index=1, gate=2)
        own.pos_m, opp.pos_m = 1000.0, 997.0  # 对手在后方 3m
        own.hp = own.hp_max = 1500.0
        events = []
        sl._fire(self.params, own, [own, opp], 2000.0, 11, 10.0, events,
                 0.625, 3.0, 0.6, "new", opponent_ahead=False,
                 trigger_base=5.0)
        # 2000m 距离系数 0.5；style2 系数 0.8；20×0.5×0.8=8.0，不是 16.0。
        expected = (self.params.num("SecureLead.SecureLeadConsumeStaminaValue")
                    * 0.5 * 0.8)
        self.assertAlmostEqual(expected, 8.0, places=4)
        self.assertEqual(self.params.num("SecureLead.SecureLeadActiveSec"), 2.0)
        self.assertAlmostEqual(events[0]["hp_cost"], expected, places=5)
        self.assertNotAlmostEqual(events[0]["hp_cost"], expected * 2.0,
                                  places=5)
        self.assertAlmostEqual(own.hp, 1500.0 - expected, places=4)
        self.assertEqual(own.secure_lead_count, 1)


if __name__ == "__main__":
    unittest.main()
