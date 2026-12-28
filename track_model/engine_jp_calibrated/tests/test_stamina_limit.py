import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses
from uma_race_jp import solver as base
from uma_race_jp import stamina_limit as sl
from uma_race_jp import experimental_conserve_solver as experiment
from uma_race_jp.horse import HorseState


def spec(stamina=1850, name="0"):
    return HorseSpec(name=name, style=2, speed=2500, stamina=stamina,
                     power=1800, guts=1500, wisdom=1200)


class MidpointRng:
    def random(self, horse_index, purpose, counter):
        return 0.4  # TableType 0，累计概率 0.5

    def uniform(self, horse_index, purpose, counter, lo, hi):
        return (lo + hi) / 2.0


class StaminaLimitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.courses = load_courses()

    def ready_horse(self, stamina=1850):
        horse = HorseState(spec=spec(stamina=stamina), index=0, gate=1)
        horse.spurt_planned = True
        horse.spurt_start_m = 100.0
        horse.spurt_speed_ms = 20.0
        horse.pos_m = 200.0
        horse.velocity = 20.0
        return horse

    def test_distance_coefficient_boundaries(self):
        expected = {2000: 0.0, 2100: 0.0, 2101: 0.5, 2200: 0.5,
                    2201: 1.0, 2400: 1.0, 2401: 1.5, 2600: 1.5}
        for distance, coef in expected.items():
            with self.subTest(distance=distance):
                self.assertAlmostEqual(
                    sl.distance_coef(self.params, distance), coef)
        self.assertGreater(sl.distance_coef(self.params, 2601), 1.5)

    def test_reference_candidate_formula_and_folded_input(self):
        horse = self.ready_horse(stamina=1850)
        events = []
        sl.update(self.params, horse, 2400, MidpointRng(), 80.0, events)
        self.assertEqual(len(events), 1)
        self.assertEqual(horse.stamina_limit_input, 1525.0)
        expected = math.sqrt(325.0) * 0.008500000461935997 * 0.99
        self.assertTrue(math.isclose(
            horse.stamina_limit_add, expected, rel_tol=1e-12))
        self.assertEqual(events[0]["table_type"], 0)
        self.assertEqual(sl.target_speed_bonus(horse), expected)
        sl.update(self.params, horse, 2400, MidpointRng(), 81.0, events)
        self.assertEqual(len(events), 1)

    def test_rejects_threshold_short_distance_and_before_max_spurt(self):
        for stamina, distance, velocity in (
                (1200, 2400, 20.0), (1850, 2100, 20.0),
                (1850, 2400, 19.9)):
            with self.subTest(stamina=stamina, distance=distance,
                              velocity=velocity):
                horse = self.ready_horse(stamina=stamina)
                horse.velocity = velocity
                events = []
                sl.update(self.params, horse, distance, MidpointRng(),
                          80.0, events)
                self.assertEqual(events, [])
                self.assertFalse(horse.stamina_limit_active)

    def test_spurt_start_trigger_does_not_wait_for_max_speed(self):
        horse = self.ready_horse()
        horse.velocity = 19.9
        events = []
        sl.update(self.params, horse, 2400, MidpointRng(), 80.0, events,
                  trigger="spurt_start")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["trigger"], "spurt_start")
        self.assertEqual(horse.stamina_limit_count, 1)

    def test_spurt_start_trigger_still_requires_start_and_valid_mode(self):
        horse = self.ready_horse()
        horse.pos_m = horse.spurt_start_m - 0.01
        events = []
        sl.update(self.params, horse, 2400, MidpointRng(), 80.0, events,
                  trigger="spurt_start")
        self.assertEqual(events, [])
        with self.assertRaises(ValueError):
            sl.update(self.params, horse, 2400, MidpointRng(), 80.0, events,
                      trigger="unknown")

    def test_disabled_is_exactly_original_on_eligible_course(self):
        specs = [spec(name=str(i)) for i in range(9)]
        original = base.simulate(
            self.params, self.courses[10605], specs, seed=7, sample=True)
        disabled = experiment.simulate(
            self.params, self.courses[10605], specs, seed=7, sample=True,
            enable_stamina_limit=False, enable_conserve_power=False,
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

    def test_integration_triggers_once_per_eligible_runner(self):
        specs = [spec(name=str(i)) for i in range(9)]
        result = experiment.simulate(
            self.params, self.courses[10605], specs, seed=7,
            enable_stamina_limit=True)
        events = [e for e in result["events"]
                  if e["type"] == "stamina_limit_break"]
        self.assertEqual(len(events), 9)
        self.assertEqual(len({e["horse"] for e in events}), 9)
        self.assertTrue(all(r["stamina_limit_count"] == 1
                            for r in result["results"]))
        self.assertTrue(all(r["stamina_limit_add"] > 0
                            for r in result["results"]))

    def test_short_course_integration_never_triggers(self):
        specs = [spec(name=str(i)) for i in range(9)]
        result = experiment.simulate(
            self.params, self.courses[10602], specs, seed=7,
            enable_stamina_limit=True)
        self.assertFalse(any(e["type"] == "stamina_limit_break"
                             for e in result["events"]))
        self.assertTrue(all(r["stamina_limit_count"] == 0
                            for r in result["results"]))


if __name__ == "__main__":
    unittest.main()

