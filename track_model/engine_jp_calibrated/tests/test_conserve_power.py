import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import solver as base
from uma_race_jp import conserve_power as cp
from uma_race_jp import experimental_conserve_solver as experiment
from uma_race_jp.horse import HorseState


def spec(power=1800, name="0"):
    return HorseSpec(name=name, style=2, speed=2500, stamina=2500,
                     power=power, guts=1500, wisdom=1200)


class ConservePowerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.course = load_courses()[10602]

    def test_reference_ledger_and_duration(self):
        horse = HorseState(spec=spec(power=1300), index=0, gate=1)

        def advance(dt, slow=False, rush=False):
            horse.pk_mode = "pace_down" if slow else "none"
            horse.temptation = rush
            cp.update(self.params, horse, 2500.0, dt)

        advance(0, True)
        for _ in range(12):
            advance(1, True)
        advance(0)
        for _ in range(30):
            advance(1)
        advance(0, rush=True)
        advance(0)
        advance(2.5)
        for _ in range(21):
            advance(1)
        self.assertTrue(math.isclose(
            horse.conserve_gauge, 193.139862060546875, rel_tol=1e-6))
        events = []
        cp.release(self.params, horse, 2500.0, 4, 60.0, events)
        self.assertEqual(len(events), 1)
        self.assertTrue(math.isclose(
            horse.conserve_duration_s, 5.327996253967285, rel_tol=1e-6))
        self.assertGreater(cp.accel_bonus(horse, 60.0), 0)
        self.assertEqual(cp.accel_bonus(
            horse, 60.0 + horse.conserve_duration_s), 0)

    def test_low_power_is_rejected(self):
        horse = HorseState(spec=spec(power=1200), index=0, gate=1)
        cp.update(self.params, horse, 2500.0, 1.0)
        self.assertTrue(horse.conserve_unsupported)
        events = []
        cp.release(self.params, horse, 2500.0, 4, 60.0, events)
        self.assertEqual(events, [])

    def test_disabled_is_exactly_original(self):
        specs = [spec(name=str(i)) for i in range(9)]
        original = base.simulate(self.params, self.course, specs, seed=7, sample=True)
        disabled = experiment.simulate(
            self.params, self.course, specs, seed=7, sample=True,
            enable_conserve_power=False, enable_stamina_limit=False,
            enable_slope=False, enable_wiz_limit_break=False,
            green_fixes=frozenset(),
            enable_compete_before_spurt=False, enable_stamina_keep=False,
            enable_secure_lead=False,
            enable_pm_speedup=False, enable_pm_overtake=False,
            pm_latch_down=None)
        self.assertEqual(original["events"], disabled["events"])
        self.assertEqual(original["samples"], disabled["samples"])
        self.assertEqual(
            [(r["name"], r["finish_time_s"], r["hp_left"])
             for r in original["results"]],
            [(r["name"], r["finish_time_s"], r["hp_left"])
             for r in disabled["results"]])

    def test_releases_once_at_spurt(self):
        specs = [spec(name=str(i)) for i in range(9)]
        result = experiment.simulate(
            self.params, self.course, specs, seed=7,
            enable_conserve_power=True)
        events = [e for e in result["events"]
                  if e["type"] == "release_conserve_power"]
        self.assertEqual(len(events), 9)
        self.assertEqual(len({e["horse"] for e in events}), 9)
        self.assertTrue(all(r["conserve_release_count"] == 1
                            for r in result["results"]))
        for event in events:
            self.assertGreaterEqual(event["pos_m"] / self.course.distance_m, 2 / 3)


if __name__ == "__main__":
    unittest.main()

