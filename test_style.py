import unittest
from test_lens import ROOT
import check
import evaluate


class Style(unittest.TestCase):
    def run_case(self, condition, style):
        course = dict(distance=1600, distanceType=2)
        row = dict(condition=condition, **check.lens.window(condition, course, 9))
        return check.apply_style(row, course, 9, style)

    def test_matching_mismatch_and_missing(self):
        rule = 'running_style==2&phase_laterhalf_random==0&order_rate<=50'
        actual = self.run_case(rule, 2)
        self.assertEqual(actual['candidate_m'], [[133.333, 266.667]])
        self.assertEqual(actual['candidate_interval'], '[start,end)')
        self.assertIn('10 m', actual['sample_policy'])
        self.assertEqual(actual['dynamic'], ['名次≤5'])
        self.assertEqual(self.run_case(rule, 3)['candidate_m'], [])
        self.assertIsNone(self.run_case(rule, None)['candidate_m'])

    def test_strategy_family(self):
        self.assertTrue(self.run_case('running_style==1', 5)['style_match'])
        self.assertTrue(self.run_case('running_style==5', 1)['style_match'])
        self.assertFalse(self.run_case('running_style==2', 5)['style_match'])

    def test_no_fake_window(self):
        self.assertIsNone(self.run_case('running_style==2', 2)['candidate_m'])
        self.assertIsNone(self.run_case('running_style==4&is_lastspurt==1', 4)['candidate_m'])
        self.assertIsNone(self.run_case('running_style==4&running_style==3', 4)['candidate_m'])
        with self.assertRaises(ValueError):
            self.run_case('running_style==1', 6)

    @unittest.skipUnless((ROOT / 'utools_courses_20260911.json').exists(), 'requires snapshots')
    def test_benchmark(self):
        counts = evaluate.evaluate(ROOT)['counts']
        self.assertEqual(counts['baseline'], 112)
        self.assertEqual(counts['style_only'], 9)
        self.assertEqual(counts['additional_position_checks'], 54)
        self.assertEqual(counts['additional_nonempty'], 46)
        self.assertEqual(counts['position_checks'], 166)

    @unittest.skipUnless((ROOT / 'utools_courses_20260911.json').exists(), 'requires snapshots')
    def test_three_sources(self):
        data = check.lens.load(ROOT)
        third = check.courses(ROOT)
        def query(style, course='10602'):
            return check.inspect(data, third, '200561', course, 9, style)
        self.assertEqual(query(None)['needs'], ['running_style'])
        self.assertEqual(query(2)['candidate_m'], [[133.333, 266.667]])
        self.assertEqual(query(3)['candidate_m'], [])
        self.assertIn(check.SNAP, query(2)['evidence'])
        self.assertIn('phase', query(2, '11619')['blocked'])
        self.assertNotIn('candidate_m', query(2, '10611'))
        with self.assertRaises(ValueError):
            check.inspect(data, third, '200561', '11619', 19, 2)
