"""绿技能 8 项遗漏修复单测（GREEN-STAT-MECHANISMS-20261227 清单
1/3/4/5/6/7/8/9）。空开关集 = 旧口径，逐项开关只动对应机制。"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from uma_race_jp import HorseSpec, Params, load_courses  # noqa: E402
from uma_race_jp.horse import HorseState  # noqa: E402
from uma_race_jp.rng import Rng  # noqa: E402
from uma_race_jp import skills as sk  # noqa: E402
from uma_race_jp import solver as base  # noqa: E402


def _horse(fixes=frozenset(), **kw):
    spec = HorseSpec(name="t", style=kw.pop("style", 1),
                     speed=kw.pop("speed", 1000), stamina=1000,
                     power=kw.pop("power", 1000), guts=1000,
                     wisdom=kw.pop("wisdom", 1000), **kw)
    state = HorseState(spec=spec, index=0, gate=7)
    state.green_fixes = frozenset(fixes)
    return state


class TestWizAptitudeOrder(unittest.TestCase):
    def test_green_not_multiplied_by_aptitude(self):
        # 适性 B=0.85（constants APTITUDE_STYLE_WIZ）：旧 (1000+60)*0.85，
        # 新 1000*0.85+60
        old = _horse(style_aptitude="B")
        old.stat_bonus["wisdom"] = 60
        new = _horse({"wiz_aptitude_order"}, style_aptitude="B")
        new.stat_bonus["wisdom"] = 60
        self.assertAlmostEqual(old.stat("wisdom"), 1060 * 0.85)
        self.assertAlmostEqual(new.stat("wisdom"), 1000 * 0.85 + 60)


class TestTeamCourseGround(unittest.TestCase):
    def test_team_bonus_base_layer(self):
        h = _horse({"team_course_bonus"}, team_bonus={"speed": 50})
        # half(1000)+50 再乘干劲(默认档)；base 含队伍、不含绿
        h.stat_bonus["speed"] = 60
        mot = h._motivation_rate()
        self.assertAlmostEqual(h.base_stat("speed"), 1050 * mot)
        self.assertAlmostEqual(h.stat("speed"), 1050 * mot + 60)
        # mech 原始侧不含队伍
        self.assertAlmostEqual(h.mech_stat("speed"), 1000 * mot + 60)

    def test_course_bonus_after_aptitude_for_wiz(self):
        h = _horse({"team_course_bonus", "wiz_aptitude_order"},
                   style_aptitude="B")
        h.course_bonus["wisdom"] = 30
        self.assertAlmostEqual(h.stat("wisdom"), 1000 * 0.85 + 30)

    def test_ground_separate_excluded_from_mech(self):
        h = _horse({"ground_separate"})
        h.ground_bonus["speed"] = -50
        h.stat_bonus["speed"] = 60
        mot = h._motivation_rate()
        self.assertAlmostEqual(h.stat("speed"), 1000 * mot + 10)
        self.assertAlmostEqual(h.mech_stat("speed"), 1000 * mot + 60)


class TestSkillSettlement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.table = sk.load_skills()
        cls.course = next(iter(load_courses().values()))

    def _prepare(self, skill_ids, fixes, seed=0, **kw):
        h = _horse(fixes, skill_ids=tuple(skill_ids), **kw)
        ctx = base._static_ctx(h, self.course, 1, 1)
        unknown = set()
        sk.prepare_horse(self.params, h, self.course, self.table, ctx,
                         Rng(seed), unknown, green_fixes=fixes)
        return h, unknown

    def test_lot_green_gated(self):
        # 105601211 post_number==7 全属性类绿带 activate_lot：
        # 旧口径恒结算；新口径按发动率（base 智力，不含绿）抽检，
        # 多个种子下应有过有不过
        old, _ = self._prepare([105601211], frozenset())
        self.assertIn(105601211, old.passive_skill_ids)
        outcomes = set()
        for seed in range(40):
            h, _ = self._prepare([105601211], {"lot_green"}, seed=seed)
            outcomes.add(105601211 in h.passive_skill_ids)
        self.assertEqual(outcomes, {True, False})

    def test_mixed_green_stat_settled(self):
        # 201521 逃绿智力+60 与视野混合：旧口径绿丢失，新口径赛前结算
        old, _ = self._prepare([201521], frozenset())
        self.assertEqual(old.stat_bonus.get("wisdom", 0), 0)
        new, _ = self._prepare([201521], {"mixed_green"})
        self.assertEqual(new.stat_bonus.get("wisdom"), 60)
        self.assertIn(201521, new.passive_skill_ids)
        # 主动部分（视野）仍在计划里、被动效果不重复
        kinds = [k for _, _, branches in new.skill_plan
                 for b in branches for _, k, _ in b[3]]
        self.assertIn(8, kinds)
        self.assertNotIn(5, kinds)

    def test_random_lot_shared_predrawn(self):
        # 202441 人气>=4 分支 random_lot_shared==60：旧口径恒判假登记
        # 未知；新口径预抽，多种子下有结算有不结算且不登记未知
        old, unknown = self._prepare([202441], frozenset(), popularity=5)
        self.assertNotIn(202441, old.passive_skill_ids)
        self.assertIn("random_lot_shared", unknown)
        outcomes = set()
        for seed in range(40):
            h, unknown = self._prepare([202441], {"random_lot"},
                                       seed=seed, popularity=5)
            outcomes.add(202441 in h.passive_skill_ids)
            self.assertNotIn("random_lot_shared", unknown)
        self.assertEqual(outcomes, {True, False})


class TestExtraPower(unittest.TestCase):
    def test_power_raises_release(self):
        params = Params.load()
        adds = {}
        for fixes in (frozenset(), {"extra_power"}):
            h = _horse(fixes, speed=2200, power=2000)
            h.spurt_planned = True
            h.spurt_start_m = 0
            h.spurt_speed_ms = 20.0
            h.velocity = 25.0
            h.hp = 100
            base._update_extra(params, h)
            self.assertTrue(h.extra_active)
            adds[frozenset(fixes)] = h.extra_target_add
        # 力量 2000 → 等效 +40 点 → 解放量约 +0.04
        self.assertAlmostEqual(
            adds[frozenset({"extra_power"})] - adds[frozenset()],
            40 / 999, places=3)


if __name__ == "__main__":
    unittest.main()
