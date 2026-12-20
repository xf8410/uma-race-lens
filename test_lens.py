import unittest
from pathlib import Path
import os
from tempfile import TemporaryDirectory

from lens import load, report, window, search, audit
from crosscheck import courses, compare

RULE = 'distance_type==2 &phase_laterhalf_random==0 &order_rate<=50'
ROOT = Path(os.getenv('LENS_DATA', 'local'))


class Rules(unittest.TestCase):
    def test_mile(self):
        v = window(RULE, dict(distance=1600, distanceType=2), 9)
        self.assertEqual(v['candidate_m'], [[133.333, 266.667]])
        self.assertEqual(v['dynamic'], ['名次≤5'])
        self.assertTrue(v['random_position'])

    def test_class(self):
        self.assertEqual(window(RULE, dict(distance=1800, distanceType=2), 12)['candidate_m'], [[150, 300]])
        self.assertEqual(window(RULE, dict(distance=2400, distanceType=3), 12)['candidate_m'], [])

    def test_intersection(self):
        c = dict(distance=1500, corners=[dict(start=950, length=200)])
        self.assertEqual(window('phase>=2&corner!=0', c, 9)['candidate_m'], [[1000, 1150]])

    def test_unknown_not_true(self):
        self.assertIsNone(window('is_lastspurt==1', dict(distance=1600), 9)['candidate_m'])
        with self.assertRaises(ValueError):
            window('phase==0@phase==1', dict(distance=1600), 9)

    def test_hash_guard(self):
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'courses.json').write_bytes(b'[]')
            with self.assertRaises(ValueError):
                load(Path(tmp))


@unittest.skipUnless((ROOT / 'utools_courses_20260911.json').exists(), 'run crosscheck.py --fetch first')
class Snapshot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(ROOT)

    def test_not_unique(self):
        self.assertEqual({(k, r) for k, _, r in search(self.data, RULE)}, {('200681', 2), ('200682', 1)})
        self.assertEqual(report(self.data, '200681', '10602', 9)['candidate_m'], [[133.333, 266.667]])

    def test_block_conflicts(self):
        self.assertNotIn('candidate_m', report(self.data, '200681', '10611', 9))
        self.assertEqual(audit(self.data)['rarity_conflicts'], [])

    def test_third_source(self):
        a = compare(self.data, courses(ROOT))
        self.assertEqual((a['courses'], a['races'], a['shared']), (140, 317, 138))
        self.assertEqual(a['comparison_differences']['distance'], [])
        self.assertEqual(a['comparison_differences']['surface'], [])
        self.assertEqual(a['surfaces_for_ps_disputes'], {'ダート': 50})
