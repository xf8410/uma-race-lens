#!/usr/bin/env python3
"""Tests for decoder.py against the three preset samples.

Run:  python3 -m unittest replay.test_decoder -v
  or: python3 replay/test_decoder.py
"""
import base64
import gzip
import json
import os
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

    def test_story_all_pos_present_frame_time_first(self):
        # Regression (2026-12-25): frames start at byte 36, frame is
        # [f32 time][distance-first records].  Old byte-40 lane-first
        # reading shifted pos_m to the next horse and made the last
        # horse's pos the next frame's time.
        for short in ("storycondition_001", "storycondition_002"):
            out = self.out[short]
            for fr in out["frames"]:
                for h in fr["horses"]:
                    self.assertIsNotNone(h["pos_m"])
            self.assertEqual(out["frames"][0]["time_sec"], 0.0)
            self.assertEqual(
                [h["pos_m"] for h in out["frames"][0]["horses"]],
                [0.0] * 14)
            self.assertEqual(
                [h["lane_raw"] for h in out["frames"][0]["horses"]],
                [0, 555, 1111, 1666, 2222, 2777, 3333, 3888, 4444,
                 5333, 5888, 6444, 7000, 7555])
            # dense-sparse-dense keyframe schedule: dt 0.0666 / 1.0656
            times = [f["time_sec"] for f in out["frames"]]
            dts = {round(times[i + 1] - times[i], 4)
                   for i in range(len(times) - 1)}
            self.assertTrue(dts <= {0.0666, 1.0656, 0.4662, 0.9324})
            self.assertFalse(out["frames"][-1]["is_sentinel"])
            self.assertGreater(out["frames"][-1]["time_sec"], 120)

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


def build_real_scenario():
    """Synthetic real-layout blob: 3 horses, 2 frames, variable
    result blocks, 51/23/19/27-byte events.  No real capture data.
    Header 32 B, frames at 32: [f32 time][distance-first records]."""
    n, fcount = 3, 2
    fsize = n * 12 + 4
    buf = struct.pack("<IIfIIIII",
                      4, 100000005, 71.5, n, 12, 0, fcount, fsize)
    for fi in range(fcount):
        buf += struct.pack("<f", fi * 0.0666)  # frame time
        for h in range(n):
            buf += struct.pack("<fHHHbb", fi * 10.0 + h,
                               h * 555, 300, 3000, 0, -1)
    skill_lists = [[(200011, 1), (200012, 0)], [], [(200013, 0)]]
    buf += struct.pack("<I", 0)
    buf += struct.pack("<3I", *[39 + 5 * len(x) for x in skill_lists])
    for k in range(n):
        buf += struct.pack("<IfffBBfBIf", k, 100.0 + k, 0.0, 0.05,
                           k, k, 1600.0, 2, 1, 90.0 + k)
        buf += struct.pack("<II", 0, len(skill_lists[k]))
        for sid, flag in skill_lists[k]:
            buf += struct.pack("<IB", sid, flag)
    ev_skill = struct.pack("<fBBIIiIIIIIIBff", 5.0, 3, 9, 0, 200021,
                           72000, 1, 16, 1, 910071, 2, 0, 1, 100.5, 200.25)
    ev_23 = struct.pack("<fBBIIBff", 6.0, 8, 2, 1, 600000, 3,
                        110.5, 150.25)
    ev_19 = struct.pack("<fBBIBff", 0.0, 15, 1, 2, 1, 12.5, 13.5)
    ev_27 = struct.pack("<fBBIIIBff", 7.0, 11, 3, 1, 20, 2, 2,
                        100.0, 200.0)
    assert (len(ev_skill), len(ev_23), len(ev_19), len(ev_27)) == (51, 23, 19, 27)
    buf += struct.pack("<II", 0, 4)
    for ev in (ev_skill, ev_23, ev_19, ev_27):
        buf += struct.pack("<H", len(ev)) + ev
    return buf


class TestRealLayoutSynthetic(unittest.TestCase):
    def test_decode_synthetic_real(self):
        out = decoder.decode_scenario(build_real_scenario(), None, "synth")
        self.assertEqual(out["source"]["format"], "real")
        self.assertEqual(out["evidence_level"], "real")
        self.assertEqual(out["header"]["frame_count"], 2)
        self.assertEqual(out["header"]["frame_size"], 40)
        self.assertTrue(out["validation"]
                        ["consumed_plus_trailing_equals_size"])
        self.assertEqual(out["result_section_prefix_u32_raw"],
                         [0, 49, 39, 44])
        self.assertEqual(out["frames"][0]["time_sec"], 0.0)
        self.assertEqual(
            [h["pos_m"] for h in out["frames"][1]["horses"]],
            [10.0, 11.0, 12.0])
        self.assertFalse(out["frames"][-1]["is_sentinel"])
        self.assertEqual(
            out["results"][0]["result_skill_list"],
            [{"skill_id": 200011, "reason_byte_raw": 1,
              "reason": "Random", "flag_raw": 1},
             {"skill_id": 200012, "reason_byte_raw": 0,
              "reason": "Condition", "flag_raw": 0}])
        # v5 named fields (719 metadata + client deserialize)
        self.assertEqual(out["schema_version"], "replay-1.3.1")
        self.assertEqual(out["results"][0]["no_activate_skill_list"],
                         out["results"][0]["result_skill_list"])
        self.assertIn("run_up_time_raw_sec", out["results"][0])
        self.assertIn("start_delay_time_sec", out["results"][0])
        self.assertIn("last_spurt_start_distance_m", out["results"][0])
        ev = out["events"]
        self.assertEqual((ev[0]["type_raw"], ev[0]["subtype_raw"],
                          ev[0]["skill_id"], ev[0]["duration_raw"],
                          ev[0]["mid_raw"], ev[0]["flags_raw"],
                          ev[0]["u32_34_raw"], ev[0]["tail_u8_raw"],
                          ev[0]["tail_f32_a_raw"], ev[0]["tail_f32_b_raw"]),
                         (3, 9, 200021, 72000, 1, 16, 2, 1, 100.5, 200.25))
        self.assertEqual((ev[0]["param_count"], ev[0]["activate_count"],
                          ev[0]["start_distance_m"], ev[0]["finish_distance_m"]),
                         (9, 1, 100.5, 200.25))
        self.assertEqual((ev[0]["skill_detail_index"], ev[0]["target_flags"],
                          ev[0]["caller_skill_id"], ev[0]["activate_type"],
                          ev[0]["ability_value_status"],
                          ev[0]["ability_time_status"], ev[0]["duration_sec"]),
                         (1, 16, 910071, "OnlyShowSkillPlateAndEffect",
                          "ValueMax", "Default", 7.2))
        self.assertEqual(ev[1]["finish_time_sec"], 60.0)
        self.assertEqual((ev[1]["u32_10_raw"], ev[1]["tail_u8_raw"],
                          ev[1]["tail_f32_b_raw"]), (600000, 3, 150.25))
        self.assertEqual((ev[2]["payload_len"], ev[2]["u32_10_raw"],
                          ev[2]["activate_count"], ev[2]["start_distance_m"],
                          ev[2]["finish_distance_m"]),
                         (19, None, 1, 12.5, 13.5))
        self.assertEqual(ev[2]["event_name"], "BadStart")
        self.assertEqual((ev[3]["payload_len"], ev[3]["params_raw"],
                          ev[3]["activate_count"], ev[3]["start_distance_m"],
                          ev[3]["finish_distance_m"]),
                         (27, [1, 20, 2], 2, 100.0, 200.0))
        self.assertEqual((ev[3]["performance_count"], ev[3]["performance_status"]),
                         (20, "ValueMax"))
        v = out["validation"]
        self.assertEqual(v["event_payload_len_counts"],
                         {51: 1, 23: 1, 19: 1, 27: 1})
        self.assertEqual(v["result_skill_list_total"], 3)
        self.assertEqual(v["result_skill_flag1_count"], 1)

    def test_real_json_input_redacted_and_sorted(self):
        scenario = build_real_scenario()
        horses = []
        for frame_order in (3, 1, 2):  # array order != runner order
            horses.append({
                "frame_order": frame_order, "card_id": 100000 + frame_order,
                "chara_id": 1000, "mob_id": 0, "speed": 1000,
                "stamina": 1000, "pow": 1000, "guts": 1000, "wiz": 1000,
                "running_style": 2, "motivation": 3, "popularity": 1,
                "skill_array": [{"skill_id": 200021, "level": 1},
                                {"skill_id": 200011, "level": 1},
                                {"skill_id": 200012, "level": 1}],
                "viewer_id": "DUMMY_VIEWER", "owner_viewer_id": "DUMMY_OWNER",
                "trainer_name": "DUMMY_TRAINER",
                "owner_trainer_name": "DUMMY_OWNER_TRAINER",
                "trained_chara_id": 424242,
            })
        doc = {"data": {
                   "practice_race_id": 1,
                   "race_result_info": {
                       "race_instance_id": 1, "random_seed": 7,
                       "season": 1, "weather": 1, "ground_condition": 1,
                       "race_scenario": base64.b64encode(
                           gzip.compress(scenario)).decode(),
                       "race_horse_data_array": horses},
                   "trained_chara_array": [{
                       "trained_chara_id": 424242,
                       "owner_trained_chara_id": 434343,
                       "viewer_id": "DUMMY_VIEWER", "chara_seed": 999,
                       "succession_trained_chara_id_1": 454545}],
                   "entry_info_array": [{"entry_id": 0, "frame_order": 1}]},
               "data_headers": {"sid": "DUMMY_SID",
                                "viewer_id": "DUMMY_VIEWER"}}
        inp, blob = decoder.parse_input_json(doc)
        self.assertEqual(blob, scenario)
        self.assertEqual([r["runner_index"] for r in inp["runners"]],
                         [0, 1, 2])
        text = json.dumps(inp)
        for dummy in ("DUMMY_VIEWER", "DUMMY_OWNER", "DUMMY_TRAINER",
                      "DUMMY_SID", "424242", "434343", "454545"):
            self.assertNotIn(dummy, text)
        self.assertTrue(inp["redactions"])
        out = decoder.decode_scenario(blob, inp, "synth-json")
        self.assertEqual(out["validation"]["skill_events_not_in_input"], [])


REAL_JSON = os.environ.get("UMA_REAL_RACE_JSON")


@unittest.skipUnless(REAL_JSON and Path(REAL_JSON).exists(),
                     "set UMA_REAL_RACE_JSON to a local real capture")
class TestRealCaptureLocalOnly(unittest.TestCase):
    """Optional regression on a local real capture.  The file is
    never copied into the repo; assertions are counts only."""

    def test_real_capture_counts_and_redaction(self):
        inp, scenario = decoder._load(Path(REAL_JSON), None)
        out = decoder.decode_scenario(scenario, inp, "real-local")
        v = out["validation"]
        self.assertEqual(out["source"]["format"], "real")
        self.assertEqual((v["horse_num"], v["frame_count"],
                          v["event_count"], v["skill_event_count"]),
                         (9, 168, 623, 523))
        self.assertTrue(v["consumed_plus_trailing_equals_size"])
        self.assertEqual(v["skill_events_not_in_input"], [])
        self.assertTrue(v["result_skill_list_equals_held_minus_fired"])
        self.assertEqual(v["result_skill_list_total"], 165)

        def walk(o):
            if isinstance(o, dict):
                for k, val in o.items():
                    if decoder._is_redact_key(k):
                        self.assertIn(val, (0, None, ""))
                    walk(val)
            elif isinstance(o, list):
                for val in o:
                    walk(val)
        walk(out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
