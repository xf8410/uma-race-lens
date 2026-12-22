#!/usr/bin/env python3
"""Validation harness for the uma-track-model parallel build.

Loads generator/horses/field9.json (9 runners), runs many simulated races on
one course with different seeds through engine/simulate.py, and reports:
  * per-horse finishing-rank distribution (counts, mean rank, win/top-3 rate)
  * skill-activation events (counts per horse / per skill, per-race rate)
  * a paired with-skills vs skills-stripped comparison for one target horse
    using common random numbers (same seed for both arms).

The engine interface was not frozen when this harness was written, so it
adapts: it first tries to import engine/simulate.py and call a race function
whose parameters it can fill by name; failing that it drives the CLI
(--field/--seed style options if advertised in --help, else --demo) and
parses JSON from stdout. Whatever strategy was used, and every blocker hit,
is recorded in the outputs. Nothing is fabricated: if the engine or the
field cannot be run, results.json says so with status="blocked".

Outputs (next to this file by default):
  results.json   machine-readable numbers + provenance (path/size/sha256)
  VALIDATION.md  human-readable summary of the same run

These are simulator-internal consistency numbers. They are NOT measured
in-game activation rates or win rates, and they say nothing about a real
client version unless data/MANIFEST.md pins one.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import io
import hashlib
import importlib.util
import inspect
import json
import math
import statistics
import subprocess
import sys
import tempfile
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

FIELD_CANDIDATES = [
    "generator/horses/field9.json",
    "generator/field9.json",
    "horses/field9.json",
    "field9.json",
]
ENGINE_CANDIDATES = ["simulate.py", "engine/simulate.py"]
MANIFEST_CANDIDATES = ["data/MANIFEST.md", "MANIFEST.md"]
CALIBER_VERSION = "batch5-patches01-06+gallop-2026-12-22"
CALIBER_NOTE = ("口径 batch5-patches01-06+gallop-2026-12-22：patches01-06 全合并+Gallop实物修正（效果映射21当前/22当前自然减速/31加速、封堵上限随gap线性、减速度hp地板最后、初始跑道1/18道宽/闸；见 il2cpp/gallop-slice/）"
                "（含随机10m发动区/领头豁免/冲刺起点修正/S-24子集4键清零；"
                "S-13反事实与积蓄/全开为opt-in默认关）+ paramdefine白名单119/119放开。"
                "本文件（results.json/VALIDATION.md）为第五批统一重录；第四批及更早"
                "基线（有效28/无效61/不能11等）仅对照、不得混比。"
                "矩阵/优化器第五批重录见 DELIVERY.md 第五批章节登记状态。"
                "模型内相对量，非真实胜率。")
SKILL_KEYS = ("skills", "skill_ids", "skillIds", "equipped_skills",
              "skill_list", "owned_skills")
RACE_FUNC_NAMES = ("simulate_race", "run_race", "simulate", "run_simulation",
                   "race", "simulate_field", "run", "main_race")


def file_info(path: Path) -> dict:
    data = path.read_bytes()
    try:
        rel = str(path.resolve().relative_to(Path(__file__).resolve().parent.parent))
    except ValueError:
        rel = path.name
    return {"path": rel, "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def find_first(root: Path, candidates) -> Path | None:
    for rel in candidates:
        p = root / rel
        if p.is_file():
            return p
    return None


# ---------------------------------------------------------------- field ----
def load_field(path: Path):
    """Return (raw_json, [horse_dict, ...])."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    horses = None
    if isinstance(raw, list):
        horses = raw
    elif isinstance(raw, dict):
        for key in ("horses", "field", "runners", "entries", "uma", "members"):
            if isinstance(raw.get(key), list):
                horses = raw[key]
                break
        if horses is None and all(isinstance(v, dict) for v in raw.values()):
            horses = list(raw.values())
    if not horses:
        raise ValueError(f"cannot find a runner list in {path}")
    norm = []
    for i, h in enumerate(horses):
        if isinstance(h, dict):
            norm.append(h)
        else:
            norm.append({"name": str(h)})
    return raw, norm


def horse_label(h: dict, idx: int) -> str:
    for key in ("name", "horse_name", "chara_name", "label", "id",
                "horse_id", "card_id", "chara_id"):
        if h.get(key) not in (None, ""):
            return str(h[key])
    return f"runner_{idx + 1}"


def horse_skills(h: dict) -> list:
    for key in SKILL_KEYS:
        v = h.get(key)
        if isinstance(v, list):
            return v
        if isinstance(v, dict):
            return list(v.values())
    return []


def strip_skills(raw, horses, target_idx: int):
    """Deep-copy the field payload with only the target horse's skills removed."""
    payload = copy.deepcopy(raw)
    # locate the same list object inside the copy
    lst = None
    if isinstance(payload, list):
        lst = payload
    elif isinstance(payload, dict):
        for key in ("horses", "field", "runners", "entries", "uma", "members"):
            if isinstance(payload.get(key), list):
                lst = payload[key]
                break
    if lst is None or target_idx >= len(lst) or not isinstance(lst[target_idx], dict):
        # fall back to a plain list payload
        payload = copy.deepcopy(horses)
        lst = payload
    for key in SKILL_KEYS:
        if key in lst[target_idx]:
            lst[target_idx][key] = []
    return payload


def convert_horse(h: dict) -> dict:
    """generator field9 horse -> engine.simulate horse spec."""
    style = h.get("running_style", h.get("style", 2))
    if isinstance(style, dict):
        style = style.get("id", 2)
    stats = dict(h.get("stats", {}))
    if "wiz" not in stats and "intelligence" in stats:
        stats["wiz"] = stats["intelligence"]
    apt = (h.get("aptitudes") or {}).get("distance") or {}
    dist_apt = {1: apt.get("short", "A"), 2: apt.get("mile", "A"),
                3: apt.get("middle", "A"), 4: apt.get("long", "A")}
    skills = []
    for sk in horse_skills(h):
        if isinstance(sk, dict) and ("condition" in sk or "effects" in sk):
            skills.append(sk)
        elif isinstance(sk, dict):
            skills.append({"id": sk.get("skill_id", sk.get("id"))})
        else:
            skills.append({"id": sk})
    return {"name": h.get("name"), "style": style, "stats": stats,
            "distance_aptitude": dist_apt, "skills": skills}


def payload_horses(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("horses", "field", "runners", "entries"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


def course_hint(raw, horses):
    """Best-effort course identifier from the field payload, else None."""
    if isinstance(raw, dict):
        for key in ("course", "course_id", "track", "race_course_set_id",
                    "distance", "distance_m"):
            if raw.get(key) not in (None, ""):
                return raw[key]
    return None


# --------------------------------------------------------------- results ---
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def normalize_result(res, labels, aliases=None):
    """Normalize one race result to {label: {rank, time}}, [skill events].

    Accepts dict/list shapes with common key spellings. Returns None if the
    shape is unrecognizable (caller records the raw type as a blocker).
    """
    events = []
    entries = None
    if isinstance(res, dict):
        for key in ("skill_events", "events", "activations",
                    "skill_activations", "log"):
            if isinstance(res.get(key), list):
                events.extend(
                    e for e in res[key] if isinstance(e, dict)
                    and not str(e.get("type", "")).startswith("temptation"))
        for key in ("results", "rankings", "ranking", "finish_order",
                    "order", "placements", "horses", "runners", "entries",
                    "finishers", "standings"):
            if isinstance(res.get(key), list) and res[key]:
                entries = res[key]
                break
        if entries is None and isinstance(res.get("result"), (dict, list)):
            return normalize_result(res["result"], labels, aliases)
    elif isinstance(res, (list, tuple)):
        entries = list(res)
    if not entries:
        return None

    out = {}
    for pos, e in enumerate(entries):
        if isinstance(e, dict):
            label = None
            for key in ("name", "horse_name", "label", "horse", "id",
                        "horse_id", "card_id", "chara_id", "runner"):
                if e.get(key) not in (None, ""):
                    label = str(e[key])
                    break
            if label is None:
                idx = e.get("index", e.get("idx", e.get("gate", pos)))
                label = labels[int(idx)] if isinstance(idx, int) and int(idx) < len(labels) else f"runner_{pos + 1}"
            rank = None
            for key in ("rank", "position", "place", "finish_rank",
                        "finish_position", "order", "result_rank"):
                if _num(e.get(key)) is not None:
                    rank = int(e[key])
                    break
            if rank is None:
                rank = pos + 1  # list assumed to be in finish order
            time_v = None
            for key in ("finish_time", "time", "finishTime", "time_s",
                        "elapsed", "goal_time"):
                if _num(e.get(key)) is not None:
                    time_v = float(e[key])
                    break
            for key in ("skill_events", "events", "activations",
                        "activated_skills", "skills_activated"):
                if isinstance(e.get(key), list):
                    for ev in e[key]:
                        if isinstance(ev, dict):
                            ev = dict(ev)
                            ev.setdefault("horse", label)
                            events.append(ev)
                        else:
                            events.append({"horse": label, "skill": ev})
            out[label] = {"rank": rank, "time": time_v}
        else:  # bare name/id in finish order
            out[str(e)] = {"rank": pos + 1, "time": None}
    if not out:
        return None
    if aliases:  # remap card_id / index style identifiers to field labels
        out = {aliases.get(k, k): v for k, v in out.items()}
        for ev in events:
            h = event_horse(ev)
            if h in aliases:
                ev["horse"] = aliases[h]
    result = {"finish": out, "events": events}
    if isinstance(res, dict):
        if isinstance(res.get("meta"), dict):
            result["meta"] = res["meta"]
        if isinstance(res.get("skill_report"), list):
            result["skill_report"] = res["skill_report"]
    return result


def event_horse(ev):
    for key in ("horse", "name", "horse_name", "runner", "id", "horse_id"):
        if ev.get(key) not in (None, ""):
            return str(ev[key])
    return "unknown"


def event_skill(ev):
    name = ev.get("skill") or ev.get("skill_name")
    sid = ev.get("skill_id", ev.get("id"))
    if name and sid not in (None, ""):
        return f"{sid}:{name}"
    if name:
        return str(name)
    if sid not in (None, ""):
        return str(sid)
    return "unknown"


# ---------------------------------------------------------------- engine ---
class Engine:
    """Adapter over engine/simulate.py: import-call first, CLI second."""

    def __init__(self, engine_path: Path, labels, course, aliases=None,
                 root=None):
        self.path = engine_path
        self.root = root or engine_path.parent
        self._pkg_func = None
        self.labels = labels
        self.course = course
        self.aliases = aliases or {}
        self.strategy = None
        self.notes = []
        self._func = None
        self._cli_opts = None
        self._tmpdir = tempfile.mkdtemp(prefix="uma-validate-")

    # -- engine-package strategy (uma-track-model native interface) ----------
    def _try_package(self, probe_payload, probe_seed):
        """from engine import simulate; simulate(race_config, horses, seed)"""
        if not (self.root / "engine" / "__init__.py").is_file():
            return False
        for name in [n for n in sys.modules
                     if n == "engine" or n.startswith("engine.")]:
            del sys.modules[name]
        sys.path.insert(0, str(self.root))
        saved_argv = sys.argv
        sys.argv = [str(self.path)]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                mod = importlib.import_module("engine")
            fn = getattr(mod, "simulate", None)
            if not callable(fn):
                self.notes.append("engine package has no simulate()")
                return False
            res = self._run_package(fn, probe_payload, probe_seed)
        finally:
            sys.argv = saved_argv
            sys.path.pop(0)
        if normalize_result(res, self.labels, self.aliases):
            self._pkg_func = fn
            self.strategy = "package:engine.simulate(race_config,horses,seed)"
            return True
        self.notes.append("engine.simulate probe returned unparseable result")
        return False

    def _run_package(self, fn, payload, seed):
        horses = [convert_horse(h) for h in payload_horses(payload)]
        cfg = {"course_id": self.course if self.course is not None else 10602,
               "sample_every_ticks": 100000}  # validation does not use samples
        return fn(cfg, horses, seed=seed)

    # -- import strategy ----------------------------------------------------
    def _try_import(self, probe_payload, probe_seed):
        spec = importlib.util.spec_from_file_location("uma_engine_simulate",
                                                      self.path)
        mod = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(self.path.parent))
        saved_argv = sys.argv
        sys.argv = [str(self.path)]  # engine top-level argparse must not eat ours
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                spec.loader.exec_module(mod)
        finally:
            sys.argv = saved_argv
            sys.path.pop(0)
        candidates = [getattr(mod, n, None) for n in RACE_FUNC_NAMES]
        candidates = [c for c in candidates if callable(c)]
        if not candidates:  # any public callable mentioning race/sim
            candidates = [getattr(mod, n) for n in dir(mod)
                          if not n.startswith("_")
                          and callable(getattr(mod, n))
                          and ("race" in n.lower() or "sim" in n.lower())]
        for fn in candidates:
            try:
                res = self._call(fn, probe_payload, probe_seed)
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - probing
                self.notes.append(
                    f"import probe {fn.__name__}: {type(exc).__name__}: {exc}")
                continue
            if normalize_result(res, self.labels, self.aliases):
                self._func = fn
                self.strategy = f"import:{fn.__name__}"
                return True
            self.notes.append(
                f"import probe {fn.__name__}: returned unparseable "
                f"{type(res).__name__}")
        return False

    def _call(self, fn, payload, seed):
        params = inspect.signature(fn).parameters
        kwargs, positional = {}, []
        filled_payload = filled_seed = False
        for name, p in params.items():
            if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                continue
            low = name.lower()
            if any(k in low for k in ("field", "horse", "runner", "entries",
                                      "uma", "participants")):
                kwargs[name] = payload
                filled_payload = True
            elif "seed" in low or low == "rng":
                kwargs[name] = seed
                filled_seed = True
            elif any(k in low for k in ("course", "track", "distance")):
                if self.course is not None:
                    kwargs[name] = self.course
            elif p.default is inspect.Parameter.empty:
                positional.append(name)  # required but unknown: guess below
        # fill leftover required params positionally: payload, then seed
        guesses = []
        if not filled_payload:
            guesses.append(payload)
        if not filled_seed:
            guesses.append(seed)
        args = []
        for name in positional:
            if not guesses:
                raise TypeError(f"cannot fill required parameter {name!r}")
            args.append(guesses.pop(0))
        return fn(*args, **kwargs)

    # -- CLI strategy ---------------------------------------------------------
    def _cli_help(self):
        proc = subprocess.run([sys.executable, str(self.path), "--help"],
                              capture_output=True, text=True, timeout=60)
        return (proc.stdout or "") + (proc.stderr or "")

    def _try_cli(self, probe_payload, probe_seed):
        help_text = self._cli_help()
        self.notes.append("cli --help excerpt: "
                          + " ".join(help_text.split())[:400])
        opts = {}
        for flag in ("--field", "--horses", "--input", "--field-file",
                     "--seed", "--course", "--course-id", "--distance",
                     "--demo", "--json", "--races", "--n"):
            if flag in help_text:
                opts[flag] = True
        self._cli_opts = opts
        res = self._run_cli(probe_payload, probe_seed)
        if res is not None and normalize_result(res, self.labels, self.aliases):
            self.strategy = "cli:" + ",".join(sorted(opts)) or "cli:bare"
            return True
        return False

    def _run_cli(self, payload, seed):
        opts = self._cli_opts or {}
        cmd = [sys.executable, str(self.path)]
        field_flag = next((f for f in ("--field", "--horses", "--input",
                                       "--field-file") if f in opts), None)
        if field_flag:
            tmp = Path(self._tmpdir) / f"field_{seed}_{abs(hash(json.dumps(payload, sort_keys=True, default=str))) % 10**8}.json"
            tmp.write_text(json.dumps(payload, ensure_ascii=False),
                           encoding="utf-8")
            cmd += [field_flag, str(tmp)]
        elif "--demo" in opts:
            cmd.append("--demo")
        if "--seed" in opts:
            cmd += ["--seed", str(seed)]
        course_flag = next((f for f in ("--course", "--course-id",
                                        "--distance") if f in opts), None)
        if course_flag and self.course is not None:
            cmd += [course_flag, str(self.course)]
        # note: --json may take a path argument; stdout parsing only here
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            self.notes.append(
                f"cli rc={proc.returncode} cmd={' '.join(cmd)} "
                f"stderr={proc.stderr.strip()[:300]}")
            return None
        return parse_json_from_text(proc.stdout)

    # -- unified --------------------------------------------------------------
    def probe(self, payload, seed):
        try:
            if self._try_package(payload, seed):
                return True
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            self.notes.append(
                f"engine package failed: {type(exc).__name__}: {exc}")
        try:
            if self._try_import(payload, seed):
                return True
        except (Exception, SystemExit) as exc:  # noqa: BLE001
            self.notes.append(f"import failed: {type(exc).__name__}: {exc}")
        try:
            if self._try_cli(payload, seed):
                return True
        except Exception as exc:  # noqa: BLE001
            self.notes.append(f"cli failed: {type(exc).__name__}: {exc}")
        return False

    def run(self, payload, seed):
        """Return normalized race dict or None."""
        if self._pkg_func is not None:
            res = self._run_package(self._pkg_func, payload, seed)
        elif self._func is not None:
            res = self._call(self._func, payload, seed)
        else:
            res = self._run_cli(payload, seed)
        return (normalize_result(res, self.labels, self.aliases)
                if res is not None else None)

    @property
    def accepts_custom_field(self):
        if self._pkg_func is not None or self._func is not None:
            return True
        return bool(self._cli_opts) and any(
            f in self._cli_opts
            for f in ("--field", "--horses", "--input", "--field-file"))


def parse_json_from_text(text):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # last balanced {...} or [...] block
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.rfind(opener)
        while start != -1:
            depth = 0
            for i in range(start, len(text)):
                if text[i] == opener:
                    depth += 1
                elif text[i] == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1])
                        except json.JSONDecodeError:
                            break
            start = text.rfind(opener, 0, start)
    return None


# ----------------------------------------------------------------- stats ---
def summarize(races, labels, skill_names=None):
    per_horse = {}
    for label in labels:
        ranks = [r["finish"][label]["rank"] for r in races
                 if label in r["finish"]]
        times = [r["finish"][label]["time"] for r in races
                 if label in r["finish"]
                 and r["finish"][label]["time"] is not None]
        dist = Counter(ranks)
        per_horse[label] = {
            "races": len(ranks),
            "rank_distribution": {str(k): dist.get(k, 0)
                                  for k in range(1, len(labels) + 1)},
            "mean_rank": round(statistics.fmean(ranks), 4) if ranks else None,
            "win_rate": round(dist.get(1, 0) / len(ranks), 4) if ranks else None,
            "top3_rate": round(sum(dist.get(k, 0) for k in (1, 2, 3))
                               / len(ranks), 4) if ranks else None,
            "mean_finish_time": round(statistics.fmean(times), 4) if times else None,
            "finish_time_stdev": (round(statistics.pstdev(times), 4)
                                  if len(times) > 1 else None),
        }
    ev_by_horse, ev_by_skill, ev_by_horse_skill = Counter(), Counter(), Counter()
    races_with_events = 0
    sample_events = []
    for r in races:
        if r["events"]:
            races_with_events += 1
        for ev in r["events"]:
            h, s = event_horse(ev), event_skill(ev)
            sid = s.split(":", 1)[0]
            if skill_names and sid in skill_names:
                s = f"{sid}:{skill_names[sid]}"
            ev_by_horse[h] += 1
            ev_by_skill[s] += 1
            ev_by_horse_skill[f"{h} :: {s}"] += 1
            if len(sample_events) < 20:
                sample_events.append(ev)
    total_events = sum(ev_by_skill.values())
    return {
        "races_completed": len(races),
        "per_horse": per_horse,
        "skill_events": {
            "total": total_events,
            "mean_per_race": round(total_events / len(races), 4) if races else None,
            "races_with_any_event": races_with_events,
            "by_horse": dict(ev_by_horse.most_common()),
            "by_skill": dict(ev_by_skill.most_common()),
            "by_horse_skill": dict(ev_by_horse_skill.most_common()),
            "sample_events": sample_events,
        },
    }


REASON_CATEGORIES = [
    ("地面不满足", "限制不满足:地面(草/泥)"),
    ("跑法不满足", "限制不满足:跑法"),
    ("距离不满足", "限制不满足:距离"),
    ("位置意识稀释", "放缓稀释"),
    ("放缓", "放缓稀释"),
    ("目标速度已达上限", "目标速度上限"),
    ("持续期错位", "持续期错位"),
    ("回复溢出", "回复溢出"),
    ("体力已满", "回复溢出"),
    ("封堵", "封堵受限"),
    ("加速未完成", "加速未完成打折"),
    ("未映射", "效果类型未映射(STUB)"),
    ("智力判定", "智力判定未通过"),
    ("条件全程未满足", "条件未满足"),
]


def reason_category(reason: str) -> str:
    for needle, cat in REASON_CATEGORIES:
        if needle in str(reason):
            return cat
    return f"其他:{reason}"


def effectiveness_summary(races, skill_names=None):
    """Aggregate engine skill_report across races into the three tiers:
    能发动 (triggered) / 效果生效 (effective) / 产生收益 (benefit_m, an
    in-simulator estimate), plus an invalid-skill classification."""
    agg = {}
    event_kinds = defaultdict(set)
    for r in races:
        for ev in r["events"]:
            sid = ev.get("skill_id")
            key = (event_horse(ev),
                   str(sid) if sid not in (None, "") else str(ev.get("skill")))
            for e in ev.get("effects") or []:
                if isinstance(e, dict) and e.get("kind"):
                    event_kinds[key].add(e["kind"])
        for rep in r.get("skill_report") or []:
            sid = rep.get("skill_id")
            disp = (skill_names or {}).get(str(sid)) or rep.get("skill")
            key = (str(rep.get("horse")),
                   str(sid) if sid not in (None, "") else str(rep.get("skill")))
            a = agg.setdefault(key, {
                "horse": key[0],
                "skill": f"{sid}:{disp}" if sid not in (None, "") else key[1],
                "races": 0,
                "passive_races": 0, "triggered_races": 0, "activations": 0,
                "effective_activations": 0, "benefit_m_total": 0.0,
                "never_reasons": Counter(), "ineffective_reasons": Counter(),
            })
            a["races"] += 1
            a["passive_races"] += 1 if rep.get("passive") else 0
            a["triggered_races"] += 1 if rep.get("triggered") else 0
            a["activations"] += int(rep.get("activations") or 0)
            a["effective_activations"] += int(
                rep.get("effective_activations") or 0)
            a["benefit_m_total"] += float(rep.get("benefit_m_total") or 0.0)
            if rep.get("never_triggered_reason"):
                a["never_reasons"][reason_category(
                    rep["never_triggered_reason"])] += 1
            for reason in rep.get("ineffective_reasons") or []:
                a["ineffective_reasons"][reason_category(reason)] += 1
    rows = []
    for key, a in sorted(agg.items()):
        kinds = event_kinds.get(key, set())
        heal_only = bool(kinds) and kinds <= {"heal"}
        mean_benefit = (a["benefit_m_total"] / a["effective_activations"]
                        if a["effective_activations"] else None)
        if a["passive_races"] == a["races"]:
            verdict = "被动:开赛结算(不计三层)"
        elif a["activations"] == 0:
            top = a["never_reasons"].most_common(1)
            cat = top[0][0] if top else "条件未满足"
            verdict = (f"无效:不能发动({cat})" if cat.startswith("限制不满足")
                       else f"未发动:{cat}")
        elif a["effective_activations"] == 0:
            verdict = "无效:能发动但效果不生效"
        elif heal_only:
            verdict = "生效:回复类(收益以体力计,不折米)"
        elif mean_benefit is not None and mean_benefit < 0.1:
            verdict = "生效但收益可忽略(<0.1m/次)"
        else:
            verdict = "有效:发动/生效/有收益"
        rows.append({
            "horse": a["horse"], "skill": a["skill"], "races": a["races"],
            "trigger_rate": round(a["triggered_races"] / a["races"], 4),
            "activations": a["activations"],
            "effective_activations": a["effective_activations"],
            "effective_rate_of_activations": (
                round(a["effective_activations"] / a["activations"], 4)
                if a["activations"] else None),
            "benefit_m_total": round(a["benefit_m_total"], 3),
            "mean_benefit_m_per_effective": (
                round(mean_benefit, 4) if mean_benefit is not None else None),
            "never_triggered_reasons": dict(a["never_reasons"]),
            "ineffective_reasons": dict(a["ineffective_reasons"]),
            "effect_kinds_seen": sorted(kinds),
            "verdict": verdict,
        })
    invalid = [r for r in rows if r["verdict"].startswith("无效")
               or r["verdict"].startswith("生效但收益可忽略")]
    # examples: up to 3 per verdict class, most-affected first
    examples, seen = [], Counter()
    for r in sorted(invalid, key=lambda x: -x["races"]):
        cls = r["verdict"].split("(")[0]
        if seen[cls] < 3:
            examples.append(r)
            seen[cls] += 1
    metas = [r["meta"] for r in races if r.get("meta")]
    stub_counter = Counter()
    for m in metas:
        stub_counter.update(m.get("stub_hits") or [])
    return {
        "per_horse_skill": rows,
        "invalid_skills": invalid,
        "invalid_examples": examples,
        "verdict_counts": dict(Counter(r["verdict"] for r in rows)),
        "engine_meta_sample": metas[0] if metas else None,
        "stub_hits_across_races": dict(stub_counter),
        "tiers_note": ("能发动=triggered; 效果生效=effective; "
                       "产生收益=benefit_m 估算(引擎 STUB S-13,推断级),"
                       "配对 CRN 差为模拟内反事实校验"),
    }


SOURCE_GRADES = [
    {"grade": "代码实物",
     "items": "race-paramdefine 数值、courses 赛道几何、skill_data 条件/效果数值、"
              "master 表字段;以引擎 meta 的 param_source/course_source/"
              "skill_db_source 实际加载路径为准"},
    {"grade": "社区参考",
     "items": "《大赛理论 5.1》公式、POSITION-KEEP 文档、1马身=2.5m 等惯例;"
              "与代码/参数表冲突时以代码为准"},
    {"grade": "推断",
     "items": "benefit_m 收益估算模型(STUB S-13)、未映射效果类型、STUBS.md "
              "登记的占位机制、meta.stub_hits 命中的简化;结论仅作模拟内比较"},
]


def paired_summary(with_races, without_races, target_label, seeds):
    rows = []
    for seed, a, b in zip(seeds, with_races, without_races):
        if not a or not b:
            continue
        fa, fb = a["finish"].get(target_label), b["finish"].get(target_label)
        if not fa or not fb:
            continue
        rows.append({
            "seed": seed,
            "rank_with_skills": fa["rank"],
            "rank_without_skills": fb["rank"],
            "rank_gain": fb["rank"] - fa["rank"],  # >0: skills helped
            "time_with_skills": fa["time"],
            "time_without_skills": fb["time"],
            "time_gain_s": (round(fb["time"] - fa["time"], 4)
                            if fa["time"] is not None and fb["time"] is not None
                            else None),  # >0: skills made her faster
            "target_skill_events_with": sum(
                1 for e in a["events"] if event_horse(e) == target_label),
        })
    if not rows:
        return {"target": target_label, "pairs": 0, "rows_sample": []}
    rank_gains = [r["rank_gain"] for r in rows]
    time_gains = [r["time_gain_s"] for r in rows if r["time_gain_s"] is not None]
    return {
        "target": target_label,
        "pairs": len(rows),
        "mean_rank_gain": round(statistics.fmean(rank_gains), 4),
        "median_rank_gain": statistics.median(rank_gains),
        "rank_better_with_skills": sum(1 for g in rank_gains if g > 0),
        "rank_same": sum(1 for g in rank_gains if g == 0),
        "rank_worse_with_skills": sum(1 for g in rank_gains if g < 0),
        "mean_time_gain_s": (round(statistics.fmean(time_gains), 4)
                             if time_gains else None),
        "median_time_gain_s": (statistics.median(time_gains)
                               if time_gains else None),
        "time_gain_stdev_s": (round(statistics.pstdev(time_gains), 4)
                              if len(time_gains) > 1 else None),
        "rows_sample": rows[:20],
        "note": ("Common random numbers: identical seed in both arms. "
                 "Pairing only cancels shared randomness to the extent the "
                 "engine consumes its RNG stream identically in both arms."),
    }


# ------------------------------------------------------------------ main ---
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    here = Path(__file__).resolve().parent
    ap.add_argument("--root", default=str(here.parent),
                    help="uma-track-model root (default: parent of validation/)")
    ap.add_argument("--out-dir", default=str(here))
    ap.add_argument("--races", type=int, default=200,
                    help="number of seeded races for the distribution")
    ap.add_argument("--paired-races", type=int, default=200,
                    help="number of CRN seed pairs for with/without skills")
    ap.add_argument("--seed-base", type=int, default=20261222)
    ap.add_argument("--out-suffix", default="",
                    help="输出文件后缀，如 -rerecord-2026-12-22")
    ap.add_argument("--course", default=None,
                    help="course id/distance passed to the engine if it "
                         "accepts one (default: field hint, else engine "
                         "default)")
    args = ap.parse_args(argv)

    root, out_dir = Path(args.root), Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "caliber_version": CALIBER_VERSION,
        "caliber_note": CALIBER_NOTE,
        "order_rate_mode": "rank_round",
        "status": "blocked",
        "root": ".",
        "inputs": {},
        "blockers": [],
        "notes": [],
        "caveats": [
            "Simulator-internal numbers only; not measured in-game "
            "activation or win rates. [推断级结论]",
            "能发动 != 效果生效 != 产生收益; benefit_m is an in-simulator "
            "estimate (engine STUB S-13), cross-checked by paired CRN. "
            "[推断]",
            "Mechanism formulas from community theory are [社区参考]; "
            "parameter/course/skill values actually loaded are [代码实物] "
            "per engine meta sources; conflicts resolve to code.",
        ],
    }

    field_path = find_first(root, FIELD_CANDIDATES)
    engine_path = find_first(root, ENGINE_CANDIDATES)
    manifest_path = find_first(root, MANIFEST_CANDIDATES)
    for name, p in (("field9", field_path), ("engine", engine_path),
                    ("data_manifest", manifest_path)):
        result["inputs"][name] = file_info(p) if p else None
    for _n, _rel in (("engine_sim", "engine/sim.py"),
                     ("engine_skills", "engine/skills.py")):
        _p = root / _rel
        result["inputs"][_n] = file_info(_p) if _p.exists() else None
    if not field_path:
        result["blockers"].append(
            f"field9 not found under {root} (tried {FIELD_CANDIDATES})")
    if not engine_path:
        result["blockers"].append(
            f"engine not found under {root} (tried {ENGINE_CANDIDATES})")
    if not manifest_path:
        result["notes"].append("data/MANIFEST.md not found at validation time")

    races, paired = [], None
    if field_path and engine_path:
        try:
            raw, horses = load_field(field_path)
        except Exception as exc:  # noqa: BLE001
            result["blockers"].append(f"field9 parse failed: {exc}")
            raw, horses = None, []
        if horses:
            labels = [horse_label(h, i) for i, h in enumerate(horses)]
            result["field"] = {
                "runners": len(horses),
                "labels": labels,
                "skills_per_runner": {labels[i]: len(horse_skills(h))
                                      for i, h in enumerate(horses)},
                "course_hint": course_hint(raw, horses),
            }
            if len(horses) != 9:
                result["notes"].append(
                    f"field has {len(horses)} runners, expected 9")
            course = args.course
            if course is not None and course.isdigit():
                course = int(course)
            if course is None:
                course = course_hint(raw, horses)
            aliases = {}
            for i, h in enumerate(horses):
                for key in ("card_id", "chara_id", "id", "horse_id"):
                    if h.get(key) not in (None, ""):
                        aliases.setdefault(str(h[key]), labels[i])
                aliases.setdefault(str(i), labels[i])
            result["course_used"] = course if course is not None else 10602
            result["course_note"] = ("engine demo default 东京芝1600"
                                     if course is None else "explicit/field hint")
            engine = Engine(engine_path, labels, course, aliases, root=root)
            seeds = [args.seed_base + i for i in range(args.races)]
            if engine.probe(raw, seeds[0]):
                result["engine_strategy"] = engine.strategy
                failures = 0
                for seed in seeds:
                    try:
                        r = engine.run(raw, seed)
                    except (Exception, SystemExit) as exc:  # noqa: BLE001
                        r = None
                        result["notes"].append(
                            f"race seed={seed} raised {type(exc).__name__}: {exc}")
                    if r:
                        races.append(r)
                    else:
                        failures += 1
                result["race_failures"] = failures
                if races:
                    skill_names = {}
                    for h in horses:
                        for sk in horse_skills(h):
                            if isinstance(sk, dict) and sk.get("name"):
                                skill_names[str(sk.get("skill_id",
                                                       sk.get("id")))] = sk["name"]
                    result["distribution"] = summarize(races, labels,
                                                       skill_names)
                    result["effectiveness"] = effectiveness_summary(
                        races, skill_names)
                    result["source_grades"] = SOURCE_GRADES
                    result["seeds"] = {"base": args.seed_base,
                                       "count": args.races,
                                       "distribution_seeds": seeds,
                                       "paired_base": args.seed_base + 100000,
                                       "paired_count": args.paired_races,
                                       "rng": "CRN子流(engine/rng.py)，配对两臂同seed"}
                # paired CRN: strip only the first skilled horse's skills
                target_idx = next(
                    (i for i, h in enumerate(horses) if horse_skills(h)), 0)
                if engine.accepts_custom_field:
                    stripped = strip_skills(raw, horses, target_idx)
                    pseeds = [args.seed_base + 100000 + i
                              for i in range(args.paired_races)]
                    with_r, without_r = [], []
                    for seed in pseeds:
                        try:
                            with_r.append(engine.run(raw, seed))
                            without_r.append(engine.run(stripped, seed))
                        except (Exception, SystemExit) as exc:  # noqa: BLE001
                            result["notes"].append(
                                f"paired seed={seed} raised "
                                f"{type(exc).__name__}: {exc}")
                            with_r.append(None)
                            without_r.append(None)
                    paired = paired_summary(with_r, without_r,
                                            labels[target_idx], pseeds)
                    paired["target_skills_removed"] = [
                        str(s.get("id", s.get("skill_id", s)))
                        if isinstance(s, dict) else str(s)
                        for s in horse_skills(horses[target_idx])]
                    result["paired_crn"] = paired
                else:
                    result["blockers"].append(
                        "engine CLI does not accept a custom field "
                        "(demo-only), so the with/without-skills paired "
                        "comparison cannot be run")
            else:
                result["blockers"].append(
                    "engine could not be driven via import or CLI; "
                    "see notes for probe failures")
            result["notes"].extend(engine.notes)

    if races and paired and paired.get("pairs"):
        result["status"] = "ok"
    elif races:
        result["status"] = "partial"

    (out_dir / f"results{args.out_suffix}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / f"VALIDATION{args.out_suffix}.md").write_text(render_md(result),
                                           encoding="utf-8")
    print(f"status={result['status']} races={len(races)} "
          f"paired_pairs={(paired or {}).get('pairs', 0)}")
    for b in result["blockers"]:
        print(f"BLOCKER: {b}")
    return 0 if result["status"] == "ok" else 2


def render_md(r: dict) -> str:
    lines = ["# Validation · uma-track-model", "",
             f"- Generated (UTC): {r['generated_at_utc']}",
             f"- Status: **{r['status']}**",
             f"- Caliber: **{r.get('caliber_version', '旧口径(未登记)')}** "
             f"order_rate_mode={r.get('order_rate_mode', 'continuous(旧)')}",
             f"> {r.get('caliber_note', '')}",
             f"- Engine strategy: {r.get('engine_strategy', 'n/a')}", "",
             "## Inputs (provenance)", "",
             "| input | path | bytes | sha256 |", "|---|---|---|---|"]
    for name, info in r["inputs"].items():
        if info:
            lines.append(f"| {name} | `{info['path']}` | {info['size_bytes']} "
                         f"| `{info['sha256']}` |")
        else:
            lines.append(f"| {name} | MISSING | - | - |")
    if r.get("field"):
        f = r["field"]
        lines += ["", f"Field: {f['runners']} runners, course hint: "
                  f"`{f['course_hint']}`", "",
                  "Skills per runner: " + ", ".join(
                      f"{k}={v}" for k, v in f["skills_per_runner"].items())]
    dist = r.get("distribution")
    if dist:
        lines += ["", f"## Rank distribution ({dist['races_completed']} races, "
                  f"seeds {r['seeds']['base']}.."
                  f"{r['seeds']['base'] + r['seeds']['count'] - 1})", "",
                  "| runner | mean rank | win% | top3% | mean time | rank counts 1..N |",
                  "|---|---|---|---|---|---|"]
        for label, s in dist["per_horse"].items():
            counts = " ".join(str(s["rank_distribution"][k])
                              for k in sorted(s["rank_distribution"],
                                              key=int))
            lines.append(
                f"| {label} | {s['mean_rank']} | "
                f"{None if s['win_rate'] is None else round(s['win_rate'] * 100, 1)} | "
                f"{None if s['top3_rate'] is None else round(s['top3_rate'] * 100, 1)} | "
                f"{s['mean_finish_time']} | {counts} |")
        ev = dist["skill_events"]
        lines += ["", "## Skill activation events", "",
                  f"- Total events: {ev['total']} "
                  f"(mean {ev['mean_per_race']}/race; "
                  f"{ev['races_with_any_event']} races with >=1 event)",
                  f"- By horse: `{json.dumps(ev['by_horse'], ensure_ascii=False)}`",
                  f"- By skill: `{json.dumps(ev['by_skill'], ensure_ascii=False)}`"]
    eff = r.get("effectiveness")
    if eff:
        meta = eff.get("engine_meta_sample") or {}
        lines += ["", "## 有效性三层:能发动 / 效果生效 / 产生收益", "",
                  f"- 赛道: {meta.get('course_title')} "
                  f"(course_id={meta.get('course_id')}, "
                  f"distance={meta.get('distance')}m, "
                  f"ground_type={meta.get('ground_type')}, "
                  f"distance_type={meta.get('distance_type')}) [代码实物: "
                  f"{meta.get('course_source')}]",
                  f"- 参数源 [代码实物]: `{meta.get('param_source')}`",
                  f"- 技能库源 [代码实物]: `{meta.get('skill_db_source')}`",
                  f"- STUB 命中(全场汇总) [推断]: "
                  f"`{json.dumps(eff.get('stub_hits_across_races'), ensure_ascii=False)}`",
                  f"- 判定分布: `{json.dumps(eff.get('verdict_counts'), ensure_ascii=False)}`",
                  f"- {eff.get('tiers_note')}", "",
                  "| 马 | 技能 | 发动率 | 发动次数 | 生效次数 | 收益m/生效次 | 判定 |",
                  "|---|---|---|---|---|---|---|"]
        for row in eff["per_horse_skill"]:
            lines.append(
                f"| {row['horse']} | {row['skill']} | {row['trigger_rate']} "
                f"| {row['activations']} | {row['effective_activations']} "
                f"| {row['mean_benefit_m_per_effective']} | {row['verdict']} |")
        lines += ["", "### 无效技能清单示例", ""]
        if eff["invalid_examples"]:
            for row in eff["invalid_examples"]:
                reasons = {**row["never_triggered_reasons"],
                           **row["ineffective_reasons"]}
                lines.append(
                    f"- {row['horse']} / {row['skill']}: {row['verdict']}; "
                    f"发动率 {row['trigger_rate']}, 生效 "
                    f"{row['effective_activations']}/{row['activations']} 次, "
                    f"总收益 {row['benefit_m_total']}m; 原因计数 "
                    f"`{json.dumps(reasons, ensure_ascii=False)}`")
        else:
            lines.append("- 本场次/赛道下无无效技能示例(全部技能至少生效且"
                         "收益>=0.1m/次,或为被动/回复类)。")
        lines.append(f"- 无效技能全表共 {len(eff['invalid_skills'])} 条"
                     "(马×技能),见同后缀 results*.json effectiveness.invalid_skills。")
    if r.get("source_grades"):
        lines += ["", "## 来源等级", "",
                  "| 等级 | 内容 |", "|---|---|"]
        for g in r["source_grades"]:
            lines.append(f"| {g['grade']} | {g['items']} |")
        lines.append("")
        lines.append("冲突裁决:代码实物 > 社区参考 > 推断。")
    p = r.get("paired_crn")
    if p:
        lines += ["", "## Paired with-skills vs skills-stripped (CRN)", "",
                  f"- Target: {p['target']} "
                  f"(removed skills: {p.get('target_skills_removed')})",
                  f"- Pairs: {p['pairs']}",
                  f"- Mean rank gain (without - with, >0 = skills helped): "
                  f"{p.get('mean_rank_gain')}",
                  f"- Rank better/same/worse with skills: "
                  f"{p.get('rank_better_with_skills')}/"
                  f"{p.get('rank_same')}/{p.get('rank_worse_with_skills')}",
                  f"- Mean time gain s (without - with, >0 = faster with "
                  f"skills): {p.get('mean_time_gain_s')} "
                  f"(median {p.get('median_time_gain_s')}, "
                  f"stdev {p.get('time_gain_stdev_s')})",
                  f"- {p.get('note', '')}"]
    if r["blockers"]:
        lines += ["", "## Blockers", ""] + [f"- {b}" for b in r["blockers"]]
    if r["notes"]:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in r["notes"]]
    lines += ["", "## Caveats", ""] + [f"- {c}" for c in r["caveats"]] + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001 - still leave a trace
        traceback.print_exc()
        sys.exit(1)
