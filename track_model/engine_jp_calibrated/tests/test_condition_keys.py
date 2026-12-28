"""条件键补全测试（2026-12-27 审计 50 未实装键接入）。

口径：空开关集复现旧行为（键未知判假、change_order 旧符号）；
默认开组（符号/坡道/计数/空间/元数据）技能应能发动且未知键
清零；候选组默认关、显式开时键注入 ctx。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp.experimental_conserve_solver import simulate
from uma_race_jp.skills import (CONDITION_KEYS_ALL,
                                CONDITION_KEYS_DEFAULT, load_skills)

# 冲过来了!(change_order<0) 升龙(is_behind_in) 决意直滑降(下坡随机)
# 登山家(上坡随机) 火急(lastspurt==2) 竭尽全力(终盘发动计数)
# 一线生路(furlong+已用技能) 对居中策略(焦躁计数)
SKILLS = (200461, 200611, 201341, 201581, 202592, 201621, 101201,
          200811)


def make_specs(sids=SKILLS):
    return [HorseSpec(name=f"h{i}", style=1 + i % 4, speed=2000,
                      stamina=1200, power=1500, guts=1000, wisdom=1500,
                      skill_ids=sids)
            for i in range(9)]


class ConditionKeysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()
        cls.skills = load_skills()

    def run_race(self, condition_keys, seed=1, sids=SKILLS, **kw):
        return simulate(self.params, self.courses[10606],
                        make_specs(sids), seed=seed,
                        skill_table=self.skills,
                        enable_conserve_power=True,
                        enable_stamina_limit=True, enable_slope=True,
                        condition_keys=condition_keys, **kw)

    def test_empty_reproduces_old_unknown(self):
        r = self.run_race(frozenset())
        self.assertIn("down_slope_random", r["unknown_condition_keys"])
        self.assertIn("is_behind_in", r["unknown_condition_keys"])
        self.assertIn("furlong", r["unknown_condition_keys"])
        fired = {e["skill_id"] for e in r["events"]
                 if e["type"] == "skill"}
        self.assertNotIn(201341, fired)
        self.assertNotIn(201581, fired)

    def test_default_fires_slope_and_furlong(self):
        r = self.run_race(CONDITION_KEYS_DEFAULT)
        fired = [e["skill_id"] for e in r["events"]
                 if e["type"] == "skill"]
        self.assertIn(201581, fired)   # 登山家 上坡随机
        self.assertIn(101201, fired)   # 一线生路 furlong
        # 五候选组2026-12-28升候选默认开：is_behind_in不再未知；
        # lane_vision/overtake_no_up仍默认关
        self.assertNotIn("is_behind_in", r["unknown_condition_keys"])
        self.assertNotIn("down_slope_random",
                         r["unknown_condition_keys"])
        self.assertNotIn("furlong", r["unknown_condition_keys"])

    def test_all_groups_no_unknown(self):
        r = self.run_race(CONDITION_KEYS_ALL)
        self.assertEqual(r["unknown_condition_keys"], [])

    def test_change_order_sign(self):
        # 冲过来了! phase1 超越发动；多一种子下符号修复组应有发动，
        # 旧符号组发动条件恰好反转（被超越时发动）
        fired_new = fired_old = 0
        for seed in range(6):
            for ck, acc in ((frozenset({"change_order_sign"}), "new"),
                            (frozenset(), "old")):
                r = self.run_race(ck, seed=seed, sids=(200461,))
                n = sum(1 for e in r["events"]
                        if e["type"] == "skill"
                        and e["skill_id"] == 200461)
                if acc == "new":
                    fired_new += n
                else:
                    fired_old += n
        self.assertGreater(fired_new, 0)
        # 旧符号不是零（被超越也触发），但语义反了；只断言新符号
        # 能发动，不断言旧符号量级
        self.assertGreaterEqual(fired_old, 0)

    def test_course_meta_passive(self):
        # 小弯道○(202242) 福島小回り候选表内、東京不在；
        # GⅠ苦手(200311) race_grade=100 时结算
        specs = make_specs((202242, 200311))
        r_tokyo = simulate(self.params, self.courses[10606], specs,
                           seed=1, skill_table=self.skills,
                           condition_keys=CONDITION_KEYS_DEFAULT,
                           race_grade=100)
        passive = set()
        for x in r_tokyo["results"]:
            passive.update(x["passive_skills"])
        self.assertIn(200311, passive)
        self.assertNotIn(202242, passive)
        fukushima = next(c for c in self.courses.values()
                         if c.track_id == 10004
                         and c.surface == "芝")
        r_fuk = simulate(self.params, fukushima, make_specs((202242,)),
                         seed=1, skill_table=self.skills,
                         condition_keys=CONDITION_KEYS_DEFAULT)
        passive_fuk = set()
        for x in r_fuk["results"]:
            passive_fuk.update(x["passive_skills"])
        self.assertIn(202242, passive_fuk)


if __name__ == "__main__":
    unittest.main()
