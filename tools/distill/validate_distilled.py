#!/usr/bin/env python3
"""蒸馏数据校验/汇总（公开仓工作流跑）：只校验蒸馏文件，不跑任何比赛。

查：格式版本、口径头齐全（机制版本/开关/样本口径）、rows_included=false、
无逐场/原始字段、内容哈希自洽、聚合指标为数值。输出汇总表到 stdout
与 $GITHUB_STEP_SUMMARY（若有）。
"""
import hashlib, json, os, sys
from pathlib import Path

FORMAT = "uma-distilled/1"
FORBIDDEN_KEYS = {"rows", "per_race", "per_horse", "frames", "events",
                  "race_json", "hud", "captures", "real8", "real10",
                  "winner_time_err", "finish_mae", "pos_mae", "hp_mae"}


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode()


def check_forbidden(obj, path="$"):
    errs = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                errs.append(f"{path}.{k} 是逐场/原始字段")
            errs += check_forbidden(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            errs += check_forbidden(v, f"{path}[{i}]")
    return errs


def validate(p):
    d = json.loads(Path(p).read_text())
    errs = []
    if d.get("format") != FORMAT:
        errs.append(f"format 不是 {FORMAT}")
    meta = d.get("meta", {})
    for k in ("name", "mechanism_version", "switches", "sample_source"):
        if not meta.get(k):
            errs.append(f"meta.{k} 缺失（口径头不全）")
    if meta.get("rows_included") is not False:
        errs.append("meta.rows_included 必须为 false")
    if not d.get("modes"):
        errs.append("modes 聚合表为空")
    for name, m in d.get("modes", {}).items():
        for k, v in m.items():
            if not isinstance(v, (int, float)):
                errs.append(f"modes.{name}.{k} 不是数值聚合指标")
    errs += check_forbidden(d)
    body = {k: v for k, v in d.items() if k != "sha256"}
    if hashlib.sha256(canonical(body)).hexdigest() != d.get("sha256"):
        errs.append("sha256 与内容不自洽（文件被改或蒸馏口径不一致）")
    return d, errs


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "distill/data")
    files = sorted(root.glob("*.json"))
    if not files:
        print("没有蒸馏数据文件"); return 1
    lines = ["| 批次 | 机制版本 | 样本 | 组 | MAE | 命中 | 精确率 | 召回 |",
             "|---|---|---|---|---|---|---|---|"]
    failed = 0
    for f in files:
        d, errs = validate(f)
        if errs:
            failed += 1
            print(f"FAIL {f}: " + "; ".join(errs))
            continue
        print(f"OK {f} sha256={d['sha256'][:16]}")
        for name, m in d["modes"].items():
            lines.append(
                f"| {d['meta']['name']} | {d['meta']['mechanism_version']} "
                f"| n={d['sample'].get('n')} | {name} "
                f"| {m.get('finish_mae_mean', '-')} | {m.get('winner_match', '-')} "
                f"| {m.get('skill_ev_precision', '-')} | {m.get('skill_ev_recall', '-')} |")
    summary = "\n".join(lines) + "\n"
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(
            "## 蒸馏数据汇总（只校验聚合，不跑局）\n\n" + summary)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
