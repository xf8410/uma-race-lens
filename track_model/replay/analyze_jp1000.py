#!/usr/bin/env python3
"""Stream and validate the xf8410/uma-race-data JP practice packet set.

The raw msgpack packets contain account identifiers.  This tool only emits
packet names, race/course identifiers, mechanics aggregates and redacted race
summaries; it never writes viewer/trainer/session fields.

Example:
  python3 analyze_jp1000.py \
    --data-dir /path/to/jp-practice-1000-20261225 \
    --master /path/to/master.mdb \
    --output-dir /path/to/analysis/jp1000
"""
from __future__ import annotations

import argparse
import base64
import csv
import gzip
import hashlib
import json
import math
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import msgpack

import decoder


def values_stats(values: list[float]) -> dict | None:
    if not values:
        return None
    a = sorted(values)
    n = len(a)
    def q(p: float) -> float:
        return round(a[min(n - 1, int((n - 1) * p))], 6)
    return {
        "count": n,
        "min": round(a[0], 6),
        "p25": q(0.25),
        "median": q(0.50),
        "p75": q(0.75),
        "p90": q(0.90),
        "p99": q(0.99),
        "max": round(a[-1], 6),
        "mean": round(sum(a) / n, 6),
    }


def counter_json(c: Counter) -> dict:
    return {str(k): v for k, v in sorted(c.items(), key=lambda x: str(x[0]))}


def load_packet(path: Path) -> dict:
    return msgpack.unpackb(path.read_bytes(), raw=False, strict_map_key=False)


def extract_course_manifest(master: Path, course_ids: set[int]) -> dict:
    uri = f"file:{master}?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    db.row_factory = sqlite3.Row
    rows = []
    for course_id in sorted(course_ids):
        row = db.execute("""
            SELECT cs.*, t.area, t.initial_lane_type, t.enable_half_gate,
                   t.horse_num_gate_variation,
                   (SELECT text FROM text_data td
                    WHERE td.category=456 AND td."index"=t.id) AS track_name
            FROM race_course_set cs
            JOIN race_track t ON t.id=cs.race_track_id
            WHERE cs.id=?
        """, (course_id,)).fetchone()
        if row is None:
            rows.append({"id": course_id, "missing_in_master": True})
            continue
        item = dict(row)
        item["ground_name"] = {1: "Turf", 2: "Dirt"}.get(item["ground"])
        item["turn_name"] = {1: "Right", 2: "Left", 3: "StraightRight",
                             4: "StraightLeft"}.get(item["turn"])
        item["inout_name"] = {1: "None", 2: "Inner", 3: "Outer",
                              4: "OuterToInner"}.get(item["inout"])
        status = db.execute(
            "SELECT * FROM race_course_set_status WHERE course_set_status_id=?",
            (item["course_set_status_id"],)).fetchone()
        item["status"] = dict(status) if status else None
        rows.append(item)
    return {
        "master_sha256": hashlib.sha256(master.read_bytes()).hexdigest(),
        "note": "Uploaded master.mdb is a plaintext static-data snapshot; "
                "its exact client version is not established by this tool.",
        "course_count": len(rows),
        "courses": rows,
    }


def extract_mechanics_help(master: Path) -> list[dict]:
    db = sqlite3.connect(f"file:{master}?mode=ro", uri=True)
    rows = db.execute(
        'SELECT "index", text FROM text_data WHERE category=450 ORDER BY "index"'
    ).fetchall()
    db.close()
    return [{"event_type": idx,
             "event_name": decoder.EVENT_TYPE_NAMES.get(idx),
             "official_text_ja": text} for idx, text in rows]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--master", type=Path)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--skip-overtakes", action="store_true")
    args = ap.parse_args()
    packet_paths = sorted((args.data_dir / "packets").glob("*.msgpack"))
    if not packet_paths:
        raise SystemExit("no msgpack packets found")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    courses = Counter()
    course_names = {}
    versions = Counter()
    event_types = defaultdict(lambda: {
        "count": 0, "races": set(), "param_counts": Counter(),
        "payload_lengths": Counter(), "activate_counts": Counter(),
        "param1_classes": Counter(),
        "variants": defaultdict(lambda: {
            "count": 0, "times": [], "finish_times": [],
            "distance_rates": [], "samples": [],
        }),
        "times": [], "finish_times": [], "distance_rates": [], "samples": [],
    })
    skill_stats = defaultdict(lambda: {
        "held": 0, "fired_events": 0, "fired_horses": set(),
        "no_activate": Counter(),
    })
    no_activate_reasons = Counter()
    skill_param_values = defaultdict(Counter)
    defeat_types = Counter()
    temptation_modes = Counter()
    blocked_states = Counter()
    frame_dts = Counter()
    invariants = Counter()
    totals = Counter()
    bad_delays = {True: [], False: []}
    temptation_cross = Counter()
    compete_fight_under_100m = Counter()
    threshold_checks = Counter()
    order_checks = Counter()
    overtake_bins = Counter()
    overtake_examples = defaultdict(list)
    unique_scenarios = set()
    race_summaries = []

    for race_idx, packet in enumerate(packet_paths):
        doc = load_packet(packet)
        data = doc["data"]
        result = data["race_result_info"]
        inp, scenario = decoder.parse_race_result(doc)
        out = decoder.decode_scenario(scenario, inp, packet.name)
        val = out["validation"]
        if val["consumed_plus_trailing_equals_size"] is not True:
            raise ValueError(f"{packet}: trailing/misaligned scenario")
        unique_scenarios.add(out["source"]["scenario_sha256"])
        totals["races"] += 1
        totals["horses"] += len(inp["runners"])
        totals["frames"] += len(out["frames"])
        totals["horse_frame_records"] += sum(len(f["horses"]) for f in out["frames"])
        totals["events"] += len(out["events"])
        totals["skill_events"] += val["skill_event_count"]
        totals["result_records"] += len(out["results"])
        totals["no_activate_records"] += val["result_skill_list_total"]
        totals["skill_not_owned_events"] += len(val["skill_events_not_in_input"])
        totals["no_activate_unexpected"] += val["no_activate_unexpected_count"]
        totals["no_activate_unexpected_fired"] += \
            val["no_activate_unexpected_fired_count"]
        totals["no_activate_not_held"] += val["no_activate_not_held_count"]
        totals["no_activate_omitted_vs_held_minus_fired"] += \
            val["no_activate_omitted_vs_held_minus_fired_count"]
        for key in ("time_monotonic", "pos_monotonic_per_horse",
                    "consumed_plus_trailing_equals_size",
                    "result_skill_list_equals_held_minus_fired",
                    "result_skill_list_subset_held_minus_fired"):
            invariants[f"{key}:{val[key]}"] += 1
        invariants[f"zero_trailing_bytes:{out.get('trailing_bytes') == 0}"] += 1
        versions[out["header"].get("word1_raw")] += 1
        course_id = inp["race_instance_id"] // 100 if inp["race_instance_id"] else None
        distance = None
        # The packet index, not personal data, supplies course_id/distance.
        # They are recovered from race_instance_id and the optional index below.
        race_course = next((x for x in INDEX if x["race_instance_id"] ==
                            inp["race_instance_id"]), None) if INDEX else None
        if race_course:
            course_id = race_course["course_set"]
            distance = race_course["distance"]
            course_names[course_id] = race_course["track"]
        courses[course_id] += 1

        runners = {r["runner_index"]: r for r in inp["runners"]}
        for r in inp["runners"]:
            for s in r["skills"]:
                skill_stats[s["skill_id"]]["held"] += 1

        for res in out["results"]:
            reason_list = res.get("no_activate_skill_list") or []
            for s in reason_list:
                reason = s.get("reason") or str(s["reason_byte_raw"])
                no_activate_reasons[reason] += 1
                skill_stats[s["skill_id"]]["no_activate"][reason] += 1
            defeat_types[res.get("defeat_type") or str(res["defeat_raw"])] += 1
            rr = runners.get(res["runner_index"])
            if rr:
                for stat, field, prefix in (("guts", "guts_order", "guts"),
                                            ("wiz", "wiz_order", "wiz")):
                    expected = sorted(runners, key=lambda i: runners[i]["stats"][stat],
                                      reverse=True).index(res["runner_index"])
                    order_checks[f"{prefix}_total"] += 1
                    if res[field] == expected:
                        order_checks[f"{prefix}_descending_ordinal_match"] += 1

        event_runners = defaultdict(set)
        for ev in out["events"]:
            tid = ev["type_raw"]
            if tid == 5 and ev.get("start_distance_m") is not None and ev["start_distance_m"] < 100:
                compete_fight_under_100m[str(course_id)] += 1
            rr = runners.get(ev.get("runner_index"))
            if rr and tid in (6, 7, 12):
                stat_name = {6: "power", 7: "stamina", 12: "speed"}[tid]
                raw_value = rr["stats"].get(stat_name)
                threshold = 2000 if tid == 12 else 1200
                passed = raw_value is not None and raw_value > threshold
                if tid == 7:
                    passed = passed and distance > 2100
                threshold_checks[f"type{tid}_total"] += 1
                threshold_checks[f"type{tid}_raw_panel_and_distance_pass"] += int(passed)
            et = event_types[tid]
            et["count"] += 1
            et["races"].add(race_idx)
            et["param_counts"][ev["param_count"]] += 1
            et["payload_lengths"][ev["payload_len"]] += 1
            et["activate_counts"][ev["activate_count"]] += 1
            variant = None
            if ev["param_count"] >= 2:
                variant = "zero" if ev["params_raw"][1] == 0 else "nonzero"
                et["param1_classes"][variant] += 1
                ve = et["variants"][variant]
                ve["count"] += 1
                if ev["time_sec"] is not None:
                    ve["times"].append(ev["time_sec"])
                if ev["finish_time_sec"] is not None:
                    ve["finish_times"].append(ev["finish_time_sec"])
                if ev["start_distance_m"] is not None and distance:
                    ve["distance_rates"].append(ev["start_distance_m"] / distance)
                if len(ve["samples"]) < 2:
                    ve["samples"].append({
                        "packet": packet.name, "time_sec": ev["time_sec"],
                        "runner_index": ev["runner_index"],
                        "params_raw": ev["params_raw"],
                        "start_distance_m": ev["start_distance_m"],
                        "finish_distance_m": ev["finish_distance_m"],
                    })
            if ev["time_sec"] is not None:
                et["times"].append(ev["time_sec"])
            if ev["finish_time_sec"] is not None:
                et["finish_times"].append(ev["finish_time_sec"])
            if ev["start_distance_m"] is not None and distance:
                et["distance_rates"].append(ev["start_distance_m"] / distance)
            if len(et["samples"]) < 3:
                et["samples"].append({
                    "packet": packet.name, "time_sec": ev["time_sec"],
                    "runner_index": ev["runner_index"],
                    "params_raw": ev["params_raw"],
                    "activate_count": ev["activate_count"],
                    "start_distance_m": ev["start_distance_m"],
                    "finish_distance_m": ev["finish_distance_m"],
                })
            if ev["runner_index"] is not None:
                event_runners[tid].add(ev["runner_index"])
            if ev["skill_id"] is not None:
                st = skill_stats[ev["skill_id"]]
                st["fired_events"] += 1
                st["fired_horses"].add((race_idx, ev["runner_index"]))
                for field in ("activate_type", "ability_value_status",
                              "ability_time_status", "target_flags"):
                    skill_param_values[field][ev[field]] += 1
                if ev["caller_skill_id"]:
                    skill_param_values["caller_skill_id_nonzero"][
                        ev["caller_skill_id"]] += 1
            if ev["performance_status"] is not None:
                skill_param_values["performance_status"][
                    ev["performance_status"]] += 1

        for res in out["results"]:
            delay = res["start_delay_time_sec"]
            if delay is not None:
                bad_delays[res["runner_index"] in event_runners[15]].append(delay)

        tempted_frame_horses = set()
        prev_frame = None
        prev_signs = {}
        for frame in out["frames"]:
            horses = frame["horses"]
            for h in horses:
                temptation_modes[h["e_raw"]] += 1
                blocked_states[h["blocked_by_raw"]] += 1
                if h["e_raw"]:
                    tempted_frame_horses.add(h["runner_index"])
            if prev_frame is not None and frame["time_sec"] is not None \
                    and prev_frame["time_sec"] is not None:
                frame_dts[round(frame["time_sec"] - prev_frame["time_sec"], 4)] += 1
            if not args.skip_overtakes and distance and prev_frame is not None:
                prev = {h["runner_index"]: h["pos_m"] for h in prev_frame["horses"]
                        if h["pos_m"] is not None}
                curr = {h["runner_index"]: h["pos_m"] for h in horses
                        if h["pos_m"] is not None}
                ids = sorted(set(prev) & set(curr))
                for ai, a in enumerate(ids):
                    for b in ids[ai + 1:]:
                        pair = (a, b)
                        old = prev_signs.get(pair)
                        new = 1 if curr[a] > curr[b] else (-1 if curr[a] < curr[b] else 0)
                        if old and new and old != new:
                            pos = (curr[a] + curr[b]) * 0.5
                            bidx = max(0, min(24, math.floor(pos / distance * 20)))
                            overtake_bins[bidx] += 1
                            if len(overtake_examples[bidx]) < 2:
                                overtake_examples[bidx].append({
                                    "packet": packet.name, "pair": pair,
                                    "time_sec": frame["time_sec"],
                                    "distance_m": round(pos, 4),
                                    "distance_rate": round(pos / distance, 6),
                                })
                        prev_signs[pair] = new
            prev_frame = frame

        for runner in runners:
            has_event = runner in event_runners[14]
            has_mode = runner in tempted_frame_horses
            temptation_cross[f"event_{has_event}:mode_{has_mode}"] += 1

        race_summaries.append({
            "packet": packet.name,
            "race_instance_id": inp["race_instance_id"],
            "course_id": course_id, "distance": distance,
            "season": inp["season"], "weather": inp["weather"],
            "ground_condition": inp["ground_condition"],
            "random_seed": inp["random_seed"],
            "scenario_sha256": out["source"]["scenario_sha256"],
            "scenario_size": out["source"]["scenario_size"],
            "frames": len(out["frames"]), "events": len(out["events"]),
            "skill_events": val["skill_event_count"],
            "event_type_counts": counter_json(Counter(
                e["type_raw"] for e in out["events"])),
            "validation": {
                k: v for k, v in val.items() if k in (
                    "time_monotonic", "pos_monotonic_per_horse",
                    "consumed_plus_trailing_equals_size",
                    "result_skill_list_equals_held_minus_fired",
                    "result_skill_list_subset_held_minus_fired")
            },
            "skill_events_not_in_input_count": len(val["skill_events_not_in_input"]),
        })
        if (race_idx + 1) % 100 == 0:
            print(f"decoded {race_idx + 1}/{len(packet_paths)}", flush=True)

    event_json = {}
    for tid, et in sorted(event_types.items()):
        event_json[str(tid)] = {
            "name": decoder.EVENT_TYPE_NAMES.get(tid),
            "count": et["count"], "races": len(et["races"]),
            "param_counts": counter_json(et["param_counts"]),
            "payload_lengths": counter_json(et["payload_lengths"]),
            "activate_counts": counter_json(et["activate_counts"]),
            "param1_classes": counter_json(et["param1_classes"]),
            "param1_variants": {
                variant: {
                    "count": ve["count"],
                    "time_sec": values_stats(ve["times"]),
                    "finish_time_sec": values_stats(ve["finish_times"]),
                    "start_distance_rate": values_stats(ve["distance_rates"]),
                    "samples": ve["samples"],
                } for variant, ve in et["variants"].items()
            },
            "time_sec": values_stats(et["times"]),
            "finish_time_sec": values_stats(et["finish_times"]),
            "start_distance_rate": values_stats(et["distance_rates"]),
            "samples": et["samples"],
        }
    skill_rows = []
    for sid, st in sorted(skill_stats.items()):
        row = {"skill_id": sid, "held": st["held"],
               "fired_events": st["fired_events"],
               "fired_horses": len(st["fired_horses"])}
        for reason in ("Condition", "Random", "RaceSpRule"):
            row[f"no_activate_{reason}"] = st["no_activate"][reason]
        skill_rows.append(row)
    if args.master:
        db = sqlite3.connect(f"file:{args.master}?mode=ro", uri=True)
        names = {sid: name for sid, name in db.execute(
            'SELECT "index", text FROM text_data WHERE category=47')}
        descriptions = {sid: text for sid, text in db.execute(
            'SELECT "index", text FROM text_data WHERE category=48')}
        details = {row[0]: row[1:] for row in db.execute(
            "SELECT id, rarity, group_id, skill_category, activate_lot, "
            "icon_id FROM skill_data")}
        for row in skill_rows:
            sid = row["skill_id"]
            row["name"] = names.get(sid, "")
            row["description"] = descriptions.get(sid, "")
            for key, value in zip(("rarity", "group_id", "skill_category",
                                   "activate_lot", "icon_id"),
                                  details.get(sid, ("",) * 5)):
                row[key] = value
        db.close()

    summary = {
        "schema": "jp1000-aggregate-1",
        "decoder_schema": decoder.SCHEMA_VERSION,
        "source": "xf8410/uma-race-data jp-practice-1000-20261225",
        "capture_client": "jp.co.cygames.umamusume versionCode 742 / 2.51.1",
        "totals": dict(totals),
        "unique_scenarios": len(unique_scenarios),
        "scenario_versions": counter_json(versions),
        "courses": counter_json(courses),
        "course_names": course_names,
        "invariants": dict(invariants),
        "event_types": event_json,
        "no_activate_reasons": dict(no_activate_reasons),
        "skill_and_performance_param_values": {
            field: counter_json(values) for field, values in skill_param_values.items()
        },
        "defeat_types": dict(defeat_types),
        "compete_fight_under_100m_by_course_set": dict(sorted(compete_fight_under_100m.items())),
        "official_threshold_raw_panel_checks": dict(sorted(threshold_checks.items())),
        "temptation_modes_in_frames": counter_json(temptation_modes),
        "temptation_event_vs_nonzero_frame_mode": dict(temptation_cross),
        "blocked_states": counter_json(blocked_states),
        "frame_dts": counter_json(frame_dts),
        "bad_start_delay_sec": {
            "with_BadStart_event": values_stats(bad_delays[True]),
            "without_BadStart_event": values_stats(bad_delays[False]),
        },
        "guts_wiz_order_checks": dict(order_checks),
        "overtake_position_sign_changes_by_5pct_distance_bin": {
            str(k): {"count": overtake_bins[k],
                     "examples": overtake_examples[k]}
            for k in sorted(overtake_bins)
        },
        "privacy": "No viewer/trainer/session/account identifiers emitted.",
    }
    (args.output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (args.output_dir / "races.jsonl").open("w", encoding="utf-8") as f:
        for row in race_summaries:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    fields = ["skill_id", "name", "description", "rarity", "group_id",
              "skill_category", "activate_lot", "icon_id", "held",
              "fired_events", "fired_horses", "no_activate_Condition",
              "no_activate_Random", "no_activate_RaceSpRule"]
    with (args.output_dir / "skill-activation.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(skill_rows)
    if args.master:
        manifest = extract_course_manifest(args.master, set(courses))
        (args.output_dir / "course-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (args.output_dir / "mechanics-help.json").write_text(
            json.dumps(extract_mechanics_help(args.master),
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"races": totals["races"], "events": totals["events"],
                      "skills": totals["skill_events"],
                      "unique_scenarios": len(unique_scenarios)}, indent=2))


INDEX = []
if __name__ == "__main__":
    # Loaded once by main after argument parsing; kept global to avoid repeatedly
    # scanning the 1000-line index in the hot loop.
    import sys
    argv = sys.argv[1:]
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", type=Path)
    ns, _ = parser.parse_known_args(argv)
    if ns.data_dir and (ns.data_dir / "index.jsonl").is_file():
        INDEX = [json.loads(line) for line in
                 (ns.data_dir / "index.jsonl").read_text().splitlines() if line.strip()]
    main()
