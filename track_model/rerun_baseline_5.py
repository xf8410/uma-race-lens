#!/usr/bin/env python3
"""第五批统一重录基线编排（穷举/验证/矩阵/优化器）。

纪律（源自 BASELINE-RERUN-2026-12-22.md 教训）：
- 引擎冻结：开跑前记录 engine/*.py + 四脚本 sha256，每阶段前后复核；
  任一变化即中止（meta 哈希在写盘时计算，不能证明模拟所用引擎；
  并行改引擎会让整批数值作废）。补丁合并（engine/patches/04-06 等）
  必须在开跑前完成并冻结，本脚本不合并补丁、不等补丁。
- 覆盖前备份 canonical 产物到 .baseline5-backup-<UTC>/，旧值仅对照不混比。
- matrix 禁止跨引擎 --resume：仅当 cells 旁的 .engine-hash 与当前冻结
  哈希全等时才允许 --resume-matrix；全量重算默认覆盖 cells/。
- optimizer 缓存同理：默认 --no-cache 全量（旧 .eval-cache-*.jsonl 为
  旧引擎评估，跨引擎复用即污染）；确需续跑须先核对缓存生成引擎。
- 警告：exhaustive/matrix/matrix.py 无 argparse，`--help` 等未知参数
  不会报错、会直接开跑全量覆盖 cells/。本脚本只以登记过的参数调用它。

用法：
  python3 rerun_baseline_5.py --dry-run          # 小样本验证可跑，不动 canonical
  python3 rerun_baseline_5.py --plan             # 只打印阶段/命令/耗时估计
  python3 rerun_baseline_5.py --full [--workers 4] [--skip optimizer] [--package]
  python3 rerun_baseline_5.py --full --from matrix   # 断点续跑（仍过冻结门禁）
阶段顺序：tests -> exhaustive -> validation -> matrix -> optimizer
  （optimizer 的 matrix_comparison 读 matrix cells，必须在 matrix 之后；
   exhaustive/validation 互相独立但串行以免 1.5 核配额下互相抢 CPU
   污染耗时与触发 runtime 重启丢盘。）
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENGINE_FILES = sorted((ROOT / "engine").glob("*.py"))
SCRIPT_FILES = [ROOT / "simulate.py", ROOT / "exhaustive/exhaustive.py",
                ROOT / "exhaustive/matrix/matrix.py",
                ROOT / "validation/validate.py",
                ROOT / "optimizer/optimizer.py"]
CANONICAL = ["exhaustive/results.json", "exhaustive/EXHAUSTIVE.md",
             "validation/results.json", "validation/VALIDATION.md",
             "exhaustive/matrix/results.json",
             "exhaustive/matrix/MATRIX-REPORT.md",
             "optimizer/results/tokyo-turf-mile-sashi-v3.json",
             "optimizer/results/dirt-short-nige-v3.json",
             "optimizer/OPTIMIZER-V3.md"]
# 耗时证据（2026-12-22 实测，1.5 核配额、常有并行竞争，墙钟仅量级）：
# matrix 全量 2219s（run.log，含部分 resume）/ 4229s（第四批基线，含竞争）；
# 第五批 rerun2 长距 4 格已耗 2549-2861s。optimizer V3 东京 singles
# 2080 sims/2104s（竞争下），两场景全量 V2 为 4680+7660 场。
ESTIMATE = {"tests": "分钟级", "exhaustive": "100技能x9seed+组合，约10-40min",
            "validation": "100+100场，约5-20min",
            "matrix": "32格x80技能x5seed，约40-120min（竞争时更久）",
            "optimizer": "两场景约12340场，约1-3h（竞争时更久）"}


def hashes():
    out = {}
    for p in ENGINE_FILES + SCRIPT_FILES:
        out[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def run(cmd, label, timeout=None):
    print(f"\n=== [{label}] {' '.join(map(str, cmd))}", flush=True)
    t0 = time.time()
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, timeout=timeout)
    dt = time.time() - t0
    print(f"--- [{label}] exit={r.returncode} {dt:.1f}s", flush=True)
    if r.returncode != 0:
        raise SystemExit(f"阶段 {label} 失败 exit={r.returncode}，中止（不续跑后续阶段）")
    return dt


def gate(frozen, label):
    now = hashes()
    if now != frozen:
        diff = [k for k in frozen if frozen[k] != now.get(k)]
        raise SystemExit(f"冻结门禁失败（{label}）：{diff} 已变化，"
                         "整批数值口径失效，中止并在新引擎上从头重录。")
    print(f"[gate] {label}: 引擎/脚本哈希与冻结一致", flush=True)


def stages(workers, suffix):
    return [
        ("tests", [["python3", "tests/test_engine.py"],
                   ["python3", "exhaustive/test_exhaustive.py"],
                   ["python3", "exhaustive/matrix/test_matrix.py"],
                   ["python3", "optimizer/test_optimizer.py"]]),
        ("exhaustive", [["python3", "exhaustive/exhaustive.py"]
                        + (["--out-suffix", suffix] if suffix else [])]),
        ("validation", [["python3", "validation/validate.py", "--races", "100",
                         "--paired-races", "100", "--seed-base", "20261222"]
                        + (["--out-suffix", suffix] if suffix else [])]),
        # matrix.py 只认 --workers=N / --resume，其余参数被忽略且照样开跑
        ("matrix", [["python3", "exhaustive/matrix/matrix.py",
                     f"--workers={workers}"]]),
        ("optimizer", [
            ["python3", "optimizer/optimizer.py", "run", "--ground", "turf",
             "--distance-type", "mile", "--style", "sashi",
             "--stats", "2200,1700,1700,1300,1700", "--budget", "1500",
             "--workers", str(workers), "--no-cache",
             "--out", "optimizer/results/tokyo-turf-mile-sashi-v3.json"],
            ["python3", "optimizer/optimizer.py", "run", "--ground", "dirt",
             "--distance-type", "short", "--style", "nige",
             "--stats", "2200,1700,1700,1300,1700", "--budget", "1500",
             "--workers", str(workers), "--no-cache",
             "--out", "optimizer/results/dirt-short-nige-v3.json"],
            ["python3", "optimizer/optimizer.py", "report",
             "optimizer/results/tokyo-turf-mile-sashi-v3.json",
             "optimizer/results/dirt-short-nige-v3.json",
             "--out", "optimizer/OPTIMIZER-V3.md"]]),
    ]


def dry_run(workers):
    """小样本：只写 /tmp，不动 canonical；exhaustive/matrix 无小样本模式，
    以 import+池/任务枚举验证入口可跑（全量参数见 --plan）。"""
    tmp = Path("/tmp/baseline5-dryrun"); tmp.mkdir(exist_ok=True)
    frozen = hashes()
    print(json.dumps(frozen, indent=1))
    run(["python3", "simulate.py", "--demo", "--seed", "42"], "dry:simulate-demo")
    run(["python3", "-c",
         "import sys; sys.path.insert(0,'exhaustive'); import exhaustive as e;"
         "s,n,u,c,r,p=e.load_all(); kept,st,_=e.filter_pipeline(s,n,2);"
         "pool,m=e.select_pool(kept); print('exhaustive pool',len(pool),m)"],
        "dry:exhaustive-pool")
    run(["python3", "-c",
         "import sys; sys.path.insert(0,'exhaustive/matrix'); import matrix as m;"
         "print('matrix courses',m.COURSES,'seeds',m.SEEDS,'pool',m.POOL_SIZE)"],
        "dry:matrix-import")
    run(["python3", "validation/validate.py", "--races", "2",
         "--paired-races", "2", "--seed-base", "20261222",
         "--out-dir", str(tmp)], "dry:validation-2+2")
    run(["python3", "optimizer/optimizer.py", "run", "--ground", "turf",
         "--distance-type", "mile", "--style", "sashi", "--budget", "1500",
         "--workers", str(workers), "--n-specific", "2", "--n-generic", "1",
         "--n-evolved", "0", "--no-cache",
         "--out", str(tmp / "optimizer-dry.json")], "dry:optimizer-tiny-pool")
    gate(frozen, "dry-run 后")
    print("DRY-RUN OK：四入口可跑，canonical 未动。产物在", tmp)


def full(workers, skip, start_from, suffix, package):
    frozen = hashes()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = ROOT / f".baseline5-backup-{stamp}"
    if not suffix:  # 覆盖 canonical 前备份；带 suffix 时不覆盖，无需备份
        for rel in CANONICAL:
            src = ROOT / rel
            if src.exists():
                dst = backup / rel; dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        cells = ROOT / "exhaustive/matrix/cells"
        if cells.exists():
            shutil.copytree(cells, backup / "exhaustive/matrix/cells")
        print(f"canonical 已备份至 {backup}")
    manifest = {"frozen_at_utc": stamp, "hashes": frozen, "stages": {}}
    names = [n for n, _ in stages(workers, suffix)]
    for name, cmds in stages(workers, suffix):
        if name in skip or names.index(name) < names.index(start_from):
            print(f"[skip] {name}"); continue
        gate(frozen, f"{name} 前")
        manifest["stages"][name] = [run(c, name) for c in cmds]
        gate(frozen, f"{name} 后")
        (ROOT / "BASELINE5-MANIFEST.json").write_text(
            json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    if package:
        run(["python3", "validation/build_package.py"], "package")
    print("FULL OK。数值须连同 BASELINE5-MANIFEST.json 哈希一并登记，"
          "旧基线仅对照不混比。")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--skip", action="append", default=[])
    ap.add_argument("--from", dest="start_from", default="tests")
    ap.add_argument("--out-suffix", default="",
                    help="exhaustive/validation 侧车后缀（matrix/optimizer 无此参数，仍覆盖）")
    ap.add_argument("--package", action="store_true", help="末尾重打包 repo-package")
    a = ap.parse_args()
    if a.plan or not (a.dry_run or a.full):
        for name, cmds in stages(a.workers, a.out_suffix):
            print(f"\n[{name}] 估计 {ESTIMATE[name]}")
            for c in cmds: print(" ", " ".join(c))
        print("\n当前哈希："); print(json.dumps(hashes(), indent=1))
    elif a.dry_run:
        dry_run(min(a.workers, 2))
    else:
        full(a.workers, set(a.skip), a.start_from, a.out_suffix, a.package)
