import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from uma_race_jp import slope
from uma_race_jp.course import load_courses
from uma_race_jp.params import Params

class SlopeTest(unittest.TestCase):
    def setUp(self):
        self.params = Params.load()
        self.courses = load_courses()
    def test_table(self):
        table = slope.load_slopes()
        self.assertEqual(sum(len(v) for v in table.values()), 231)
        self.assertEqual(len(table), 87)
    def test_slope_at(self):
        # 中山芝2500 (10602?) 有坡赛道抽查: 任一有坡 course 首段
        table = slope.load_slopes()
        cid, segs = next(iter(table.items()))
        start, end, per = segs[0]
        self.assertEqual(slope.slope_per_at(cid, (start + end) / 2), per)
        self.assertEqual(slope.slope_per_at(999999, 100), 0.0)
    def test_formulas(self):
        up = slope.up_slope_add_speed(self.params, 1000, 2.0)
        self.assertAlmostEqual(up, -0.4, places=6)
        down = slope.down_slope_add_speed(self.params, -2.0)
        self.assertAlmostEqual(down, 0.5, places=6)
        self.assertEqual(slope.up_slope_add_speed(self.params, 1000, -1.0), 0.0)
        self.assertEqual(slope.down_slope_add_speed(self.params, 1.0), 0.0)
if __name__ == "__main__":
    unittest.main()
