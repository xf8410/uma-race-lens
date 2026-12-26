#!/usr/bin/env python3
"""Offline decoder for Umamusume `race_scenario` binary blobs.

Zero-dependency (stdlib only).  Decodes three layouts:

* ``story``   -- frame-major layout (storycondition_001/002,
  version 100000002): frames start at byte 36, each frame is
  ``[f32 time][horse_num * 12-byte records]`` where a record is
  ``[f32 distance][u16 lane][u16 speed][u16 hp][sbyte temptation]
  [sbyte block_front]`` (client ``RaceSimulateFrameData`` /
  ``RaceSimulateHorseFrameData`` deserialize order).  Then a
  ``[u32 0]`` section word, ``horse_num`` 31-byte result records,
  and a length-prefixed event section headed by ``[u32 0][u32 count]``.
  NOTE: replay-1.1.0 and earlier read frames from byte 40 with a
  lane-first record, which shifted every ``pos_m`` to the next
  horse (last horse got the next frame's time).  Fixed 2026-12-25
  after cross-checking the 722 client deserialize code; see
  SCHEMA-REAL-ADDENDUM.md correction note.
* ``tutorial`` -- horse-major legacy layout (tutorial_000, header word1
  is the date-like value 20181122): 24-byte header, ``horse_num``
  blocks of ``block_size`` bytes (23-byte result-like header +
  count/record-size + 8 zero bytes + 106 trajectory records of
  17 bytes + 13-byte footer), then an event section headed by
  ``[u32 count]`` with a 4-byte zero trailer.
* ``real`` -- real-race layout (first captured practice race,
  2026-12-23; version 100000005, so the result-record-size word is
  absent and frame_count/frame_size sit one word earlier than
  story): frames start at byte 32 (first horse record's distance
  field at byte 36), same frame/record layout as story.  Then a
  ``[u32 0]`` section word, ``horse_num`` u32 result-block sizes,
  ``horse_num`` variable-length result blocks (31-byte result
  record + u32 0 + u32 skill count + skill list of
  ``u32 skill_id + u8 flag_raw``), then a ``[u32 0][u32 count]``
  event section whose payloads are 51 (skill, type 3/subtype 9),
  23 or 19 bytes.  See SCHEMA-REAL-ADDENDUM.md.  Real-race JSON input
  (``data.race_result_info.race_scenario``) is also accepted; the
  input side is emitted only after recursive redaction of
  sid/viewer/trainer/owner/trained-chara identifier keys.

Evidence discipline: every field whose semantics are not established
from the samples is emitted under a ``*_raw`` name and listed in
``unknown_fields``.  Inferred scalings (speed/100, lane/10000 per client LaneAccuracy,
duration/10000) are emitted as separate ``*_inferred`` fields next to
the raw integers; nothing is silently converted.  These preset
story/tutorial races are evidence level E4 (format samples, not
ground truth for a real race) -- see SCHEMA.md.

Usage:
    python3 decoder.py SAMPLE.json [-o OUT.json]
    python3 decoder.py SAMPLE_scenario.bin [--input-json SAMPLE.json]
    python3 decoder.py --self-test
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

SCHEMA_VERSION = "replay-1.3.1"  # v5 generic non-skill tail + enum labels

# 719 metadata enum names (StandaloneSimulator.SimulateEventType).  Numeric
# ids are part of the replay wire format; Chinese explanations live in
# SCHEMA-REAL-V5.md rather than being invented in the decoder.
EVENT_TYPE_NAMES = {
    0: "Score",
    1: "ChallengeMatchPoint",
    2: "NOUSE_2",
    3: "Skill",
    4: "CompeteTop",
    5: "CompeteFight",
    6: "ReleaseConservePower",
    7: "StaminaLimitBreakBuff",
    8: "CompeteBeforeSpurt",
    9: "StaminaKeep",
    10: "SecureLead",
    11: "Performance",
    12: "RunAtFullSpeed",
    13: "LastSpurt",
    14: "Temptation",
    15: "BadStart",
}
TEMPTATION_MODE_NAMES = {
    0: "Null",
    1: "PositionSashi",
    2: "PositionSenko",
    3: "PositionNige",
    4: "Boost",
}
NO_ACTIVATE_REASON_NAMES = {
    0: "Condition",
    1: "Random",
    2: "RaceSpRule",
}
ACTIVATE_TYPE_NAMES = {0: "Null", 1: "OnlyShowSkillPlateAndEffect"}
ABILITY_VALUE_STATUS_NAMES = {0: "Default", 1: "NotValueMax", 2: "ValueMax"}
ABILITY_TIME_STATUS_NAMES = {0: "Default", 1: "NotValueMax", 2: "ValueMax"}
PERFORMANCE_STATUS_NAMES = {0: "None", 1: "ValueMaxFirst", 2: "ValueMax"}
COMMON_FINISH_TIME_EVENT_TYPES = {4, 5, 6, 7, 8, 9, 10, 13, 14}
DEFEAT_TYPE_NAMES = {
    0: "Null", 1: "Win", 2: "Lose", 3: "RunningStyleMany",
    4: "Temptaion", 5: "GutsOrder", 6: "Stamina",
    7: "LastSpurtFalse", 8: "LastSpurtTargetSpeedDec",
    9: "PassiveSkillNum", 10: "BlockFrontTime", 11: "Speed",
    12: "ProperDistance", 13: "ProperGround", 14: "Motivation",
}


class DecodeError(ValueError):
    pass


def _u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


def _i32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<i", buf, off)[0]


def _f32(buf: bytes, off: int) -> float:
    return struct.unpack_from("<f", buf, off)[0]


def _round(x: float, nd: int = 6) -> float:
    return round(float(x), nd)


# ---------------------------------------------------------------- input side

# Identifier keys that must never reach decoder output.  The first real
# capture showed the probe-side redaction missed most of these (see
# RACE-CAPTURE-FIRST.md section 6), so matching is pattern-based:
# any key mentioning a viewer id, a trainer/owner name, or a
# trained-chara id (trained_chara_id, owner_/partner_/succession_
# variants) is nulled, as are sid and the per-chara seed.
_REDACT_EXACT = {
    "sid", "viewer_id", "viewerId", "owner_viewer_id",
    "trainer_name", "owner_name", "owner_trainer_name",
    "trained_chara_id", "owner_trained_chara_id",
    "partner_trained_chara_id", "chara_seed",
}


def _is_redact_key(k) -> bool:
    if not isinstance(k, str):
        return False
    lk = k.lower()
    return (
        k in _REDACT_EXACT
        or "viewer_id" in lk or "viewerid" in lk
        or lk.endswith("trainer_name") or lk == "owner_name"
        or "trained_chara_id" in lk
    )


def _redact(obj, redactions: list, path: str = ""):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if _is_redact_key(k) and v not in (0, None, ""):
                redactions.append(f"{path}/{k}")
                out[k] = None
            else:
                out[k] = _redact(v, redactions, f"{path}/{k}")
        return out
    if isinstance(obj, list):
        return [_redact(v, redactions, path) for v in obj]
    return obj


def parse_serializedparam(doc: dict) -> tuple[dict, bytes]:
    """Extract (normalised input, scenario bytes) from a decrypted
    RaceSerializedParam JSON document (``{bundle, objects:[...]}``)."""
    data = None
    for obj in doc.get("objects", []):
        d = obj.get("data", {})
        if "race_scenario" in d:
            data = d
            break
    if data is None:
        raise DecodeError("no object with race_scenario in JSON document")
    scenario = gzip.decompress(base64.b64decode(data["race_scenario"]))
    redactions: list = []
    horses = data.get("race_horse_data", {}).get("Array", [])
    runners = []
    for i, h in enumerate(horses):
        runners.append({
            "runner_index": i,
            "card_id": h.get("card_id"),
            "chara_id": h.get("CharaId"),
            "mob_id": h.get("MobId"),
            "frame_order": h.get("FrameOrder"),
            "is_user": h.get("is_user"),
            "stats": {
                "speed": h.get("speed"), "stamina": h.get("stamina"),
                "power": h.get("pow"), "guts": h.get("guts"),
                "wiz": h.get("wiz"),
            },
            "running_style": h.get("running_style"),
            "motivation": h.get("Motivation"),
            "popularity": h.get("Popularity"),
            "skills": h.get("skill_array", {}).get("Array", []),
            "raw": _redact(h, redactions, f"race_horse_data[{i}]"),
        })
    inp = {
        "race_instance_id": data.get("race_instance_id"),
        "random_seed": data.get("random_seed"),
        "race_track_variation_id": data.get("race_track_variation_id"),
        "season": data.get("season"),
        "weather": data.get("weather"),
        "ground_condition": data.get("ground_condition"),
        "race_horse_num_raw": data.get("race_horse_num"),
        "ignore_horse_number_array": data.get(
            "ignore_horse_number_array", {}).get("Array", []),
        "runners": runners,
        "redactions": redactions,
    }
    return inp, scenario


def parse_race_result(doc: dict) -> tuple[dict, bytes]:
    """Extract (normalised input, scenario bytes) from a real-race
    response JSON (``data.race_result_info.{race_scenario,
    race_horse_data_array}`` + ``data.trained_chara_array``).

    runner_index = frame_order - 1 (verified on the first real
    capture: skill events match held skills under this mapping, not
    under array order).  ``data_headers`` (sid/viewer) and
    ``practice_partner_owner_info_array`` (owner names/ids) are
    excluded entirely; everything emitted passes through _redact.
    """
    data = doc.get("data", {})
    rri = data.get("race_result_info", {})
    if "race_scenario" not in rri:
        raise DecodeError("no data.race_result_info.race_scenario in JSON")
    scenario = gzip.decompress(base64.b64decode(rri["race_scenario"]))
    redactions: list = []
    horses = rri.get("race_horse_data_array", [])
    orders = [h.get("frame_order") for h in horses]
    if sorted(o for o in orders if isinstance(o, int)) == \
            list(range(1, len(horses) + 1)):
        horses = sorted(horses, key=lambda h: h["frame_order"])
    # Match trained_chara entries to horses internally by id; the id
    # itself is redacted from all output.
    trained_by_id = {}
    for t in data.get("trained_chara_array", []):
        if t.get("trained_chara_id") not in (0, None):
            trained_by_id[t["trained_chara_id"]] = t
    runners = []
    for i, h in enumerate(horses):
        frame_order = h.get("frame_order")
        runner = {
            "runner_index": (frame_order - 1
                             if isinstance(frame_order, int) else i),
            "card_id": h.get("card_id"),
            "chara_id": h.get("chara_id", h.get("CharaId")),
            "mob_id": h.get("mob_id", h.get("MobId")),
            "frame_order": frame_order,
            "is_user": h.get("is_user"),
            "stats": {
                "speed": h.get("speed"), "stamina": h.get("stamina"),
                "power": h.get("pow", h.get("power")),
                "guts": h.get("guts"), "wiz": h.get("wiz"),
            },
            "running_style": h.get("running_style"),
            "motivation": h.get("motivation", h.get("Motivation")),
            "popularity": h.get("popularity", h.get("Popularity")),
            "skills": h.get("skill_array", []),
            "raw": _redact(h, redactions, f"race_horse_data_array[{i}]"),
        }
        trained = trained_by_id.get(h.get("trained_chara_id"))
        if trained is not None:
            runner["trained_chara_raw"] = _redact(
                trained, redactions, f"trained_chara_array[runner{i}]")
        runners.append(runner)
    inp = {
        "race_instance_id": rri.get("race_instance_id"),
        "random_seed": rri.get("random_seed"),
        "race_track_variation_id": rri.get("race_track_variation_id"),
        "season": rri.get("season"),
        "weather": rri.get("weather"),
        "ground_condition": rri.get("ground_condition"),
        "practice_race_id": data.get("practice_race_id"),
        "entry_info_array": _redact(
            data.get("entry_info_array", []), redactions, "entry_info"),
        "runners": runners,
        "redactions": redactions,
        "excluded_sections": [
            "data_headers",
            "data.practice_partner_owner_info_array",
        ],
    }
    return inp, scenario


def parse_input_json(doc: dict) -> tuple[dict, bytes]:
    """Dispatch on JSON shape: real-race response or serializedparam."""
    if isinstance(doc.get("data"), dict) and \
            "race_result_info" in doc["data"]:
        return parse_race_result(doc)
    return parse_serializedparam(doc)


# ------------------------------------------------------------------- events

def _parse_events(buf: bytes, off: int, count: int) -> tuple[list, int]:
    """Length-prefixed event records: [u16 payload_len][payload].

    Common head:
      +0  f32  time_sec
      +4  u8   type_raw (719 SimulateEventType)
      +5  u8   param_count
      +6  i32  param[param_count], param[0] = runner_index

    v5 records append ``[u8 activate_count][f32 start][f32 finish]``
    after the *complete* parameter array.  Consequently the tail offset is
    ``6 + 4 * param_count``; it is not fixed at 14.  The latter only happens
    to be right for two-parameter events.  v5 payload size is therefore
    ``15 + 4 * param_count`` (19/23/27 for non-skill and 51 for skill).
    Older story/tutorial records end after the parameter array.
    """
    events = []
    for idx in range(count):
        if off + 2 > len(buf):
            raise DecodeError(f"event {idx}: truncated length prefix")
        ln = struct.unpack_from("<H", buf, off)[0]
        payload = buf[off + 2: off + 2 + ln]
        if len(payload) != ln:
            raise DecodeError(f"event {idx}: truncated payload")
        if ln < 6:
            raise DecodeError(f"event {idx}: payload shorter than common head")
        param_count = payload[5]
        params_end = 6 + 4 * param_count
        if params_end > ln:
            raise DecodeError(f"event {idx}: truncated parameter array")
        params = list(struct.unpack_from(
            "<" + "i" * param_count, payload, 6)) if param_count else []
        is_v5 = ln == params_end + 9
        type_raw = payload[4]
        ev = {
            "event_index": idx,
            "payload_len": ln,
            "time_sec": _round(_f32(payload, 0)),
            "type_raw": type_raw,
            "event_name": EVENT_TYPE_NAMES.get(type_raw),
            "param_count": param_count,
            "subtype_raw": param_count,  # backwards-compatible alias
            "runner_index": params[0] if params else None,
            "params_raw": params,
            "skill_id": None,
            "duration_raw": None,
            "duration_sec": None,
            "duration_sec_inferred": None,  # backwards-compatible alias
            "skill_detail_index": None,
            "target_flags": None,
            "target_runner_indices_derived": None,
            "caller_skill_id": None,
            "activate_type": None,
            "ability_value_status": None,
            "ability_time_status": None,
            "finish_time_raw": None,
            "finish_time_sec": None,
            "performance_count": None,
            "performance_status": None,
            "mid_raw": None,
            "flags_raw": None,
            "extra_raw": None,
            "u32_10_raw": None,
            "u32_26_raw": None,
            "u32_30_raw": None,
            "u32_34_raw": None,
            "u32_38_raw": None,
            "tail_u8_raw": None,
            "tail_f32_a_raw": None,
            "tail_f32_b_raw": None,
            "activate_count": None,
            "start_distance_m": None,
            "finish_distance_m": None,
            "payload_hex": payload.hex(),
        }
        if type_raw == 3 and ln >= 26 and param_count >= 5:
            dur = _i32(payload, 14)
            ev["skill_id"] = _u32(payload, 10)
            ev["duration_raw"] = dur
            ev["duration_sec"] = ev["duration_sec_inferred"] = (
                _round(dur / 10000.0) if dur >= 0 else None)
            ev["mid_raw"] = ev["skill_detail_index"] = _u32(payload, 18)
            ev["flags_raw"] = ev["target_flags"] = _u32(payload, 22)
            ev["target_runner_indices_derived"] = [
                bit for bit in range(32) if ev["target_flags"] & (1 << bit)]
            if ln >= 30:
                ev["extra_raw"] = _i32(payload, 26)
            if param_count >= 9 and ln >= 42:
                ev["u32_26_raw"] = _u32(payload, 26)
                ev["activate_type"] = ACTIVATE_TYPE_NAMES.get(
                    ev["u32_26_raw"], ev["u32_26_raw"])
                ev["u32_30_raw"] = ev["caller_skill_id"] = _u32(payload, 30)
                ev["u32_34_raw"] = _u32(payload, 34)
                ev["ability_value_status"] = ABILITY_VALUE_STATUS_NAMES.get(
                    ev["u32_34_raw"], ev["u32_34_raw"])
                ev["u32_38_raw"] = _u32(payload, 38)
                ev["ability_time_status"] = ABILITY_TIME_STATUS_NAMES.get(
                    ev["u32_38_raw"], ev["u32_38_raw"])
        elif param_count >= 2:
            # Second parameter for non-skill records.  A one-parameter
            # BadStart record has no u32_10 parameter: byte 10 is its tail.
            ev["u32_10_raw"] = _u32(payload, 10)
        if type_raw in COMMON_FINISH_TIME_EVENT_TYPES and param_count >= 2:
            ev["finish_time_raw"] = params[1]
            ev["finish_time_sec"] = _round(params[1] / 10000.0)
        elif type_raw == 11 and param_count >= 3:
            ev["performance_count"] = params[1]
            ev["performance_status"] = PERFORMANCE_STATUS_NAMES.get(
                params[2], params[2])
        if is_v5:
            tail = params_end
            ev["tail_u8_raw"] = ev["activate_count"] = payload[tail]
            ev["tail_f32_a_raw"] = ev["start_distance_m"] = _round(
                _f32(payload, tail + 1))
            ev["tail_f32_b_raw"] = ev["finish_distance_m"] = _round(
                _f32(payload, tail + 5))
        events.append(ev)
        off += 2 + ln
    return events, off


def _horse_state(lane, speed, hp, e_raw, blocked_by, pos_m):
    return {
        "pos_m": _round(pos_m) if pos_m is not None else None,
        "speed_raw": speed,
        "speed_mps_inferred": _round(speed / 100.0),
        "lane_raw": lane,
        "lane_inferred": _round(lane / 10000.0),
        # deprecated alias kept for output compatibility; the
        # client scaling is /10000 (LaneAccuracy), not metres/1000
        "lane_m_inferred": _round(lane / 10000.0),
        "hp_raw": hp,
        "e_raw": e_raw,
        "temptation_mode_raw": e_raw,
        "temptation_mode": TEMPTATION_MODE_NAMES.get(e_raw),
        "blocked_by_raw": blocked_by,
        "block_front_horse_index": blocked_by,
    }


def _add_orders(frames: list) -> None:
    """Derived running order (1-based) from pos_m."""
    for fr in frames:
        ranked = sorted(
            (h for h in fr["horses"] if h["pos_m"] is not None),
            key=lambda h: -h["pos_m"])
        for i, h in enumerate(ranked):
            h["order_derived"] = i + 1
        for h in fr["horses"]:
            h.setdefault("order_derived", None)


# -------------------------------------------------------------- story layout

def _result_record(r: bytes, k: int) -> dict:
    """31-byte result record shared by story and real layouts."""
    return {
        "runner_index": k,
        "rank0": _u32(r, 0),
        "finish_time_display_sec": _round(_f32(r, 4)),
        "gap_to_ahead_display_sec": _round(_f32(r, 8)),
        # 722 RaceSimulateHorseResultData names; *_raw aliases kept
        "start_delay_time_sec": _round(_f32(r, 12)),
        "c_f32_raw": _round(_f32(r, 12)),
        "guts_order": r[16], "x_raw": r[16],
        "wiz_order": r[17], "y_raw": r[17],
        "last_spurt_start_distance_m": _round(_f32(r, 18)),
        "d_f32_raw": _round(_f32(r, 18)),
        "running_style": r[22],
        "defeat_raw": _i32(r, 23), "q_raw": _u32(r, 23),
        "defeat_type": DEFEAT_TYPE_NAMES.get(_i32(r, 23)),
        "finish_time_sim_sec": _round(_f32(r, 27)),
    }


def _frame_horses(buf: bytes, off: int, n: int, rec: int):
    """Parse n 12-byte horse records at off.

    Record layout (client RaceSimulateHorseFrameData.Deserialize):
    [f32 distance][u16 lane][u16 speed][u16 hp][sbyte temptation]
    [sbyte block_front].  Every horse including the last has a real
    distance; frame time is the f32 before the records."""
    horses = []
    for h in range(n):
        r = buf[off + h * rec: off + (h + 1) * rec]
        pos = _f32(r, 0)
        lane, speed, hp = struct.unpack_from("<HHH", r, 4)
        e_raw, blocked = struct.unpack_from("<bb", r, 10)
        state = _horse_state(lane, speed, hp, e_raw, blocked, pos)
        state["runner_index"] = h
        horses.append(state)
    return horses



def _decode_story(buf: bytes) -> dict:
    if len(buf) < 40:
        raise DecodeError("story layout: buffer shorter than 40-byte header")
    words = [_u32(buf, i * 4) for i in range(10)]
    header = {
        "word0_raw": words[0],
        "word1_raw": words[1],
        "word2_f32_raw": _round(_f32(buf, 8)),
        "horse_num": words[3],
        "frame_horse_record_size": words[4],
        "result_record_size": words[5],
        "word6_raw": words[6],
        "frame_count": words[7],
        "frame_size": words[8],
        "frame0_time_sec": _round(_f32(buf, 36)),
    }
    n, rec, rsz = words[3], words[4], words[5]
    fcount, fsize = words[7], words[8]
    if rec != 12 or rsz != 31 or fsize != 4 + n * rec:
        raise DecodeError(
            f"story layout: unexpected sizes rec={rec} result={rsz} "
            f"frame_size={fsize} horse_num={n}")
    # [u32 header_len=4][version][f32 diff_max][horse_num][12]
    # [result_record_size][u32 0][frame_count][frame_size] = 36 B;
    # first frame time at 36, first horse distance at 40.
    frames_off = 36
    # result section: [u32 0][n * result records]
    results_off = frames_off + fcount * fsize + 4
    events_off = results_off + n * rsz
    if events_off + 8 > len(buf):
        raise DecodeError("story layout: truncated before event section")

    frames = []
    for fi in range(fcount):
        off = frames_off + fi * fsize
        frames.append({
            "frame_index": fi,
            "time_sec": _round(_f32(buf, off)),
            "is_sentinel": False,
            "frame_header_f32_raw": None,
            "frame_tail_f32_raw": None,
            "horses": _frame_horses(buf, off + 4, n, rec),
        })
    _add_orders(frames)

    results = [_result_record(
        buf[results_off + k * rsz: results_off + (k + 1) * rsz], k)
        for k in range(n)]

    ev_head0, ev_count = _u32(buf, events_off), _u32(buf, events_off + 4)
    events, end = _parse_events(buf, events_off + 8, ev_count)
    return {
        "format": "story",
        "header": header,
        "frames": frames,
        "results": results,
        "events": events,
        "event_section_header_raw": [ev_head0, ev_count],
        "consumed_bytes": end,
        "trailing_bytes": len(buf) - end,
    }


# --------------------------------------------------------------- real layout

def _decode_real(buf: bytes) -> dict:
    """Real-race layout (word1=100000005, word5=0).

    Header 32 B: [4][100000005][f32][horse_num][12][0][frame_count]
    [frame_size] -- frame_count/frame_size one word earlier than
    story because there is no result-record-size word (result
    blocks are variable-length, sizes listed in the result
    section).  Frame = [f32 time][horse_num*12 B records], records
    distance-first (see _frame_horses).  Result section =
    [u32 0][horse_num * u32 block_size] + horse_num blocks of
    [31 B result record][f32 run_up_time_raw][u32 skill_count]
    [skill_count * (u32 skill_id + u8 no_activate_reason)].
    On the first real sample the per-runner skill list equals
    held-minus-fired skill ids exactly; flag_raw semantics unknown
    (it is NOT a fired marker -- fired skills are absent from the
    list).  Event section = [u32 0][u32 count] + records.
    """
    if len(buf) < 40:
        raise DecodeError("real layout: buffer shorter than 40-byte header")
    words = [_u32(buf, i * 4) for i in range(10)]
    header = {
        "word0_raw": words[0],
        "word1_raw": words[1],
        "word2_f32_raw": _round(_f32(buf, 8)),
        "horse_num": words[3],
        "frame_horse_record_size": words[4],
        "word5_raw": words[5],
        "frame_count": words[6],
        "frame_size": words[7],
        "frame0_time_sec": _round(_f32(buf, 32)),
    }
    n, rec = words[3], words[4]
    fcount, fsize = words[6], words[7]
    if rec != 12 or fsize != n * rec + 4 or n == 0:
        raise DecodeError(
            f"real layout: unexpected sizes rec={rec} "
            f"frame_size={fsize} horse_num={n}")
    frames_off = 32
    results_off = frames_off + fcount * fsize
    if results_off + 4 + n * 4 > len(buf):
        raise DecodeError("real layout: truncated before result section")

    frames = []
    for fi in range(fcount):
        off = frames_off + fi * fsize
        frames.append({
            "frame_index": fi,
            "time_sec": _round(_f32(buf, off)),
            "is_sentinel": False,
            "frame_header_f32_raw": None,
            "frame_tail_f32_raw": None,
            "horses": _frame_horses(buf, off + 4, n, rec),
        })
    _add_orders(frames)

    # [u32 0][n * u32 block_size]; block sizes validated below by
    # exact consumption of each variable-length result block.
    section_word = _u32(buf, results_off)
    block_sizes = [_u32(buf, results_off + 4 + i * 4) for i in range(n)]
    prefix = [section_word] + block_sizes
    off = results_off + 4 + n * 4
    results = []
    for k in range(n):
        if off + 39 > len(buf):
            raise DecodeError(f"real layout: result block {k} truncated")
        result = _result_record(buf[off: off + 31], k)
        result["run_up_time_raw_sec"] = _round(_f32(buf, off + 31))  # f32 RunUpTimeRaw, not u32 zero
        result["result_block_zero_raw"] = _u32(buf, off + 31)  # deprecated alias
        skill_count = _u32(buf, off + 35)
        off += 39
        if off + skill_count * 5 > len(buf):
            raise DecodeError(
                f"real layout: result block {k} skill list truncated")
        skills = []
        for _ in range(skill_count):
            skills.append({"skill_id": _u32(buf, off),
                           "reason_byte_raw": buf[off + 4],
                           "reason": NO_ACTIVATE_REASON_NAMES.get(buf[off + 4]),
                           "flag_raw": buf[off + 4]})  # alias
            off += 5
        if block_sizes[k] != 39 + skill_count * 5:
            raise DecodeError(
                f"real layout: result block {k} size "
                f"{block_sizes[k]} != {39 + skill_count * 5}")
        result["no_activate_skill_list"] = skills  # v5 NoActivateSkillArray
        result["result_skill_list"] = skills  # alias
        results.append(result)

    if off + 8 > len(buf):
        raise DecodeError("real layout: truncated before event section")
    ev_head0, ev_count = _u32(buf, off), _u32(buf, off + 4)
    events, end = _parse_events(buf, off + 8, ev_count)
    return {
        "format": "real",
        "header": header,
        "frames": frames,
        "results": results,
        "events": events,
        "event_section_header_raw": [ev_head0, ev_count],
        "result_section_prefix_u32_raw": prefix,
        "consumed_bytes": end,
        "trailing_bytes": len(buf) - end,
    }


# ----------------------------------------------------------- tutorial layout

def _decode_tutorial(buf: bytes) -> dict:
    if len(buf) < 24:
        raise DecodeError("tutorial layout: buffer shorter than header")
    words = [_u32(buf, i * 4) for i in range(6)]
    header = {
        "word0_raw": words[0],
        "word1_raw": words[1],
        "word2_f32_raw": _round(_f32(buf, 8)),
        "horse_num": words[3],
        "horse_block_size": words[4],
        "word5_raw": words[5],
    }
    n, block = words[3], words[4]
    blocks_off = 24
    events_off = blocks_off + n * block
    if events_off + 4 > len(buf):
        raise DecodeError("tutorial layout: truncated before event section")

    per_horse = []   # list of (result_dict, [trajectory records])
    for k in range(n):
        blk = blocks_off + k * block
        hdr = buf[blk: blk + 39]
        result = {
            "runner_index": k,
            "rank0": None,  # not stored; derived below from display time
            "finish_time_display_sec": _round(_f32(hdr, 0)),
            "gap_to_ahead_display_sec": _round(_f32(hdr, 4)),
            "c_f32_raw": _round(_f32(hdr, 8)),
            "x_raw": hdr[12],
            "y_raw": hdr[13],
            "d_f32_raw": _round(_f32(hdr, 14)),
            "running_style": hdr[18],
            "q_raw": _u32(hdr, 19),
            "finish_time_sim_sec": None,  # not stored in this layout
            "trajectory_count_raw": _u32(hdr, 23),
            "trajectory_record_size_raw": _u32(hdr, 27),
            "header_zero_bytes_hex": hdr[31:39].hex(),
        }
        cnt, rsz = result["trajectory_count_raw"], \
            result["trajectory_record_size_raw"]
        if rsz != 17:
            raise DecodeError(f"tutorial layout: record size {rsz} != 17")
        # Observed: cnt == stored_records + 1; the remaining 13 bytes
        # of the block are a footer (final lane/speed/hp + unknown u32).
        stored = cnt - 1
        recs = []
        for i in range(stored):
            r = buf[blk + 39 + i * rsz: blk + 39 + (i + 1) * rsz]
            lane, speed, hp = struct.unpack_from("<HHH", r, 0)
            recs.append({
                "time_sec": _round(_f32(r, 9)),
                "state": _horse_state(
                    lane, speed, hp, r[7],
                    struct.unpack_from("<b", r, 8)[0], _f32(r, 13)),
                "byte6_raw": struct.unpack_from("<b", r, 6)[0],
            })
        footer = buf[blk + 39 + stored * rsz: blk + block]
        result["footer_hex"] = footer.hex()
        result["footer_u32_raw"] = (
            _u32(footer, 9) if len(footer) >= 13 else None)
        per_horse.append((result, recs))

    # rank derived from display finish time (b field is the gap to the
    # horse ahead; winner has b == -1 in this layout, 0 in story layout)
    order = sorted(range(n),
                   key=lambda k: per_horse[k][0]["finish_time_display_sec"])
    for rank, k in enumerate(order):
        per_horse[k][0]["rank0_derived"] = rank

    frame_count = len(per_horse[0][1]) if per_horse else 0
    frames = []
    for fi in range(frame_count):
        horses = []
        for k in range(n):
            st = dict(per_horse[k][1][fi]["state"])
            st["runner_index"] = k
            st["byte6_raw"] = per_horse[k][1][fi]["byte6_raw"]
            horses.append(st)
        frames.append({
            "frame_index": fi,
            "time_sec": per_horse[0][1][fi]["time_sec"],
            "is_sentinel": False,
            "frame_header_f32_raw": None,
            "frame_tail_f32_raw": None,
            "horses": horses,
        })
    _add_orders(frames)

    ev_count = _u32(buf, events_off)
    events, end = _parse_events(buf, events_off + 4, ev_count)
    return {
        "format": "tutorial",
        "header": header,
        "frames": frames,
        "results": [r for r, _ in per_horse],
        "events": events,
        "event_section_header_raw": [ev_count],
        "consumed_bytes": end,
        "trailing_bytes": len(buf) - end,
        "trailing_hex": buf[end:].hex(),
    }


# ------------------------------------------------------------------ dispatch

def decode_scenario(buf: bytes, inp: dict | None = None,
                    source_name: str | None = None) -> dict:
    """Decode a race_scenario blob; layout is auto-detected and then
    fully validated (consumed bytes must account for the whole file,
    apart from the tutorial layout's 4-byte zero trailer)."""
    if len(buf) < 24:
        raise DecodeError("scenario blob too short")
    word1, word4, word5 = _u32(buf, 4), _u32(buf, 16), _u32(buf, 20)
    # Story: word4 = 12 (frame horse record size), word5 = 31.
    # Real: word1 = 100000005, word4 = 12, word5 = 0.
    # Tutorial: word4 = horse block size (1854), word5 = 12.
    if word4 == 12 and word5 == 31:
        decoded = _decode_story(buf)
    elif word4 == 12 and word5 == 0 and word1 == 100000005:
        decoded = _decode_real(buf)
    elif word5 == 12 and word4 > 100:
        decoded = _decode_tutorial(buf)
    else:
        raise DecodeError(
            f"unrecognised scenario layout: word1={word1} "
            f"word4={word4} word5={word5}")
    if decoded["trailing_bytes"] not in (0, 4):
        raise DecodeError(
            f"trailing bytes {decoded['trailing_bytes']} after event section")

    is_real = decoded["format"] == "real"
    if is_real:
        # RaceSimulateDataHeader / RaceSimulateData.Deserialize v5 names.
        decoded["header"]["header_length"] = decoded["header"]["word0_raw"]
        decoded["header"]["sim_version"] = decoded["header"]["word1_raw"]
        decoded["header"]["distance_diff_max"] = decoded["header"]["word2_f32_raw"]
    out = {
        "schema_version": SCHEMA_VERSION,
        "evidence_level": "real" if is_real else "E4",
        "evidence_note": (
            "Real-race capture; layout reverse-engineered from the "
            "first captured sample (2026-12-23), unknown fields kept "
            "raw. Input side redacted (see input.redactions)."
            if is_real else
            "Preset story/tutorial race from CDN asset; format sample "
            "only, not a real-race ground truth."),
        "source": {
            "name": source_name,
            "scenario_size": len(buf),
            "scenario_sha256": hashlib.sha256(buf).hexdigest(),
            "format": decoded["format"],
        },
        "header": decoded["header"],
        "input": inp,
        "frames": decoded["frames"],
        "events": decoded["events"],
        "results": decoded["results"],
        "event_section_header_raw": decoded["event_section_header_raw"],
        "consumed_bytes": decoded["consumed_bytes"],
        "trailing_bytes": decoded["trailing_bytes"],
        "missing_fields": _missing_fields(decoded),
        "unknown_fields": _unknown_fields(decoded["format"]),
    }
    if "trailing_hex" in decoded:
        out["trailing_hex"] = decoded["trailing_hex"]
    if "result_section_prefix_u32_raw" in decoded:
        out["result_section_prefix_u32_raw"] = \
            decoded["result_section_prefix_u32_raw"]
    out["validation"] = validate(out)
    return out


def _missing_fields(decoded: dict) -> list:
    missing = [
        {"field": "course_id/distance_m",
         "reason": "not present in scenario header or serializedparam; "
                   "distance only inferred from pos/result magnitudes"},
        {"field": "frames.target_speed/mode/phase",
         "reason": "no such field identified in frame records"},
    ]
    if decoded["format"] not in ("story", "real"):
        missing.append({
            "field": "results.finish_time_sim_sec / results.rank0",
            "reason": "not stored in tutorial layout; rank derived "
                      "from display finish time"})
    return missing


def _unknown_fields(fmt: str) -> list:
    common = [
        "frames.horses[].hp_raw (HP value; maximum HP is not stored)",
        "results.guts_order/wiz_order (ordering/tie convention not yet "
        "established from data)",
        "events.target_runner_indices_derived (bit-to-runner mapping is "
        "inferred from the 9-horse bitmask distribution)",
    ]
    if fmt == "story":
        common += ["header.word6_raw",
                   "events.extra_raw (6-param skill events only)"]
    elif fmt == "real":
        common += [
            "header.word5_raw (reserved/padding in v5)",
            "result_section_prefix_u32_raw ([u32 0] + per-horse "
            "result block sizes)",
        ]
    else:
        common += ["header.word5_raw", "results.footer_u32_raw",
                   "frames.horses[].byte6_raw (always -1 in sample)"]
    return common


def validate(out: dict) -> dict:
    """Structural self-checks; returns counts, never raises."""
    frames, events, results = out["frames"], out["events"], out["results"]
    times = [f["time_sec"] for f in frames if f["time_sec"] is not None]
    pos_mono = True
    n = len(results)
    for h in range(n):
        seq = [f["horses"][h]["pos_m"] for f in frames
               if f["horses"][h]["pos_m"] is not None]
        if any(seq[i + 1] < seq[i] - 1e-6 for i in range(len(seq) - 1)):
            pos_mono = False
    skill_bad = []
    if out.get("input"):
        runners = out["input"]["runners"]
        for ev in events:
            if ev["skill_id"] is not None and ev["runner_index"] is not None \
                    and ev["runner_index"] < len(runners):
                owned = [s["skill_id"]
                         for s in runners[ev["runner_index"]]["skills"]]
                if owned and ev["skill_id"] not in owned:
                    skill_bad.append([ev["runner_index"], ev["skill_id"]])
    result_skills = [r.get("result_skill_list") for r in results]
    held_minus_fired = None
    held_minus_fired_subset = None
    no_activate_unexpected = 0
    no_activate_unexpected_fired = 0
    no_activate_not_held = 0
    no_activate_omitted = 0
    if out.get("input") and all(v is not None for v in result_skills):
        fired = {}
        for ev in events:
            if ev["skill_id"] is not None:
                fired.setdefault(ev["runner_index"], set()).add(
                    ev["skill_id"])
        comparisons = []
        subsets = []
        for r in out["input"]["runners"]:
            idx = r["runner_index"]
            if idx >= len(result_skills):
                continue
            held = {s["skill_id"] for s in r["skills"]}
            expected = held - fired.get(idx, set())
            recorded = {s["skill_id"] for s in result_skills[idx]}
            comparisons.append(recorded == expected)
            subsets.append(recorded <= expected)
            no_activate_unexpected += len(recorded - expected)
            no_activate_unexpected_fired += len(
                recorded & fired.get(idx, set()))
            no_activate_not_held += len(recorded - held)
            no_activate_omitted += len(expected - recorded)
        held_minus_fired = all(comparisons)
        held_minus_fired_subset = all(subsets)
    payload_lens = {}
    for ev in events:
        payload_lens[ev["payload_len"]] = \
            payload_lens.get(ev["payload_len"], 0) + 1
    return {
        "event_payload_len_counts": payload_lens,
        "result_skill_list_total": sum(
            len(v) for v in result_skills if v is not None),
        "result_skill_flag1_count": sum(
            1 for v in result_skills if v for s in v if s["flag_raw"]),
        "result_skill_list_equals_held_minus_fired": held_minus_fired,
        "result_skill_list_subset_held_minus_fired": held_minus_fired_subset,
        "no_activate_unexpected_count": no_activate_unexpected,
        "no_activate_unexpected_fired_count": no_activate_unexpected_fired,
        "no_activate_not_held_count": no_activate_not_held,
        "no_activate_omitted_vs_held_minus_fired_count": no_activate_omitted,
        "frame_count": len(frames),
        "horse_num": n,
        "event_count": len(events),
        "skill_event_count": sum(1 for e in events
                                 if e["skill_id"] is not None),
        "time_monotonic": all(times[i + 1] >= times[i]
                              for i in range(len(times) - 1)),
        "pos_monotonic_per_horse": pos_mono,
        "consumed_plus_trailing_equals_size":
            out["consumed_bytes"] + out["trailing_bytes"]
            == out["source"]["scenario_size"],
        "skill_events_not_in_input": skill_bad,
        "max_pos_m": max((h["pos_m"] for f in frames for h in f["horses"]
                          if h["pos_m"] is not None), default=None),
    }


# ----------------------------------------------------------------------- CLI

def _load(path: Path, input_json: Path | None):
    inp, scenario = None, None
    if path.suffix == ".json":
        inp, scenario = parse_input_json(
            json.loads(path.read_text(encoding="utf-8")))
    else:
        scenario = path.read_bytes()
        if input_json is not None:
            inp, from_json = parse_input_json(
                json.loads(input_json.read_text(encoding="utf-8")))
            if from_json != scenario:
                raise DecodeError(
                    "scenario bytes in --input-json differ from .bin file")
    return inp, scenario


def self_test(sample_dir: Path) -> int:
    names = [
        "ast_race_serializedparam_storycondition_001",
        "ast_race_serializedparam_storycondition_002",
        "ast_race_serializedparam_tutorial_000",
    ]
    required = [sample_dir / f"{name}{ext}" for name in names
                for ext in (".json", "_scenario.bin")]
    if not all(path.is_file() for path in required):
        print("SELF-TEST SKIP: external privacy-sensitive samples are absent; "
              "run test_decoder.py for synthetic tests")
        return 0
    ok = True
    for name in names:
        inp, scenario = _load(sample_dir / f"{name}.json", None)
        bin_bytes = (sample_dir / f"{name}_scenario.bin").read_bytes()
        assert scenario == bin_bytes, f"{name}: json scenario != .bin"
        out = decode_scenario(scenario, inp, name)
        v = out["validation"]
        checks = {
            "consumed": v["consumed_plus_trailing_equals_size"],
            "time_monotonic": v["time_monotonic"],
            "pos_monotonic": v["pos_monotonic_per_horse"],
            "skill_crosscheck": v["skill_events_not_in_input"] == [],
            "horses_14": v["horse_num"] == 14,
        }
        print(name, out["source"]["format"], v, checks)
        ok = ok and all(checks.values())
    print("SELF-TEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("input", nargs="?", type=Path,
                    help="serializedparam .json or scenario .bin")
    ap.add_argument("--input-json", type=Path, default=None,
                    help="serializedparam .json paired with a .bin input")
    ap.add_argument("-o", "--output", type=Path, default=None)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sample-dir", type=Path,
                    default=Path(__file__).resolve().parent.parent
                    / "data" / "cdn-extra")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test(args.sample_dir)
    if args.input is None:
        ap.error("input is required unless --self-test")
    inp, scenario = _load(args.input, args.input_json)
    out = decode_scenario(scenario, inp, args.input.name)
    text = json.dumps(out, ensure_ascii=False, indent=1)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.output} "
              f"({out['source']['format']}, "
              f"{out['validation']['frame_count']} frames, "
              f"{out['validation']['event_count']} events)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
