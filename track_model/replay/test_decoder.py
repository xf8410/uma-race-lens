#!/usr/bin/env python3
"""Tests for decoder.py against the three preset samples.

Run:  python3 -m unittest replay.test_decoder -v
  or: python3 replay/test_decoder.py
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decoder  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "data" / "cdn-extra"
NAMES = {
    "storycondition_001": ("story", 164, 54, 50),
    "storycondition_002": ("story", 162, 52, 46),
    "tutorial_000": ("tutorial", 106, 21, 21),
}


def load(short):
    name = f"ast_race_serializedparam_{short}"
    inp, scenario = decoder._load(SAMPLES / f"{name}.json", None)
    assert scenario == (SAMPLES / f"{name}_scenario.bin").read_bytes()
    return decoder.decode_scenario(scenario, inp, name)


class TestSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = {k: load(k) for k in NAMES}

    def test_counts_and_consumed(self):
        for short, (fmt, frames, events, skills) in NAMES.items():
            out = self.out[short]
            self.assertEqual(out["source"]["format"], fmt)
            v = out["validation"]
            self.assertEqual(v["frame_count"], frames)
            self.assertEqual(v["event_count"], events)
            self.assertEqual(v["skill_event_count"], skills)
            self.assertTrue(v["consumed_plus_trailing_equals_size"])
            self.assertTrue(v["time_monotonic"])
            self.assertTrue(v["pos_monotonic_per_horse"])

    def test_story_last_runner_pos_is_frame_time(self):
        for short in ("storycondition_001", "storycondition_002"):
            out = self.out[short]
            for fr in out["frames"]:
                self.assertIsNone(fr["horses"][-1]["pos_m"])
                self.assertTrue(fr["horses"][-1]["pos_field_is_frame_time"])
            # dense-sparse-dense keyframe schedule: dt 0.0666 / 1.0656
            times = [f["time_sec"] for f in out["frames"]
                     if f["time_sec"] is not None]
            dts = {round(times[i + 1] - times[i], 4)
                   for i in range(len(times) - 1)}
            self.assertTrue(dts <= {0.0666, 1.0656, 0.4662, 0.9324})
            self.assertTrue(out["frames"][-1]["is_sentinel"])

    def test_tutorial_all_pos_present(self):
        out = self.out["tutorial_000"]
        for fr in out["frames"]:
            for h in fr["horses"]:
                self.assertIsNotNone(h["pos_m"])
        self.assertEqual(out["trailing_bytes"], 4)
        self.assertEqual(out["trailing_hex"], "00000000")

    def test_result_rank_and_gap_consistency(self):
        for out in self.out.values():
            res = out["results"]
            rank = [r.get("rank0") if r.get("rank0") is not None
                    else r["rank0_derived"] for r in res]
            self.assertEqual(sorted(rank), list(range(14)))
            by_rank = sorted(res, key=lambda r: rank[r["runner_index"]])
            times = [r["finish_time_display_sec"] for r in by_rank]
            self.assertEqual(times, sorted(times))
            for i in range(1, 14):
                self.assertAlmostEqual(
                    by_rank[i]["gap_to_ahead_display_sec"],
                    times[i] - times[i - 1], places=4)

    def test_skill_events_owned_by_runner(self):
        # Story samples: every skill event's skill_id is in that
        # runner's input skill_array.  Tutorial input skills are
        # empty placeholders, so the check is vacuous there.
        for short in ("storycondition_001", "storycondition_002"):
            out = self.out[short]
            self.assertEqual(
                out["validation"]["skill_events_not_in_input"], [])
            self.assertGreater(out["validation"]["skill_event_count"], 0)

    def test_event_durations_observed_set(self):
        seen = set()
        for out in self.out.values():
            for ev in out["events"]:
                if ev["duration_raw"] is not None:
                    seen.add(ev["duration_raw"])
        self.assertTrue(seen <= {-1, 0, 29999, 45000, 59999, 75000,
                                 50280, 125000, 187500})

    def test_viewer_id_redacted(self):
        inp = self.out["tutorial_000"]["input"]
        self.assertTrue(inp["redactions"])  # tutorial horse13 has one
        for r in inp["runners"]:
            self.assertIn(r["raw"].get("viewer_id"), (0, None))

    def test_unknown_layout_rejected(self):
        with self.assertRaises(decoder.DecodeError):
            decoder.decode_scenario(b"\x00" * 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
