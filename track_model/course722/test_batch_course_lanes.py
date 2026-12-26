#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import struct
import unittest


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / 'analysis/course722'


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class BatchCourseLaneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recovery = json.loads((ANALYSIS / 'course-lane-batch-recovery.json').read_text())
        cls.export = json.loads((ANALYSIS / 'course-lane-batch-export.json').read_text())

    def test_all_204_raw_bodies_and_hashes(self):
        self.assertEqual(self.recovery['summary']['recovered'], 204)
        self.assertEqual(len(self.recovery['entries']), 204)
        for entry in self.recovery['entries']:
            path = ROOT.parent / entry['raw_json'] if not entry['raw_json'].startswith('track_model/') else ROOT.parent / entry['raw_json']
            self.assertTrue(path.is_file(), path)
            self.assertEqual(sha256(path), entry['raw_sha256'])
            doc = json.loads(path.read_text())
            self.assertNotIn('manifest_key', doc)
            data = doc['objects'][0]['data']
            self.assertEqual(data['m_Name'], entry['name'])
            self.assertEqual(data['Distance'], entry['Distance'])
            self.assertEqual(len(data['key']['valueX']), 1001)
            self.assertEqual(len(data['key']['rotation']), 1001)

    def test_all_161_glbs_are_structurally_valid(self):
        main_entries = self.export['entries']
        self.assertEqual(len(main_entries), 160)
        entries = main_entries + self.export['standalone_overruns']
        self.assertEqual(len(entries), 161)
        for entry in entries:
            path = ROOT.parent / entry['glb']
            raw = path.read_bytes()
            self.assertEqual(sha256(path), entry['glb_sha256'])
            magic, version, total = struct.unpack_from('<III', raw)
            self.assertEqual((magic, version, total), (0x46546C67, 2, len(raw)))
            json_len, json_type = struct.unpack_from('<II', raw, 12)
            self.assertEqual(json_type, 0x4E4F534A)
            doc = json.loads(raw[20:20 + json_len])
            self.assertEqual(doc['asset']['version'], '2.0')
            self.assertEqual(doc['accessors'][0]['count'], entry['sample_count'])
            bin_header = 20 + json_len
            bin_len, bin_type = struct.unpack_from('<II', raw, bin_header)
            self.assertEqual(bin_type, 0x004E4942)
            self.assertEqual(bin_header + 8 + bin_len, len(raw))
            if 'main_integer_position_keys_exact' in entry:
                self.assertTrue(entry['main_integer_position_keys_exact'])
                self.assertTrue(entry['overrun_integer_position_keys_exact'])
                self.assertTrue(entry['overrun_periodic_sample_check'])
            else:
                self.assertTrue(entry['integer_position_keys_exact'])

    def test_all_37_overruns_used_and_real_seams_retained(self):
        entries = self.export['entries']
        used = {e['overrun_name'] for e in entries}
        self.assertEqual(len(used), 36)
        standalone = self.export['standalone_overruns']
        self.assertEqual(len(standalone), 1)
        self.assertEqual(standalone[0]['name'], 'an_pos_race10101_01_0000_00_0_0')
        self.assertEqual(len(used | {e['name'] for e in standalone}), 37)
        summary = self.export['summary']
        self.assertEqual(summary['main_to_overrun_position_exact_count'], 125)
        self.assertEqual(summary['main_to_overrun_position_nonzero_count'], 35)
        largest = max(entries, key=lambda e: e['overrun_continuity']['main_to_overrun_position_gap_m'])
        self.assertEqual(largest['name'], 'an_pos_race10201_00_2400_00_0_1')
        self.assertAlmostEqual(largest['overrun_continuity']['main_to_overrun_position_gap_m'],
                               23.38789762171579)
        tokyo_story = next(e for e in entries if e['name'] == 'an_pos_race10006_00_1600_00_0_1')
        self.assertAlmostEqual(tokyo_story['overrun_continuity']['main_to_overrun_position_gap_m'],
                               0.3543853759765625)

    def test_internal_distance_and_straight_turn_are_not_rewritten(self):
        entries = {e['name']: e for e in self.export['entries']}
        self.assertEqual(entries['an_pos_race10202_00_1600_01_0_0']['internal_Distance_m'], 1650)
        self.assertEqual(entries['an_pos_race10203_00_1600_01_0_0']['internal_Distance_m'], 1660)
        straight = entries['an_pos_race10003_00_1000_00_0_0']
        self.assertEqual(straight['course_turn'], 'straight')
        self.assertEqual(straight['race_course_set_turn_values'], [4])
        self.assertEqual(len(self.export['skipped']), 7)


if __name__ == '__main__':
    unittest.main()
