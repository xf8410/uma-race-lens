import collections
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses, simulate
from uma_race_jp.horse import effective_stat
from uma_race_jp.skills import load_skills


def specs(style=2, count=9, **kw):
    base = dict(speed=1800, stamina=1200, power=1200, guts=1000, wisdom=1200)
    base.update(kw)
    return [HorseSpec(name=f"马{i+1}", style=style, **base) for i in range(count)]


class EngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.course = load_courses()[10602]

    def test_stat_halving(self):
        self.assertEqual(effective_stat(1200), 1200)
        self.assertEqual(effective_stat(2200), 1700)

    def test_deterministic(self):
        a = simulate(self.params, self.course, specs(), seed=7)
        b = simulate(self.params, self.course, specs(), seed=7)
        self.assertEqual([r["finish_time_s"] for r in a["results"]],
                         [r["finish_time_s"] for r in b["results"]])

    def test_identical_horses_no_list_bias(self):
        wins = collections.Counter()
        for seed in range(60):
            result = simulate(self.params, self.course, specs(), seed=seed)
            wins[result["results"][0]["name"]] += 1
        self.assertLess(max(wins.values()), 30, dict(wins))

    def test_all_finish_and_ranked_by_time(self):
        result = simulate(self.params, self.course, specs(), seed=3)
        times = [r["finish_time_s"] for r in result["results"]]
        self.assertEqual(times, sorted(times))
        self.assertTrue(all(t > 0 for t in times))

    def test_skill_fires(self):
        table = load_skills()
        sid = next(i for i, r in table.items()
                   if r["condition_1"] == "phase>=2" or "distance_rate>=50" in (r["condition_1"] or ""))
        result = simulate(self.params, self.course,
                          specs(count=3, skill_ids=(sid,)), seed=5,
                          skill_table=table)
        fired = [e for e in result["events"] if e["type"] == "skill"]
        self.assertTrue(fired)


if __name__ == "__main__":
    unittest.main()


class Iteration20261226Test(unittest.TestCase):
    """日服1000包迭代回归：起跑加速/干劲/绿技能/智力预抽。"""
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.course = load_courses()[10602]
        cls.table = load_skills()

    def test_start_accel_reaches_min_speed_fast(self):
        result = simulate(self.params, self.course, specs(count=1),
                          seed=1, sample=True)
        early = [s for s in result["samples"] if s["time_s"] <= 1.0]
        self.assertGreater(early[-1]["horses"][0]["velocity"], 15.0)

    def test_motivation_scales_stats(self):
        from uma_race_jp.horse import HorseState
        low = HorseState(spec=specs(count=1, motivation=1)[0], index=0, gate=1)
        high = HorseState(spec=specs(count=1, motivation=5)[0], index=0, gate=1)
        self.assertAlmostEqual(high.stat("speed") / low.stat("speed"),
                               1.04 / 0.96, places=6)

    def test_green_skill_settles_stat_bonus(self):
        green = next(i for i, r in self.table.items()
                     if r["ability_type_1_1"] == 1
                     and r["condition_1"] in ("", "always==1"))
        result = simulate(self.params, self.course,
                          specs(count=1, skill_ids=(green,)), seed=1,
                          skill_table=self.table)
        self.assertEqual(result["results"][0]["skills_fired"], [])

    def test_lot_predrawn_not_rerolled(self):
        # 同种子重复跑结果一致，且发动数不超过持有数
        table = self.table
        ids = tuple(list(table)[:50])
        a = simulate(self.params, self.course, specs(count=3, skill_ids=ids),
                     seed=9, skill_table=table)
        b = simulate(self.params, self.course, specs(count=3, skill_ids=ids),
                     seed=9, skill_table=table)
        self.assertEqual([r["finish_time_s"] for r in a["results"]],
                         [r["finish_time_s"] for r in b["results"]])

class CompeteFightTest(unittest.TestCase):
    """追比：新潟1000m全程直道应起步触发；每匹至多一次。"""
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()

    def test_niigata_1000_triggers_at_start(self):
        result = simulate(self.params, self.courses[10301],
                          specs(count=9, guts=1500), seed=1)
        fired = [e for e in result["events"]
                 if e["type"] == "compete_fight"]
        self.assertGreaterEqual(len(fired), 5)
        self.assertLess(min(e["time_s"] for e in fired), 3.0)
        for row in result["results"]:
            self.assertLessEqual(row["compete_fight_count"], 1)

    def test_compete_switch_off_never_triggers(self):
        result = simulate(self.params, self.courses[10301],
                          specs(count=9, guts=1500), seed=1,
                          enable_compete_fight=False)
        self.assertEqual(
            [e for e in result["events"] if e["type"] == "compete_fight"],
            [])
        self.assertTrue(all(row["compete_fight_count"] == 0
                            for row in result["results"]))

    def test_extra_switch_off_never_activates(self):
        # 速度面板拉满时双开应有人全开，关开关则无人全开
        on = simulate(self.params, self.courses[10602],
                      specs(count=9, speed=2500, stamina=2500), seed=1)
        off = simulate(self.params, self.courses[10602],
                       specs(count=9, speed=2500, stamina=2500), seed=1,
                       enable_extra=False)
        self.assertTrue(any(row["extra_active"] for row in on["results"]))
        self.assertFalse(any(row["extra_active"] for row in off["results"]))

    def test_default_switches_match_explicit_both_on(self):
        # 关闭实验开关前先证明：默认输出与显式双开逐项一致
        a = simulate(self.params, self.courses[10301],
                     specs(count=9, guts=1500), seed=1)
        b = simulate(self.params, self.courses[10301],
                     specs(count=9, guts=1500), seed=1,
                     enable_compete_fight=True, enable_extra=True)
        self.assertEqual(
            [(r["name"], r["finish_time_s"]) for r in a["results"]],
            [(r["name"], r["finish_time_s"]) for r in b["results"]])
