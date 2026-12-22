#!/usr/bin/env python3
"""Offline decoder for Umamusume `race_scenario` binary blobs.

Zero-dependency (stdlib only).  Decodes the two layouts observed in the
three preset samples under ``data/cdn-extra/``:

* ``story``   -- frame-major layout (storycondition_001/002):
  40-byte header, ``frame_count`` frames of ``4 + horse_num*12`` bytes,
  ``horse_num`` 31-byte result records, then a length-prefixed event
  section headed by ``[u32 0][u32 count]``.
* ``tutorial`` -- horse-major legacy layout (tutorial_000, header word1
  is the date-like value 20181122): 24-byte header, ``horse_num``
  blocks of ``block_size`` bytes (23-byte result-like header +
  count/record-size + 8 zero bytes + 106 trajectory records of
  17 bytes + 13-byte footer), then an event section headed by
  ``[u32 count]`` with a 4-byte zero trailer.

Evidence discipline: every field whose semantics are not established
from the samples is emitted under a ``*_raw`` name and listed in
``unknown_fields``.  Inferred scalings (speed/100, lane/1000,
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

SCHEMA_VERSION = "replay-1.0.0"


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

_REDACT_KEYS = {"viewer_id", "viewerId", "sid"}


def _redact(obj, redactions: list, path: str = ""):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in _REDACT_KEYS and v not in (0, None, ""):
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


# ------------------------------------------------------------------- events

def _parse_events(buf: bytes, off: int, count: int) -> tuple[list, int]:
    """Length-prefixed event records: [u16 payload_len][payload].

    Payload layout (observed lengths 26 and 10):
      +0  f32  time_sec (simulation seconds; 0 for pre-race skills)
      +4  u8   type_raw      (3 = skill, 4/5 = unknown non-skill)
      +5  u8   subtype_raw   (5 for skill, 1 for type 4/5)
      +6  u32  runner_index
      -- only when payload_len == 26:
      +10 u32  skill_id
      +14 i32  duration_raw  (-1, 0, 29999, 45000, 59999, 75000,
                              50280, 125000, 187500 in samples; /10000 s inferred)
      +18 u32  mid_raw       (always 0 in samples)
      +22 u32  flags_raw     (mostly powers of two; semantics unknown)
    """
    events = []
    for idx in range(count):
        if off + 2 > len(buf):
            raise DecodeError(f"event {idx}: truncated length prefix")
        ln = struct.unpack_from("<H", buf, off)[0]
        payload = buf[off + 2: off + 2 + ln]
        if len(payload) != ln:
            raise DecodeError(f"event {idx}: truncated payload")
        ev = {
            "event_index": idx,
            "payload_len": ln,
            "time_sec": _round(_f32(payload, 0)) if ln >= 4 else None,
            "type_raw": payload[4] if ln > 4 else None,
            "subtype_raw": payload[5] if ln > 5 else None,
            "runner_index": _u32(payload, 6) if ln >= 10 else None,
            "skill_id": None,
            "duration_raw": None,
            "duration_sec_inferred": None,
            "mid_raw": None,
            "flags_raw": None,
            "payload_hex": payload.hex(),
        }
        if ln == 26:
            dur = _i32(payload, 14)
            ev["skill_id"] = _u32(payload, 10)
            ev["duration_raw"] = dur
            ev["duration_sec_inferred"] = (
                _round(dur / 10000.0) if dur >= 0 else None)
            ev["mid_raw"] = _u32(payload, 18)
            ev["flags_raw"] = _u32(payload, 22)
        events.append(ev)
        off += 2 + ln
    return events, off


def _horse_state(lane, speed, hp, e_raw, blocked_by, pos_m):
    return {
        "pos_m": _round(pos_m) if pos_m is not None else None,
        "speed_raw": speed,
        "speed_mps_inferred": _round(speed / 100.0),
        "lane_raw": lane,
        "lane_m_inferred": _round(lane / 1000.0),
        "hp_raw": hp,
        "e_raw": e_raw,
        "blocked_by_raw": blocked_by,
    }


def _add_orders(frames: list) -> None:
    """Derived running order (1-based) from pos_m; horses without a
    pos_m (story-format last runner) get order_derived=null."""
    for fr in frames:
        ranked = sorted(
            (h for h in fr["horses"] if h["pos_m"] is not None),
            key=lambda h: -h["pos_m"])
        for i, h in enumerate(ranked):
            h["order_derived"] = i + 1
        for h in fr["horses"]:
            h.setdefault("order_derived", None)


# -------------------------------------------------------------- story layout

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
        "word9_raw": words[9],
    }
    n, rec, rsz = words[3], words[4], words[5]
    fcount, fsize = words[7], words[8]
    if rec != 12 or rsz != 31 or fsize != 4 + n * rec:
        raise DecodeError(
            f"story layout: unexpected sizes rec={rec} result={rsz} "
            f"frame_size={fsize} horse_num={n}")
    frames_off = 40
    results_off = frames_off + fcount * fsize
    events_off = results_off + n * rsz
    if events_off + 8 > len(buf):
        raise DecodeError("story layout: truncated before event section")

    frames = []
    for fi in range(fcount):
        off = frames_off + fi * fsize
        horses = []
        time_sec = None
        for h in range(n):
            r = buf[off + 4 + h * rec: off + 4 + (h + 1) * rec]
            lane, speed, hp = struct.unpack_from("<HHH", r, 0)
            e_raw, blocked = r[6], struct.unpack_from("<b", r, 7)[0]
            pos = _f32(r, 8)
            if h == n - 1:
                # Observed quirk: the last runner's pos field carries
                # the frame time (sim seconds), not a distance.  The
                # final sentinel frame carries 0 there.  Its true
                # distance is therefore NOT in the file: emit null.
                time_sec = pos
                state = _horse_state(lane, speed, hp, e_raw, blocked, None)
                state["pos_field_is_frame_time"] = True
            else:
                state = _horse_state(lane, speed, hp, e_raw, blocked, pos)
            state["runner_index"] = h
            horses.append(state)
        frames.append({
            "frame_index": fi,
            "time_sec": _round(time_sec) if time_sec else None,
            "is_sentinel": time_sec == 0.0 and fi == fcount - 1,
            "frame_header_f32_raw": _round(_f32(buf, off)),
            "horses": horses,
        })
    _add_orders(frames)

    results = []
    for k in range(n):
        r = buf[results_off + k * rsz: results_off + (k + 1) * rsz]
        results.append({
            "runner_index": k,
            "rank0": _u32(r, 0),
            "finish_time_display_sec": _round(_f32(r, 4)),
            "gap_to_ahead_display_sec": _round(_f32(r, 8)),
            "c_f32_raw": _round(_f32(r, 12)),
            "x_raw": r[16],
            "y_raw": r[17],
            "d_f32_raw": _round(_f32(r, 18)),
            "running_style": r[22],
            "q_raw": _u32(r, 23),
            "finish_time_sim_sec": _round(_f32(r, 27)),
        })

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
    word4, word5 = _u32(buf, 16), _u32(buf, 20)
    # Story: word4 = 12 (frame horse record size), word5 = 31.
    # Tutorial: word4 = horse block size (1854), word5 = 12.
    if word4 == 12 and word5 == 31:
        decoded = _decode_story(buf)
    elif word5 == 12 and word4 > 100:
        decoded = _decode_tutorial(buf)
    else:
        raise DecodeError(
            f"unrecognised scenario layout: word4={word4} word5={word5}")
    if decoded["trailing_bytes"] not in (0, 4):
        raise DecodeError(
            f"trailing bytes {decoded['trailing_bytes']} after event section")

    out = {
        "schema_version": SCHEMA_VERSION,
        "evidence_level": "E4",
        "evidence_note": (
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
    if decoded["format"] == "story":
        missing.append({
            "field": "frames.horses[last].pos_m",
            "reason": "last runner's pos field carries frame time in "
                      "this layout; its distance is not stored"})
    else:
        missing.append({
            "field": "results.finish_time_sim_sec / results.rank0",
            "reason": "not stored in tutorial layout; rank derived "
                      "from display finish time"})
    return missing


def _unknown_fields(fmt: str) -> list:
    common = [
        "header.word0_raw", "header.word1_raw", "header.word2_f32_raw",
        "frames.horses[].e_raw (0/1 tutorial, 0/3 story; temptation-like "
        "episodes observed, semantics unconfirmed)",
        "frames.horses[].blocked_by_raw (-1 or runner index; "
        "blocking/target semantics unconfirmed)",
        "results.c_f32_raw", "results.x_raw", "results.y_raw",
        "results.d_f32_raw (near 2/3 distance for most runners; "
        "spurt-start hypothesis unconfirmed)",
        "results.q_raw",
        "events.type_raw/subtype_raw for non-skill events (4/1, 5/1)",
        "events.flags_raw", "events.mid_raw",
        "events.duration_raw scaling (/10000 s inferred, not proven)",
    ]
    if fmt == "story":
        common += ["header.word6_raw", "header.word9_raw",
                   "frames.frame_header_f32_raw (near field median pos; "
                   "camera/reference distance hypothesis unconfirmed)"]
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
    return {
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
        inp, scenario = parse_serializedparam(
            json.loads(path.read_text(encoding="utf-8")))
    else:
        scenario = path.read_bytes()
        if input_json is not None:
            inp, from_json = parse_serializedparam(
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
