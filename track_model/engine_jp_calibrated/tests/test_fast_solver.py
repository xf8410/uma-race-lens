"""fast_solver（Numba 整 tick + 技能字节码 + setup 模板缓存）等价测试。

防假绿：CI 的 numba job 设 REQUIRE_NUMBA=1，此时 numba/numpy 缺失或
fast_solver 导入失败直接抛错使测试红，不许 skip 冒充通过。纯 Python
job 不设该变量，等价测试如实 skip，只验懒加载保底接线。
"""
import copy
import hashlib
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses, simulate
from uma_race_jp.experimental_conserve_solver import simulate as exp_simulate
from uma_race_jp.skills import load_skills

REQUIRE_NUMBA = os.environ.get("REQUIRE_NUMBA", "").lower() in ("1", "true", "yes")
try:
    import uma_race_jp.fast_solver as fast_solver
except ImportError:
    if REQUIRE_NUMBA:
        raise
    fast_solver = None

# 默认口径（贤さ突破+绿候选子集候选默认开，2026-12-27 接入 fast）；
# 关贤さ+绿空集复现旧哈希 e644462a…1777be（见等价测试 off 对照）
GOLDEN_SHA256 = ("2ff7224a542da2ba85defa8887dfb55d6870f617446401ded613f"
                 "2cd5c5b9ba4")
GOLDEN_SHA256_OFF = ("e644462a456a9d237e71e869424a0cb95c0308dd7ad352a2685c"
                     "21cffe0177be")


def make_specs(sids):
    specs = [HorseSpec(name="焦点", style=2, speed=1750, stamina=1000,
                       power=1200, guts=800, wisdom=1200, skill_ids=sids)]
    specs += [HorseSpec(name=f"对手{i}", style=st, speed=1600, stamina=1000,
                        power=1100, guts=700, wisdom=1100,
                        skill_ids=sids if i % 3 == 0 else ())
              for i, st in enumerate((1, 2, 2, 3, 3, 3, 4, 4))]
    return specs


class LazyWiringTest(unittest.TestCase):
    def test_simulate_fast_lazy_wiring(self):
        from uma_race_jp import simulate_fast
        self.assertTrue(callable(simulate_fast))
        if fast_solver is None:
            # 无 numba 保底：回退实验求解器（同默认口径含贤さ/绿）
            self.assertIs(simulate_fast, exp_simulate)
        else:
            self.assertIs(simulate_fast, fast_solver.simulate_fast)


@unittest.skipIf(fast_solver is None, "numba/numpy 未安装（纯 Python job）")
class FastSolverEquivalenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()
        cls.skills = load_skills()
        cls.some = tuple(list(cls.skills.keys())[::97][:24]) + \
            (120611, 10271, 10321, 200851)

    def test_full_json_equality_and_template_hit(self):
        # 默认口径：fast 与实验求解器（积蓄/耐力/变道关、坡度开、
        # 贤さ+绿候选子集默认开）逐场对账
        fast_solver._clear_template_cache()
        for seed in (0, 1):
            sp_py = make_specs(self.some)
            for s in sp_py:
                s.wisdom = 1700
            sp_fast = copy.deepcopy(sp_py)
            r_py = exp_simulate(self.params, self.courses[10606], sp_py,
                                seed=seed, skill_table=self.skills,
                                enable_slope=True)
            r_fast = fast_solver.simulate_fast(
                self.params, self.courses[10606], sp_fast, seed=seed,
                skill_table=self.skills, enable_slope=True)
            keys = ("name", "finish_time_s", "hp_left", "order",
                    "skills_fired", "passive_skills", "max_velocity",
                    "spurt_start_m", "extra_active", "compete_fight_count",
                    "wiz_limit_break_count", "wiz_limit_break_boost_total",
                    "wiz_limit_break_input")
            self.assertEqual(
                [{k: x[k] for k in keys} for x in r_py["results"]],
                [{k: x[k] for k in keys} for x in r_fast["results"]],
                f"seed={seed} 默认口径 results 不一致")
            self.assertEqual(r_py["events"], r_fast["events"])
            self.assertEqual(r_py["unknown_condition_keys"],
                             r_fast["unknown_condition_keys"])
            self.assertEqual(r_fast["green_fixes"],
                             sorted(r_py["green_fixes"]))
            self.assertTrue(r_fast["enable_wiz_limit_break"])
            self.assertEqual([s.oonige for s in sp_py],
                             [s.oonige for s in sp_fast])
            # 关贤さ+绿空集：与基础 simulate 对账（旧口径复现）
            r_base = simulate(self.params, self.courses[10606],
                              make_specs(self.some), seed=seed,
                              skill_table=self.skills, enable_slope=True)
            r_off = fast_solver.simulate_fast(
                self.params, self.courses[10606], make_specs(self.some),
                seed=seed, skill_table=self.skills, enable_slope=True,
                enable_wiz_limit_break=False, green_fixes=frozenset())
            self.assertEqual(
                [(x["name"], x["finish_time_s"], x["hp_left"],
                  x["skills_fired"]) for x in r_base["results"]],
                [(x["name"], x["finish_time_s"], x["hp_left"],
                  x["skills_fired"]) for x in r_off["results"]])
            self.assertEqual(r_base["events"], r_off["events"])
            self.assertEqual(r_off["green_fixes"], [])
        # 同构型第二场（仅种子不同）必须命中 setup 模板缓存
        self.assertGreaterEqual(fast_solver._TEMPLATE_STATS["hit"], 1,
                                fast_solver._TEMPLATE_STATS)

    def test_golden_hash_27_races(self):
        fast_solver._clear_template_cache()
        out = []
        n = 0
        for cid in (10602, 10606, 10101):
            self.assertIn(cid, self.courses)
            for seed in range(3):
                for sids in [(120611,), self.some, ()]:
                    r = fast_solver.simulate_fast(
                        self.params, self.courses[cid], make_specs(sids),
                        seed=seed, skill_table=self.skills,
                        enable_slope=True)
                    n += 1
                    out.append([(x["name"], x["finish_time_s"], x["hp_left"],
                                 x["order"], x["skills_fired"],
                                 x["max_velocity"], x["spurt_start_m"])
                                for x in r["results"]])
                    out.append(r["events"])
                    out.append(r["unknown_condition_keys"])
        blob = json.dumps(out, sort_keys=True, ensure_ascii=False,
                          default=str)
        digest = hashlib.sha256(blob.encode()).hexdigest()
        print(f"golden races={n} sha256={digest} "
              f"template_stats={fast_solver._TEMPLATE_STATS}")
        self.assertEqual(n, 27)
        self.assertEqual(digest, GOLDEN_SHA256)

    def test_conserve_stamina_equivalence(self):
        # 积蓄 type6+耐力 type7 接入 fast（2026-12-27）：高力量/高耐力
        # 面板、长距离（>2100 耐力距离系数非零）与中距离、两种
        # trigger，fast 与实验求解器逐场全等（results 含积蓄/耐力
        # 字段、events 含 release_conserve_power/stamina_limit_break）
        def hi_specs(sids):
            sp = [HorseSpec(name="焦点", style=2, speed=1850, stamina=1700,
                            power=1750, guts=1000, wisdom=1700,
                            skill_ids=sids)]
            sp += [HorseSpec(name=f"对手{i}", style=st, speed=1750,
                             stamina=1600, power=1650, guts=900,
                             wisdom=1600,
                             skill_ids=sids if i % 3 == 0 else ())
                   for i, st in enumerate((1, 2, 2, 3, 3, 3, 4, 4))]
            return sp
        keys = ("name", "finish_time_s", "hp_left", "order",
                "skills_fired", "passive_skills", "max_velocity",
                "spurt_start_m", "extra_active", "compete_fight_count",
                "wiz_limit_break_count", "stamina_limit_count",
                "stamina_limit_add", "stamina_limit_input",
                "stamina_limit_random_coef", "conserve_release_count",
                "conserve_duration_s", "conserve_gauge")
        cons_ev = stam_ev = 0
        for cid in (10606, 10811):
            for kw in (dict(enable_conserve_power=True,
                            enable_stamina_limit=True),
                       dict(enable_conserve_power=True,
                            enable_stamina_limit=True,
                            stamina_limit_trigger="spurt_start")):
                r_py = exp_simulate(self.params, self.courses[cid],
                                    hi_specs(self.some), seed=0,
                                    skill_table=self.skills,
                                    enable_slope=True, **kw)
                r_fast = fast_solver.simulate_fast(
                    self.params, self.courses[cid], hi_specs(self.some),
                    seed=0, skill_table=self.skills, enable_slope=True,
                    **kw)
                self.assertEqual(
                    [{k: x[k] for k in keys} for x in r_py["results"]],
                    [{k: x[k] for k in keys} for x in r_fast["results"]],
                    f"cid={cid} kw={kw} results 不一致")
                self.assertEqual(r_py["events"], r_fast["events"],
                                 f"cid={cid} kw={kw} events 不一致")
                self.assertTrue(r_fast["enable_conserve_power"])
                self.assertTrue(r_fast["enable_stamina_limit"])
                cons_ev += sum(1 for e in r_fast["events"]
                               if e["type"] == "release_conserve_power")
                stam_ev += sum(1 for e in r_fast["events"]
                               if e["type"] == "stamina_limit_break")
        # 两机制必须真触发（防假绿：开关开了但没发动等于没测）
        self.assertGreater(cons_ev, 0)
        self.assertGreater(stam_ev, 0)
        with self.assertRaises(ValueError):
            fast_solver.simulate_fast(
                self.params, self.courses[10606], hi_specs(()), seed=0,
                skill_table=self.skills, enable_stamina_limit=True,
                stamina_limit_trigger="bogus")

    def test_timing_report_only(self):
        # 只报数不断言（CI 机器负载波动）：东京2400、坡度开、模板命中稳态
        for label, sids, races in (("批次1技能", (120611,), 200),
                                   ("混合28技能", self.some, 100),
                                   ("无技能", (), 200)):
            fast_solver.simulate_fast(
                self.params, self.courses[10606], make_specs(sids), seed=0,
                skill_table=self.skills, enable_slope=True)
            t0 = time.process_time()
            for seed in range(races):
                fast_solver.simulate_fast(
                    self.params, self.courses[10606], make_specs(sids),
                    seed=seed, skill_table=self.skills, enable_slope=True)
            cpu_ms = (time.process_time() - t0) / races * 1000
            print(f"timing {label} races={races} cpu_ms_per_race="
                  f"{cpu_ms:.2f} template_stats="
                  f"{fast_solver._TEMPLATE_STATS}")


if __name__ == "__main__":
    unittest.main()
