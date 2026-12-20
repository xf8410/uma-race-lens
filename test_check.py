import unittest
import check
from test_lens import ROOT


@unittest.skipUnless((ROOT / 'utools_courses_20260911.json').exists(), 'run crosscheck.py --fetch first')
class Guard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = check.lens.load(ROOT)
        cls.third = check.courses(ROOT)

    def test_incomplete(self):
        self.assertIn('incomplete_condition', check.inspect(self.data, self.third, '100201', '10602')['blocked'])

    def test_runup(self):
        self.assertIn('phase', check.inspect(self.data, self.third, '200681', '11619')['blocked'])

    def test_mile(self):
        r = check.inspect(self.data, self.third, '200681', '10602', 12)
        self.assertEqual(r['dynamic'], ['名次≤6'])
        self.assertEqual(r['candidate_m'], [[133.333, 266.667]])
