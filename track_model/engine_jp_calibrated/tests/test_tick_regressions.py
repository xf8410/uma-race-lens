"""日服引擎内部一致性回归；合成条件不代表实服公式。"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import HorseSpec, Params, load_courses, simulate
from uma_race_jp import block, physics, skills, solver
from uma_race_jp.constants import (ABILITY_SPEED_UP, SKILL_BRANCHES,
                                   SKILL_EFFECT_SLOTS, TARGET_SELF,
                                   TARGET_STYLE_MASK, TICK_SECONDS)
from uma_race_jp.horse import HorseState
from uma_race_jp.rng import Rng


def spec(name, ids=()):
    return HorseSpec(name, 2, 1800, 1200, 1200, 1000, 1200, skill_ids=ids)


def skill_row(condition):
    row = {"condition_1": condition, "activate_lot": 0}
    for branch in SKILL_BRANCHES:
        row[f"float_ability_time_{branch}"] = 0
        for slot in SKILL_EFFECT_SLOTS:
            row[f"ability_type_{branch}_{slot}"] = 0
    row.update(ability_type_1_1=ABILITY_SPEED_UP, float_ability_value_1_1=1000,
               float_ability_time_1=10000, target_type_1_1=TARGET_SELF)
    return row


class TickRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = Params.load()
        cls.course = load_courses()[10602]

    def test_waiting_and_fractional_first_tick(self):
        delay = 1.5 * TICK_SECONDS
        with patch.object(Rng, 'uniform', lambda self, i, purpose, *args:
                          delay if purpose == 'start_delay' else 0.0):
            result = simulate(self.params, self.course, [spec('A')], sample=True)
        waiting, moving = [s['horses'][0] for s in result['samples'][:2]]
        start = self.params.num('StartSpeed')
        self.assertEqual(waiting['pos_m'], 0)
        self.assertEqual(waiting['velocity'], start)
        h = HorseState(spec('A'), 0, 1)
        rate = physics.acceleration(self.params, h, 0) + self.params.num('StartAccelAdd')
        self.assertAlmostEqual(moving['velocity'], start + rate * TICK_SECONDS / 2)
        self.assertAlmostEqual(moving['pos_m'], moving['velocity'] * TICK_SECONDS / 2)

    def test_hp_stops_at_interpolated_finish(self):
        delay = TICK_SECONDS / 3
        with patch.object(Rng, 'uniform', lambda self, i, purpose, *args:
                          delay if purpose == 'start_delay' else 0.0), \
                patch.object(physics, 'hp_per_sec', return_value=1.0):
            result = simulate(self.params, self.course, [spec('A')])['results'][0]
        initial = physics.initial_hp(self.params, HorseState(spec('A'), 0, 1),
                                     self.course.distance_m)
        self.assertGreater(result['finish_time_s'], delay)
        self.assertAlmostEqual(initial - result['hp_left'], result['finish_time_s'] - delay)

    def test_order_matches_sample_after_overtake(self):
        def accel(params, horse, phase):
            return 0.5 if horse.index == 0 else 2.0
        with patch.object(Rng, 'uniform', return_value=0.0), \
                patch.object(block, 'front_blocker', return_value=(None, None)), \
                patch.object(physics, 'acceleration', accel):
            result = simulate(self.params, self.course, [spec('A'), spec('B')], sample=True)
        a, b = result['samples'][0]['horses']
        self.assertGreater(b['pos_m'], a['pos_m'])
        self.assertEqual((a['order'], b['order']), (2, 1))
        self.assertEqual({h['name']: h['order'] for h in result['samples'][-1]['horses']},
                         {h['name']: h['order'] for h in result['results']})

    def test_blocker_velocity_is_not_from_next_tick(self):
        observed = []
        original = block.speed_cap_ms

        def cap(params, horse, blocker, gap):
            if not observed:
                observed.append(blocker.velocity)
            return original(params, horse, blocker, gap)

        # 校准版初始车道按闸位 1/18 间距（1000 包验证），相邻闸位
        # lane 差大于封堵包络；本测试测的是限速读 tick 开始速度，
        # 故把车道间距置 0 构造同车道封堵条件。
        with patch.object(solver, 'LANE_SPACING', 0.0), \
                patch.object(Rng, 'uniform', lambda self, i, purpose, *args:
                          i * TICK_SECONDS / 2 if purpose == 'start_delay' else 0.0), \
                patch.object(block, 'speed_cap_ms', cap):
            result = simulate(self.params, self.course, [spec('A'), spec('B')], sample=True)
        self.assertEqual(observed, [result['samples'][0]['horses'][0]['velocity']])

    def test_empty_slots_cannot_consume_later_activation(self):
        h = HorseState(spec('A', (1,)), 0, 1)
        row = skill_row('phase>=2')
        events = []
        for phase in (0, 2):
            skills.check_and_fire(self.params, h, [h], {'phase': phase}, {1: row},
                                  1600, float(phase), Rng(0), phase, events, set())
        self.assertEqual([(e['branch'], e['time_s']) for e in events], [(1, 2.0)])
        self.assertEqual(len(h.active_effects), 1)

    def test_unknown_condition_cannot_fall_through_to_padding(self):
        h = HorseState(spec('A', (1,)), 0, 1)
        events, unknown = [], set()
        skills.check_and_fire(self.params, h, [h], {}, {1: skill_row('unknown_key==1')},
                              1600, 0.0, Rng(0), 0, events, unknown)
        self.assertEqual(unknown, {'unknown_key'})
        self.assertEqual(events, [])
        self.assertFalse(h.fired_skill_ids)

    def test_type18_style_and_friendly_immunity(self):
        table = skills.load_skills()
        for st, sid, key in ((1, 200831, "nige"), (2, 200861, "senko"),
                             (3, 200891, "sashi"), (4, 200921, "oikomi")):
            for team in (0, 1):
                caster = HorseState(spec("caster", (sid,)), 0, 1)
                caster.spec.team_id = team
                other = [HorseState(spec(str(i)), i, i + 1, hp=1000, hp_max=1000)
                         for i in range(1, 6)]
                for i, h in enumerate(other):
                    h.spec.style = i+1 if i<4 else st
                    h.spec.team_id = team if i==4 else 2
                keys = {f"running_style_count_{key}_otherself": 2,
                        "phase_random": 0, "accumulatetime": 10}
                events = []
                skills.check_and_fire(self.params, caster, [caster]+other, keys,
                                      table, 2400, 10.0, Rng(0), 0, events, set())
                self.assertEqual(len(events), 1)
                self.assertEqual([x.hp for x in other],
                                 [990 if i==st else 1000 for i in range(1,5)]
                                 + [1000 if team else 990])

    def test_type9_10_nearest_limit_teammate_occupies(self):
        # 独占力201151 type9 value18 / 201081 type10 value5 口径的合成版：
        # 最近N匹含队友，队友占名额（免疫在写入处，此处验候选集）
        caster = HorseState(spec("caster"), 0, 1, pos_m=100.0)
        ahead = [HorseState(spec(f"a{i}"), i, i + 1, pos_m=100.0 + i)
                 for i in range(1, 5)]
        behind = [HorseState(spec(f"b{i}"), 10 + i, i + 1, pos_m=100.0 - i)
                  for i in range(1, 5)]
        horses = [caster] + ahead + behind
        row = skill_row('')
        row.update(target_type_1_1=9, target_value_1_1=2)
        self.assertEqual(skills._targets(row, 1, 1, caster, horses),
                         ahead[:2])
        row.update(target_type_1_1=10, target_value_1_1=3)
        self.assertEqual(skills._targets(row, 1, 1, caster, horses),
                         behind[:3])
        row.update(target_type_1_1=9, target_value_1_1=18)
        self.assertEqual(skills._targets(row, 1, 1, caster, horses), ahead)

    def test_finished_opponent_is_not_a_target(self):
        h = HorseState(spec('A', (1,)), 0, 1)
        done = HorseState(spec('B'), 1, 2, finished=True)
        active = HorseState(spec('C'), 2, 3)
        row = skill_row('')
        row.update(target_type_1_1=TARGET_STYLE_MASK, target_value_1_1=2)
        skills.check_and_fire(self.params, h, [h, done, active], {}, {1: row},
                              1600, 0.0, Rng(0), 0, [], set())
        self.assertTrue(active.active_effects)
        self.assertFalse(done.active_effects)
