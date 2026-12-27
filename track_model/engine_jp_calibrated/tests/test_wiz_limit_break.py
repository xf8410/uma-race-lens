"""贤さ突破候选口径守门：paramdefine 全表、入参含绿不含适性、
档位两对齐、资格规则、候选默认开、显式关逐项等价、只放大 27/22 正值。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import experimental_conserve_solver as experiment
from uma_race_jp import wiz_limit_break as wiz
from uma_race_jp.horse import HorseState
from uma_race_jp.skills import check_and_fire, load_skills


def horse(wisdom=1700, style=1, motivation=3, style_aptitude="A",
          green_wiz=0.0, skill_ids=()):
    state = HorseState(
        spec=HorseSpec(name="0", style=style, speed=2300, stamina=1500,
                       power=1500, guts=1200, wisdom=wisdom,
                       motivation=motivation,
                       style_aptitude=style_aptitude,
                       skill_ids=skill_ids),
        index=0, gate=1)
    if green_wiz:
        state.stat_bonus["wisdom"] = green_wiz
    return state


def skill_row(skill_id, rarity, kind=27, value=3500):
    row = {"id": skill_id, "rarity": rarity, "activate_lot": 0}
    for branch in (1, 2, 3):
        row[f"precondition_{branch}"] = ""
        row[f"condition_{branch}"] = "always==1" if branch == 1 else ""
        row[f"float_ability_time_{branch}"] = 30000
        row[f"float_cooldown_time_{branch}"] = 5000000
        for slot in (1, 2, 3):
            row[f"ability_type_{branch}_{slot}"] = \
                kind if (branch, slot) == (1, 1) else 0
            row[f"float_ability_value_{branch}_{slot}"] = \
                value if (branch, slot) == (1, 1) else 0
            row[f"target_type_{branch}_{slot}"] = 1
            row[f"target_value_{branch}_{slot}"] = 0
    return row


class WizLimitBreakTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()
        cls.tables = wiz.load_tables(cls.params)

    def test_paramdefine_tables(self):
        self.assertEqual(self.tables["target_types"], (27, 22))
        self.assertEqual(self.tables["rules"],
                         {2: False, 3: False, 4: False, 5: False,
                          6: True})
        self.assertEqual(len(self.tables["wiz_coef"]), 53)
        self.assertTrue(all(v == 1 for _, v in
                            self.tables["course_coef"]))
        # 阶段×跑法系数实物值（逃序盘 0.26 / 追最终 0.27）
        self.assertAlmostEqual(
            self.tables["phase_coef"][(0, 1, 0)], 0.26, places=6)
        self.assertAlmostEqual(
            self.tables["phase_coef"][(3, 4, 0)], 0.27, places=6)

    def test_multiply_floor_and_ceil(self):
        coef = self.tables["wiz_coef"]
        self.assertEqual(wiz.wiz_multiply(1200, coef), 0.0)
        self.assertEqual(wiz.wiz_multiply(1100, coef), 0.0)
        # 整百智力两对齐一致（1700→0.85 与旧引擎/用户表吻合）
        for value, expected in ((1300, 0.10), (1500, 0.50),
                                (1700, 0.85), (2000, 1.0)):
            self.assertAlmostEqual(
                wiz.wiz_multiply(value, coef, "floor"), expected, places=6)
            self.assertAlmostEqual(
                wiz.wiz_multiply(value, coef, "ceil"), expected, places=6)
        # 理论例 1325：floor 0.12 vs ceil 0.14（未定，消融判定）
        self.assertAlmostEqual(
            wiz.wiz_multiply(1325, coef, "floor"), 0.12, places=6)
        self.assertAlmostEqual(
            wiz.wiz_multiply(1325, coef, "ceil"), 0.14, places=6)

    def test_input_raw_vs_base_includes_green_not_aptitude(self):
        # 面板 1700、干劲 5（×1.04）、绿 +60、跑法适性 B（×0.85 不应计入）
        state = horse(wisdom=1700, motivation=5, style_aptitude="B",
                      green_wiz=60.0)
        self.assertAlmostEqual(wiz.wiz_input(state, "raw"),
                               1700 * 1.04 + 60.0)
        self.assertAlmostEqual(wiz.wiz_input(state, "base"),
                               1450 * 1.04 + 60.0)
        with self.assertRaises(ValueError):
            wiz.wiz_input(state, "final")

    def test_eligibility_rules(self):
        self.assertFalse(wiz.eligible(skill_row(200011, 1), self.tables))
        self.assertTrue(wiz.eligible(skill_row(200014, 2), self.tables))
        self.assertTrue(wiz.eligible(skill_row(100011, 5), self.tables))
        self.assertTrue(wiz.eligible(skill_row(407011, 6), self.tables))
        # rarity6 继承进化排除（id 以 9 开头，引擎既有继承口径）
        self.assertFalse(wiz.eligible(skill_row(91101351, 6), self.tables))

    def test_boost_pct_phase_style(self):
        # 逃、序盘、智力 1700：0.26 × 0.85 = 22.1%（旧引擎校验例）
        self.assertAlmostEqual(
            wiz.boost_pct(self.params, horse(), 0, 1600), 0.221, places=6)
        # 智力不过 1200 恒 0
        self.assertEqual(
            wiz.boost_pct(self.params, horse(wisdom=1200), 0, 1600), 0.0)

    def _fire(self, row, config):
        state = horse(skill_ids=(row["id"],))
        events = []
        check_and_fire(self.params, state, [state], {"phase": 0, "always": 1},
                       {row["id"]: row}, 1600, 10.0, None, 150, events,
                       set(), wiz_limit_break=config)
        return state, events

    def test_fire_amplifies_only_eligible_positive_target_types(self):
        config = {"mode": "raw", "alignment": "floor"}
        state, events = self._fire(skill_row(100011, 5, kind=27), config)
        self.assertEqual(state.wiz_limit_break_count, 1)
        self.assertAlmostEqual(state.active_effects[0]["value"],
                               0.35 * 1.221, places=6)
        self.assertAlmostEqual(events[0]["wiz_boost_pct"], 0.221, places=6)
        # 白技能不放大
        state, _ = self._fire(skill_row(200011, 1, kind=27), config)
        self.assertEqual(state.wiz_limit_break_count, 0)
        self.assertAlmostEqual(state.active_effects[0]["value"], 0.35)
        # 加速度类（31）不在 TargetAbilityTypeArray，不放大
        state, _ = self._fire(skill_row(100011, 5, kind=31), config)
        self.assertEqual(state.wiz_limit_break_count, 0)
        self.assertAlmostEqual(state.active_effects[0]["value"], 0.35)
        # 负值 27（红）不放大
        state, _ = self._fire(skill_row(200014, 2, kind=27, value=-3500),
                              config)
        self.assertEqual(state.wiz_limit_break_count, 0)
        self.assertAlmostEqual(state.active_effects[0]["value"], -0.35)
        # 默认关：不放大、事件无 wiz 字段
        state, events = self._fire(skill_row(100011, 5, kind=27), None)
        self.assertEqual(state.wiz_limit_break_count, 0)
        self.assertAlmostEqual(state.active_effects[0]["value"], 0.35)
        self.assertNotIn("wiz_boost_pct", events[0])

    def test_switch_off_matches_and_on_changes_only_via_boost(self):
        table = load_skills()
        # 取一个真实固有 27 类技能全员持有，对照开关
        sid = next(r["id"] for r in table.values()
                   if r["rarity"] == 5 and any(
                       r[f"ability_type_{b}_{s}"] == 27
                       for b in (1, 2, 3) for s in (1, 2, 3)))
        specs = [HorseSpec(name=str(i), style=1 + i % 4, speed=2300,
                           stamina=1500, power=1500, guts=1200,
                           wisdom=1700, skill_ids=(sid,))
                 for i in range(9)]
        course = self.courses[10602]
        off = experiment.simulate(self.params, course, specs, seed=7,
                                  skill_table=table,
                                  enable_wiz_limit_break=False)
        self.assertTrue(all(r["wiz_limit_break_count"] == 0
                            for r in off["results"]))
        # 候选默认开【未定版】：不传开关即放大
        on = experiment.simulate(self.params, course, specs, seed=7,
                                 skill_table=table)
        self.assertGreater(sum(r["wiz_limit_break_count"]
                               for r in on["results"]), 0)


if __name__ == "__main__":
    unittest.main()
