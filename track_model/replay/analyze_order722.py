#!/usr/bin/env python3
"""Apply 722 HorseParameterOrderCalculator to real replay panel variants.

Code evidence: JP Android 722 / 2.34.0, ApplyOrder comparison RVA 0x74a902c.
The JP1000 packets were captured by 742 / 2.51.1, so this is explicitly a
cross-version comparison, not proof that 742 uses identical adjusted stats.
Only de-identified packet/course/runner mechanics are emitted.
"""
import argparse
import functools
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

import decoder
from analyze_jp1000 import load_packet

EPSILON = 1e-6
MOTIVATION_COEF = {1: 0.96, 2: 0.98, 3: 1.0, 4: 1.02, 5: 1.04}
PROPER_RUNNING_STYLE_RATE = {0: 0.0, 1: 0.1, 2: 0.2, 3: 0.4, 4: 0.6, 5: 0.75, 6: 0.85, 7: 1.0, 8: 1.1}
RUNNING_STYLE_NAME = {1: "nige", 2: "senko", 3: "sashi", 4: "oikomi"}


def proper_running_style(runner):
    key = "proper_running_style_" + RUNNING_STYLE_NAME[runner["running_style"]]
    return runner["raw"][key]


def stat_value(runner, stat, model):
    raw = runner["stats"][stat]
    if model == "raw":
        return raw
    # RaceParameter::AdjustRawStatus + motivation table; practice team bonus = 0.
    base = 1200.0 + (raw - 1200.0) * 0.5 if raw > 1200 else float(raw)
    value = min(2000.0, max(1.0, base * MOTIVATION_COEF[runner["motivation"]]))
    if model == "base_adjusted":
        return value
    if model == "race_adjusted":
        # HorseRaceInfo::InitBaseStatusAdjust: only Wiz is multiplied by running-style aptitude.
        if stat == "wiz":
            value *= PROPER_RUNNING_STYLE_RATE[proper_running_style(runner)]
        return min(2000.0, max(1.0, value))
    if model == "event_passive_adjusted":
        value = stat_value(runner, stat, "race_adjusted")
        return min(2000.0, max(1.0, value + runner["_passive_bonus"][stat]))
    raise ValueError(model)


def compare(a, b, stat, model):
    av, bv = stat_value(a, stat, model), stat_value(b, stat, model)
    if abs(av - bv) < EPSILON:
        return a["runner_index"] - b["runner_index"]
    return -1 if av > bv else 1


def orders(runners, stat, model):
    ordered = sorted(runners, key=functools.cmp_to_key(lambda a, b: compare(a, b, stat, model)))
    return {r["runner_index"]: i for i, r in enumerate(ordered)}, [r["runner_index"] for r in ordered]


def load_skill_data(master):
    db = sqlite3.connect(f"file:{master}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    fields = ["id"]
    for group in (1, 2, 3):
        fields.append(f"float_ability_time_{group}")
        for j in (1, 2, 3):
            fields.extend((f"ability_type_{group}_{j}", f"float_ability_value_{group}_{j}"))
    return {r["id"]: r for r in db.execute("SELECT " + ",".join(fields) + " FROM skill_data")}


def passive_bonuses(runner, events, skill_data):
    """Use actual time-zero skill activations, including hidden random-lot outcomes.

    skill_detail_index is zero based and selects skill_data ability group 1..3.
    All passive skills in this data set are level 1, so the base ability value is
    used directly (master integer / 10000). No trigger condition is guessed.
    """
    held = {s["skill_id"]: s["level"] for s in runner["skills"]}
    bonus = {"guts": 0.0, "wiz": 0.0}
    activated = []
    for ev in events:
        if ev.get("runner_index") != runner["runner_index"] or ev.get("time_sec") != 0.0:
            continue
        sid = ev.get("skill_id")
        if sid not in held or sid not in skill_data:
            continue
        group = (ev.get("skill_detail_index") if ev.get("skill_detail_index") is not None else -1) + 1
        if group not in (1, 2, 3) or skill_data[sid][f"float_ability_time_{group}"] != -1:
            continue
        applied = False
        for j in (1, 2, 3):
            ability = skill_data[sid][f"ability_type_{group}_{j}"]
            if ability not in (4, 5, 32):
                continue
            if held[sid] != 1:
                raise ValueError(f"level scaling not implemented for passive skill {sid} level {held[sid]}")
            affected_stats = ("guts", "wiz") if ability == 32 else ("guts" if ability == 4 else "wiz",)
            for stat in affected_stats:
                bonus[stat] += skill_data[sid][f"float_ability_value_{group}_{j}"] / 10000.0
            applied = True
        if applied:
            activated.append({"skill_id": sid, "detail_index": group - 1})
    return bonus, activated


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--master", type=Path, required=True)
    args = ap.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    models = ("raw", "base_adjusted", "race_adjusted", "event_passive_adjusted")
    skill_data = load_skill_data(args.master)
    stats = ("guts", "wiz")
    counts, races, motivations, team_ranks = Counter(), Counter(), Counter(), Counter()
    proper_styles = Counter()
    passive_skill_activations, passive_effect_counts = Counter(), Counter()
    deltas = {(model, stat): Counter() for model in models for stat in stats}
    mismatch_path = args.output_dir / "order722-mismatches.jsonl"
    with mismatch_path.open("w") as mismatch_file:
        for packet in sorted((args.data_dir / "packets").glob("*.msgpack")):
            doc = load_packet(packet)
            inp, scenario = decoder.parse_race_result(doc)
            out = decoder.decode_scenario(scenario, inp, packet.name)
            runners = inp["runners"]
            by_index = {r["runner_index"]: r for r in runners}
            for r in runners:
                motivations[r["motivation"]] += 1
                team_ranks[r["raw"].get("team_rank", 0)] += 1
                proper_styles[str(r["running_style"]) + ":" + str(proper_running_style(r))] += 1
                r["_passive_bonus"], activated = passive_bonuses(r, out["events"], skill_data)
                for item in activated:
                    passive_skill_activations[item["skill_id"]] += 1
                for stat in stats:
                    if r["_passive_bonus"][stat] != 0:
                        passive_effect_counts[stat] += 1
            predicted = {(model, stat): orders(runners, stat, model) for model in models for stat in stats}
            perfect = {(model, stat): True for model in models for stat in stats}
            for result in out["results"]:
                idx = result["runner_index"]
                for model in models:
                    for stat in stats:
                        expected = predicted[model, stat][0][idx]
                        actual = result[stat + "_order"]
                        prefix = model + "_" + stat
                        counts[prefix + "_total"] += 1
                        match = expected == actual
                        counts[prefix + "_match"] += int(match)
                        counts[prefix + "_mismatch"] += int(not match)
                        perfect[model, stat] &= match
                        if not match:
                            deltas[model, stat][actual - expected] += 1
                            mismatch_file.write(json.dumps({
                                "packet": packet.name, "runner_index": idx, "model": model, "stat": stat,
                                "raw_value": by_index[idx]["stats"][stat],
                                "model_value": stat_value(by_index[idx], stat, model),
                                "motivation": by_index[idx]["motivation"],
                                "passive_bonus": by_index[idx]["_passive_bonus"],
                                "expected_order": expected, "actual_order": actual,
                                "runner_order": predicted[model, stat][1],
                                "held_skill_ids": [s["skill_id"] for s in by_index[idx]["skills"]],
                            }, separators=(",", ":")) + "\n")
            for model in models:
                for stat in stats:
                    prefix = model + "_" + stat
                    races[prefix + "_races"] += 1
                    races[prefix + "_perfect_races"] += int(perfect[model, stat])
                    values = Counter(stat_value(r, stat, model) for r in runners)
                    tied = sum(n for n in values.values() if n > 1)
                    counts[prefix + "_horses_in_exact_ties"] += tied
                    counts[prefix + "_races_with_exact_ties"] += int(any(n > 1 for n in values.values()))
    summary = {
        "schema": "horse-parameter-order-722-panel-models-4",
        "code_evidence": {
            "client": "JP Android versionCode 722 / 2.34.0",
            "so_sha256": "beb7a3850ce3669b1770f9d1be6e8302aa81c5354d6bf06e6aeb59037077e271",
            "comparator_rva": "0x74a902c", "approximately_rva": "0x848e70c",
            "rule": "adjusted stat descending; abs(a-b)<1e-6 ties by HorseIndex ascending; order is zero based",
            "base_model": "raw>1200 => 1200+(raw-1200)*0.5, then motivation coefficient; team bonus zero; clamp [1,2000]",
            "race_adjusted_model": "base model; Wiz additionally multiplied by active running-style aptitude coefficient, then clamp [1,2000]",
            "event_passive_adjusted_model": "race-adjusted model plus Guts/Wiz/AllStatus abilities from actual time-zero replay skill events; detail index selects master ability group; final clamp [1,2000]",
            "master_sha256": hashlib.sha256(args.master.read_bytes()).hexdigest(),
            "motivation_coefficients_from_master": MOTIVATION_COEF,
            "proper_running_style_coefficients_from_master": PROPER_RUNNING_STYLE_RATE,
        },
        "capture_client": "JP Android versionCode 742 / 2.51.1",
        "cross_version_warning": "722 code applied to 742 captures; the event model consumes actual passive activation outcomes and does not rederive the server PRNG",
        "motivation_distribution": dict(sorted(motivations.items())),
        "team_rank_distribution": dict(sorted(team_ranks.items())),
        "active_running_style_proper_distribution": dict(sorted(proper_styles.items())),
        "passive_skill_activation_counts": dict(sorted(passive_skill_activations.items())),
        "horses_with_passive_stat_effect": dict(passive_effect_counts),
        "counts": dict(counts), "race_counts": dict(races),
        "mismatch_actual_minus_expected": {model + "_" + stat: {str(d): n for d, n in sorted(deltas[model, stat].items())} for model in models for stat in stats},
        "models": {},
    }
    for model in models:
        summary["models"][model] = {}
        for stat in stats:
            prefix = model + "_" + stat
            summary["models"][model][stat] = {
                "match": counts[prefix + "_match"], "total": counts[prefix + "_total"],
                "match_rate": counts[prefix + "_match"] / counts[prefix + "_total"],
                "perfect_races": races[prefix + "_perfect_races"],
                "perfect_race_rate": races[prefix + "_perfect_races"] / races[prefix + "_races"],
            }
    (args.output_dir / "order722-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
