#!/usr/bin/env python3
"""蒸馏器（本地跑）：把本地跑局/消融的聚合产物蒸馏成可公开的聚合指标文件。

口径（用户 2026-12-27 定）：跑局不在工作流里，工作流只跑蒸馏后的数据。
- 本地云电脑跑局/消融，逐场 rows 留本地/私有数据仓，永不进公开仓。
- 本脚本只接受聚合 JSON（modes 聚合表），剥离一切逐场/逐马字段，
  输出带口径头（机制版本、开关、样本口径）+ 内容哈希的蒸馏文件。
- 公开仓工作流只校验/汇总蒸馏文件，不跑任何比赛。
"""
import argparse, hashlib, json, sys
from pathlib import Path

FORMAT = "uma-distilled/1"
# 逐场/逐马/原始样本字段黑名单：出现即拒绝蒸馏，防私有数据混入公开仓
FORBIDDEN_KEYS = {"rows", "per_race", "per_horse", "frames", "events",
                  "race_json", "hud", "captures", "real8", "real10",
                  "winner_time_err", "finish_mae", "pos_mae", "hp_mae"}
# 聚合指标白名单（只留这些数值，unknown_keys 等长列表只留计数）
METRIC_KEYS = ["n", "winner_time_err_median", "finish_mae_mean",
               "spearman_median", "winner_match", "skill_ev_precision",
               "skill_ev_recall", "sim_ev_total", "real_ev_total",
               "ms_per_race", "paired_mae_diff_mean", "paired_improved",
               "paired_worsened"]


def check_forbidden(obj, path="$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                raise SystemExit(f"拒绝蒸馏：{path}.{k} 是逐场/原始字段，不进公开仓")
            check_forbidden(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            check_forbidden(v, f"{path}[{i}]")


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode()


def distill(src, meta):
    check_forbidden(src)
    modes = {}
    for name, m in src.get("modes", {}).items():
        modes[name] = {k: m[k] for k in METRIC_KEYS if k in m}
        if "unknown_keys" in m:
            modes[name]["unknown_keys_count"] = len(m["unknown_keys"])
    if not modes:
        raise SystemExit("拒绝蒸馏：源文件没有 modes 聚合表")
    body = {"format": FORMAT, "meta": meta,
            "sample": {"n": src.get("n"), "stride": src.get("stride")},
            "modes": modes}
    body["sha256"] = hashlib.sha256(canonical(body)).hexdigest()
    return body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="本地聚合 JSON（消融/跑批聚合表）")
    ap.add_argument("out", help="蒸馏输出路径（公开仓 distill/data/*.json）")
    ap.add_argument("--name", required=True, help="批次名，如 condition-keys-20261227")
    ap.add_argument("--mechanism", required=True,
                    help="机制版本，如 jp-sim main 217ec39 / lens main 5b3ef88")
    ap.add_argument("--switches", required=True, help="开关口径一句话")
    ap.add_argument("--source", required=True,
                    help="样本口径，如 1000局真实包200场stride5子集同种子配对")
    ap.add_argument("--note", default="", help="结论口径（候选/定版/作废对照）")
    a = ap.parse_args()
    src = json.loads(Path(a.src).read_text())
    meta = {"name": a.name, "mechanism_version": a.mechanism,
            "switches": a.switches, "sample_source": a.source,
            "note": a.note, "rows_included": False}
    out = distill(src, meta)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"蒸馏完成 {a.out} sha256={out['sha256'][:16]} modes={list(out['modes'])}")


if __name__ == "__main__":
    main()
