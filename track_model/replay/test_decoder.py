#!/usr/bin/env python3
"""Tests for decoder.py against the three preset samples.

Run:  python3 -m unittest replay.test_decoder -v
  or: python3 replay/test_decoder.py
"""
import struct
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


HAVE_SAMPLES = all(
    (SAMPLES / f"ast_race_serializedparam_{n}{ext}").is_file()
    for n in NAMES for ext in (".json", "_scenario.bin"))


def make_story(frames, results, events):
    """按 story 布局拼一份 scenario；frames=[(t, [(pos, lane, speed, hp)…])…]。"""
    n = len(results)
    buf = struct.pack("<iifiiiiii", 4, 100000002, 30.0, n, 12, 31, 0,
                      len(frames), 4 + 12 * n)
    for t, horses in frames:
        buf += struct.pack("<f", t)
        for pos, lane, speed, hp in horses:
            buf += struct.pack("<fHHHBb", pos, lane, speed, hp, 0, -1)
    buf += struct.pack("<i", 0)
    for rank, finish in results:
        buf += struct.pack("<ifffBBfBif", rank, finish * 1.18, 0.0, 0.03,
                           0, 0, 1000.0, 2, 1, finish)
    buf += struct.pack("<ii", 0, len(events))
    for t, kind, params in events:
        payload = struct.pack(f"<fbb{len(params)}i", t, kind, len(params), *params)
        buf += struct.pack("<h", len(payload)) + payload
    return buf


class TestSyntheticStory(unittest.TestCase):
    """不依赖外部样本：位置/时刻对齐，以及 5、6 参数的技能事件。"""

    FRAMES = [(0.0, [(0.0, 0, 300, 900), (0.0, 555, 300, 800), (0.0, 1111, 300, 700)]),
              (1.0, [(17.0, 0, 1700, 890), (18.0, 555, 1800, 790), (16.0, 1111, 1600, 690)]),
              (2.0, [(35.0, 0, 1800, 880), (36.0, 555, 1800, 780), (33.0, 1111, 1700, 680)])]

    def setUp(self):
        self.out = decoder.decode_scenario(make_story(
            self.FRAMES, [(1, 2.1), (0, 2.0), (2, 2.2)],
            [(0.5, 3, (1, 200511, 30000, 0, 4)),
             (0.8, 3, (2, 200332, -1, 0, 1, 7)),
             (1.5, 10, (0,))]))

    def test_every_runner_has_own_position_and_time(self):
        for fr, (t, horses) in zip(self.out["frames"], self.FRAMES):
            self.assertAlmostEqual(fr["time_sec"], t)
            self.assertEqual([h["pos_m"] for h in fr["horses"]], [h[0] for h in horses])
            self.assertEqual([h["speed_raw"] for h in fr["horses"]], [h[2] for h in horses])
        self.assertEqual([h["order_derived"] for h in self.out["frames"][-1]["horses"]],
                         [2, 1, 3])
        self.assertEqual(self.out["trailing_bytes"], 0)
        self.assertEqual([r["rank0"] for r in self.out["results"]], [1, 0, 2])

    def test_skill_events_with_five_or_six_params(self):
        ev = self.out["events"]
        self.assertEqual([e["skill_id"] for e in ev], [200511, 200332, None])
        self.assertEqual([e["extra_raw"] for e in ev], [None, 7, None])
        self.assertEqual([e["runner_index"] for e in ev], [1, 2, 0])
        self.assertEqual(self.out["validation"]["skill_event_count"], 2)


@unittest.skipUnless(HAVE_SAMPLES, "data/cdn-extra 回放样本未入仓（含 viewer_id）")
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

    def test_story_frame_times_and_positions(self):
        for short in ("storycondition_001", "storycondition_002"):
            out = self.out[short]
            for fr in out["frames"]:
                self.assertTrue(all(h["pos_m"] is not None for h in fr["horses"]))
            # dense-sparse-dense keyframe schedule: dt 0.0666 / 1.0656
            times = [f["time_sec"] for f in out["frames"]]
            self.assertEqual(times[0], 0.0)
            dts = {round(times[i + 1] - times[i], 4)
                   for i in range(len(times) - 1)}
            self.assertTrue(dts <= {0.0666, 1.0656, 0.4662, 0.9324})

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
