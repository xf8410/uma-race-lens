#!/usr/bin/env python3
import unittest

from analyze_order722 import (
    MOTIVATION_COEF, compare, orders, passive_bonuses, proper_running_style,
    stat_value,
)


def runner(index=0, guts=1200, wiz=1200, motivation=3, style=1, proper=7):
    return {
        "runner_index": index, "stats": {"guts": guts, "wiz": wiz},
        "motivation": motivation, "running_style": style, "skills": [],
        "raw": {
            "proper_running_style_nige": proper,
            "proper_running_style_senko": proper,
            "proper_running_style_sashi": proper,
            "proper_running_style_oikomi": proper,
        },
    }


def empty_skill_row():
    row = {}
    for group in (1, 2, 3):
        row[f"float_ability_time_{group}"] = 0
        for j in (1, 2, 3):
            row[f"ability_type_{group}_{j}"] = 0
            row[f"float_ability_value_{group}_{j}"] = 0
    return row


class HorseParameterOrder722Test(unittest.TestCase):
    def test_over_1200_motivation_and_running_style(self):
        r = runner(guts=1500, wiz=1500, motivation=5, proper=8)
        self.assertEqual(MOTIVATION_COEF[5], 1.04)
        self.assertAlmostEqual(stat_value(r, "guts", "base_adjusted"), 1404.0)
        self.assertAlmostEqual(stat_value(r, "wiz", "race_adjusted"), 1544.4, places=4)

    def test_passive_is_added_after_running_style(self):
        r = runner(wiz=1500, motivation=5, proper=8)
        r["_passive_bonus"] = {"guts": 0.0, "wiz": 40.0}
        self.assertAlmostEqual(stat_value(r, "wiz", "event_passive_adjusted"), 1584.4, places=4)

    def test_detail_index_and_all_status(self):
        row = empty_skill_row()
        row["float_ability_time_1"] = -1
        row["ability_type_1_1"] = 4
        row["float_ability_value_1_1"] = 400000
        row["float_ability_time_2"] = -1
        row["ability_type_2_2"] = 32
        row["float_ability_value_2_2"] = 600000
        r = runner()
        r["skills"] = [{"skill_id": 123, "level": 1}]
        events = [{"runner_index": 0, "time_sec": 0.0, "skill_id": 123, "skill_detail_index": 1}]
        bonus, activated = passive_bonuses(r, events, {123: row})
        self.assertEqual(bonus, {"guts": 60.0, "wiz": 60.0})
        self.assertEqual(activated, [{"skill_id": 123, "detail_index": 1}])

    def test_exact_tie_uses_horse_index(self):
        a, b = runner(index=0), runner(index=1)
        self.assertLess(compare(a, b, "guts", "raw"), 0)
        prediction, sequence = orders([b, a], "guts", "raw")
        self.assertEqual(sequence, [0, 1])
        self.assertEqual(prediction, {0: 0, 1: 1})

    def test_active_running_style_proper_field(self):
        r = runner(style=4, proper=6)
        self.assertEqual(proper_running_style(r), 6)


if __name__ == "__main__":
    unittest.main()
