"""审计两高危回归（2026-12-27）：track_id 派生错位 + 技能冷却未读。

实物依据：master race_course_set.race_track_id（10001..10203）；
skill_data float_cooldown_time_*（/10000 秒，paramdefine
Skill.CoolDownTimeDivideDistance=1000 按距离缩放，lens 范式）。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import skills, solver
from uma_race_jp.constants import (ABILITY_SPEED_UP, SKILL_BRANCHES,
                                   SKILL_EFFECT_SLOTS, TARGET_SELF)
from uma_race_jp.horse import HorseState
from uma_race_jp.rng import Rng


def spec(ids=()):
    return HorseSpec("A", 2, 1800, 1200, 1200, 1000, 1200, skill_ids=ids)


def row_two_branch(cd1=300000, cd2=5000000):
    row = {"activate_lot": 0, "condition_1": "always==1",
           "condition_2": "is_activate_other_skill_detail==1",
           "float_cooldown_time_1": cd1, "float_cooldown_time_2": cd2,
           "float_cooldown_time_3": 0}
    for branch in SKILL_BRANCHES:
        row[f"float_ability_time_{branch}"] = 10000
        for slot in SKILL_EFFECT_SLOTS:
            row[f"ability_type_{branch}_{slot}"] = 0
    row.update(ability_type_1_1=ABILITY_SPEED_UP,
               float_ability_value_1_1=1000, target_type_1_1=TARGET_SELF,
               ability_type_2_1=ABILITY_SPEED_UP,
               float_ability_value_2_1=2000, target_type_2_1=TARGET_SELF)
    return row


class TrackIdAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.courses = load_courses()

    def test_course_carries_real_track_id(self):
        # 东京1600 course_id=10602，race_track_id=10006（master 实物）
        self.assertEqual(self.courses[10602].track_id, 10006)
        for course in self.courses.values():
            self.assertTrue(10001 <= course.track_id <= 10203,
                            (course.course_id, course.track_id))

    def test_ctx_track_id_not_derived(self):
        course = self.courses[10602]
        h = HorseState(spec(), 0, 1)
        ctx = solver._static_ctx(h, course, 1, 1)
        self.assertEqual(ctx["track_id"], 10006)
        ctx2 = solver._skill_ctx(h, [h], [h], course, 0, 1, 0.0, 1, 1)
        self.assertEqual(ctx2["track_id"], 10006)


class CooldownAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()

    def fire(self, h, row, t, events):
        skills.check_and_fire(self.params, h, [h], {"always": 1},
                              {1: row}, 1000, t, Rng(0), int(t), events,
                              set())

    def test_second_branch_fires_after_first(self):
        h, events = HorseState(spec((1,)), 0, 1), []
        row = row_two_branch()
        self.fire(h, row, 0.0, events)    # 分支1
        self.fire(h, row, 1.0, events)    # 分支2（依赖分支1已发动）
        self.assertEqual([e["branch"] for e in events], [1, 2])

    def test_cooldown_blocks_then_allows_refire(self):
        # 分支1冷却30s（距离1000缩放=30s）：29s不重发，31s可重发
        h, events = HorseState(spec((1,)), 0, 1), []
        row = row_two_branch()
        row["condition_2"] = "always==0"
        for t in (0.0, 29.0, 31.0):
            self.fire(h, row, t, events)
        self.assertEqual([(e["branch"], e["time_s"]) for e in events],
                         [(1, 0.0), (1, 31.0)])

    def test_long_cooldown_never_refires(self):
        h, events = HorseState(spec((1,)), 0, 1), []
        row = row_two_branch(cd1=5000000)
        row["condition_2"] = "always==0"
        for t in (0.0, 100.0):
            self.fire(h, row, t, events)
        self.assertEqual(len(events), 1)


if __name__ == "__main__":
    unittest.main()
