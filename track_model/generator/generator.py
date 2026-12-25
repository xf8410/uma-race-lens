#!/usr/bin/env python3
"""Uma horse generator (zero dependencies).

Data sources (read-only):
  ../data/master-cdn/{card_data,skill_data,single_mode_skill_need_point}.json（随仓打包）
  ../data/ura/{skill_data,talent_skill_sets,factor_ids}.json（随仓打包）
Unknowns are emitted as null with a note; never invented. Intelligence bonus
is looked up from the user-provided image table (see INTELLIGENCE_BONUS_TABLE).
"""
import argparse, copy, json, random, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_DATA = HERE.parent / "data"
MASTER = _DATA / "master-cdn" if (_DATA / "master-cdn").is_dir() else HERE.parents[1] / "uma-masterdb-decoded"
URA = _DATA / "ura" if (_DATA / "ura").is_dir() else HERE.parents[1] / "uma-ura-data"
STYLES = {1: "逃げ", 2: "先行", 3: "差し", 4: "追込"}
STYLE_BY_NAME = {v: k for k, v in STYLES.items()}
# Chinese aliases accepted in config
STYLE_BY_NAME.update({"逃": 1, "先": 2, "差": 3, "追": 4})

# Intelligence bonus table transcribed from the user-provided image
# workspace/user/files/1001114526_44_kk2y.jpg ("赛马娘5周年智力增幅系数一览"),
# cross-checked against the user's transcription for the 1600/1700/1800 tiers.
# Per tier: coefficient, then phase bonus % by style id (1逃げ 2先行 3差し 4追込),
# phases in order (early前期, middle中期, late末期, final最终阶段).
# The image states the bonus applies to only 3 major skill categories (shown as
# icons); the category names are unknown and deliberately not guessed here.
INTELLIGENCE_PHASES = ("early", "middle", "late", "final")
INTELLIGENCE_BONUS_TABLE = {
    1300: {"coefficient": 0.1, 1: (2.6, 2.3, 1.9, 1.6), 2: (2.1, 2.1, 2.1, 2.1),
           3: (1.9, 1.8, 2.3, 2.4), 4: (1.5, 1.7, 2.5, 2.7)},
    1400: {"coefficient": 0.2, 1: (5.2, 4.6, 3.8, 3.2), 2: (4.2, 4.2, 4.2, 4.2),
           3: (3.8, 3.6, 4.6, 4.8), 4: (3.0, 3.4, 5.0, 5.4)},
    1500: {"coefficient": 0.5, 1: (13.0, 11.5, 9.5, 8.0), 2: (10.5, 10.5, 10.5, 10.5),
           3: (9.5, 9.0, 11.5, 12.0), 4: (7.5, 8.5, 12.5, 13.5)},
    1600: {"coefficient": 0.8, 1: (20.8, 18.4, 15.2, 12.8), 2: (16.8, 16.8, 16.8, 16.8),
           3: (15.2, 14.4, 18.4, 19.2), 4: (12.0, 13.6, 20.0, 21.6)},
    1700: {"coefficient": 0.85, 1: (22.1, 19.6, 16.2, 13.6), 2: (17.9, 17.9, 17.9, 17.9),
           3: (16.2, 15.3, 19.6, 20.4), 4: (12.8, 14.5, 21.3, 23.0)},
    1800: {"coefficient": 0.9, 1: (23.4, 20.7, 17.1, 14.4), 2: (18.9, 18.9, 18.9, 18.9),
           3: (17.1, 16.2, 20.7, 21.6), 4: (13.5, 15.3, 22.5, 24.3)},
    1900: {"coefficient": 1.0, 1: (26.0, 23.0, 19.0, 16.0), 2: (21.0, 21.0, 21.0, 21.0),
           3: (19.0, 18.0, 23.0, 24.0), 4: (15.0, 17.0, 25.0, 27.0)},
    2000: {"coefficient": 1.01, 1: (26.3, 23.2, 19.2, 16.2), 2: (21.2, 21.2, 21.2, 21.2),
           3: (19.2, 18.2, 23.2, 24.2), 4: (15.2, 17.2, 25.3, 27.3)},
}

def intelligence_bonus(intelligence, style):
    """Look up the four-phase intelligence bonus % for a horse.

    The image only gives 100-point tiers (1300-2000). In-between values use the
    highest tier <= intelligence (floor); that rule is a modeling assumption,
    not shown in the image, and is flagged in the output. Outside 1300-2099
    the bonus is unknown: coefficient/phases are null rather than extrapolated.
    """
    tier = (intelligence // 100) * 100
    row = INTELLIGENCE_BONUS_TABLE.get(tier)
    bonus = {
        "source": "user image workspace/user/files/1001114526_44_kk2y.jpg "
                  "(赛马娘5周年智力增幅系数一览), 1600/1700/1800 cross-checked "
                  "against user transcription",
        "intelligence": intelligence,
        "table_tier": tier if row else None,
        "coefficient": row["coefficient"] if row else None,
        "running_style": {"id": style, "name": STYLES[style]},
        "applies_to": "only 3 major skill categories (icons in image; "
                      "category names unknown, not identified)",
        "phase_bonus_percent": dict(zip(
            INTELLIGENCE_PHASES, row[style] if row else (None,) * 4)),
        "lookup_rule": "floor to highest 100-point table tier <= intelligence; "
                       "in-between handling is a modeling assumption, not in image",
    }
    return bonus

DEFAULT_CONFIG = {
    "card_id": 100101,  # default pick: first card in card_data (chara_id 1001); change freely
    "name": None,
    "stats": {"speed": 2200, "stamina": 1700, "power": 1700, "guts": 1300, "intelligence": 1700},
    "intelligence_range": [1600, 1800],
    # intelligence_bonus is computed by table lookup (intelligence_bonus()),
    # not configurable; passing it in a config is an error.
    "aptitudes": {  # each value configurable, S or A
        "distance": {"short": "A", "mile": "A", "middle": "S", "long": "A"},
        "surface": {"turf": "S", "dirt": "A"},
        "style": {"逃げ": "A", "先行": "A", "差し": "S", "追込": "A"},
    },
    "running_style": None,  # None -> card_data.running_style; or 1-4 / 逃げ/先行/差し/追込
    "unique_skill_id": None,  # None -> auto: skill whose id == card_id and rarity>=3, if present
    "skill_ids": [200511, 201351, 200732, 200612],  # gold x2 + normal x2, all in card 100101 talent set
    "skill_point_budget": 1500,
    "factors": {  # placeholder parents; white factor below is an EXAMPLE only
        "example_only": True,
        "parents": [
            {"role": "parent1", "card_id": None, "factors": [{"factor_id": 2005103}]},
            {"role": "parent2", "card_id": None, "factors": []},
        ],
    },
}

def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)

class Data:
    def __init__(self, master=MASTER, ura=URA):
        self.cards = {c["id"]: c for c in load_json(Path(master) / "card_data.json")}
        self.master_skills = {s["id"]: s for s in load_json(Path(master) / "skill_data.json")}
        self.need_point = {r["id"]: r["need_skill_point"]
                           for r in load_json(Path(master) / "single_mode_skill_need_point.json")}
        self.ura_skills = {s["Id"]: s for s in load_json(Path(ura) / "skill_data.json")}
        self.talent = load_json(Path(ura) / "talent_skill_sets.json")
        self.factors = load_json(Path(ura) / "factor_ids.json")

    def skill_entry(self, sid, kind):
        ura, master = self.ura_skills.get(sid), self.master_skills.get(sid)
        if ura is None and master is None:
            raise ValueError(f"skill_id {sid} not found in skill_data (master/ura)")
        cost_ura = ura["Cost"] if ura else None
        cost_need = self.need_point.get(sid)
        if cost_ura is not None and cost_need is not None and cost_ura != cost_need:
            raise ValueError(f"skill {sid} cost mismatch: ura Cost={cost_ura} vs need_point={cost_need}")
        cost = cost_ura if cost_ura is not None else (cost_need if cost_need is not None else 0)
        rarity = (ura or {}).get("Rarity", (master or {}).get("rarity"))
        return {
            "skill_id": sid,
            "name": (ura or {}).get("Name"),  # null if only in newer master data
            "kind": kind,  # unique / gold(rarity2) / normal(rarity1) / other
            "rarity": rarity,
            "grade": (ura or {}).get("Grade", (master or {}).get("grade_value")),
            "cost": cost,
            "cost_source": "ura Cost" if cost_ura is not None else ("need_point" if cost_need is not None else "none->0 (unique)"),
            "group_id": (ura or {}).get("GroupId", (master or {}).get("group_id")),
        }

def kind_of(rarity, is_unique):
    if is_unique: return "unique"
    return {2: "gold", 1: "normal"}.get(rarity, f"rarity{rarity}")

def generate(cfg_in=None, data=None):
    if cfg_in and "intelligence_bonus" in cfg_in:
        raise ValueError("intelligence_bonus is computed by table lookup, not configurable")
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if cfg_in:
        for k, v in cfg_in.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    data = data or Data()
    card = data.cards.get(cfg["card_id"])
    if card is None:
        raise ValueError(f"card_id {cfg['card_id']} not in card_data")
    stats = cfg["stats"]
    for k in ("speed", "stamina", "power", "guts", "intelligence"):
        if not isinstance(stats.get(k), int) or stats[k] <= 0:
            raise ValueError(f"stats.{k} must be a positive int, got {stats.get(k)!r}")
    lo, hi = cfg["intelligence_range"]
    if not (lo <= stats["intelligence"] <= hi):
        raise ValueError(f"intelligence {stats['intelligence']} outside configured range [{lo},{hi}]")
    for group, vals in cfg["aptitudes"].items():
        for k, v in vals.items():
            if v not in ("S", "A"):
                raise ValueError(f"aptitudes.{group}.{k} must be 'S' or 'A', got {v!r}")
    style = cfg["running_style"]
    if style is None:
        style = card["running_style"]
    elif isinstance(style, str):
        if style not in STYLE_BY_NAME:
            raise ValueError(f"running_style {style!r} not in {list(STYLE_BY_NAME)}")
        style = STYLE_BY_NAME[style]
    if style not in STYLES:
        raise ValueError(f"running_style must be 1-4, got {style!r}")

    unique_id = cfg["unique_skill_id"]
    if unique_id is None:
        cand = data.ura_skills.get(cfg["card_id"]) or data.master_skills.get(cfg["card_id"])
        rarity = (cand or {}).get("Rarity", (cand or {}).get("rarity"))
        if cand is not None and rarity is not None and rarity >= 3:
            unique_id = cfg["card_id"]
    skills, seen_groups = [], {}
    ids = ([unique_id] if unique_id else []) + list(cfg["skill_ids"])
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate skill_ids: {ids}")
    for sid in ids:
        e = data.skill_entry(sid, kind_of(None, sid == unique_id))
        e["kind"] = kind_of(e["rarity"], sid == unique_id)
        if e["group_id"] in seen_groups:
            raise ValueError(f"skills {seen_groups[e['group_id']]} and {sid} share group {e['group_id']} (gold/normal conflict)")
        seen_groups[e["group_id"]] = sid
        skills.append(e)
    total = sum(s["cost"] for s in skills)
    budget = cfg["skill_point_budget"]
    if total > budget:
        raise ValueError(f"skill cost {total} exceeds budget {budget} by {total - budget}")

    factors = copy.deepcopy(cfg["factors"])
    for parent in factors.get("parents", []):
        for f in parent.get("factors", []):
            name = data.factors.get(str(f["factor_id"]))
            if name is None:
                raise ValueError(f"factor_id {f['factor_id']} not in factor_ids.json")
            f["name"] = name
            f["note"] = "EXAMPLE white factor placeholder, not a real parent record"

    talent_ids = [t["SkillId"] for t in data.talent.get(str(cfg["card_id"]), [])]
    bonus = intelligence_bonus(stats["intelligence"], style)
    unknowns = [
        "intelligence_bonus.applies_to: only 3 major skill categories per image; "
        "icon category names unknown, not identified",
        "intelligence_bonus.lookup_rule: image gives 100-point tiers only; "
        "floor-tier handling for in-between intelligence is an assumption pending verification",
    ]
    if bonus["coefficient"] is None:
        unknowns.append(
            f"intelligence_bonus: intelligence {stats['intelligence']} outside table "
            "range 1300-2099; coefficient/phases left null, not extrapolated")
    return {
        "schema": "uma-horse/1",
        "name": cfg["name"],
        "card_id": cfg["card_id"],
        "chara_id": card["chara_id"],
        "card_note": "default card_id=100101 (first card_data row) unless configured" if cfg_in is None or "card_id" not in (cfg_in or {}) else "card_id from config",
        "talent_bonus_from_card_data": {
            "speed": card["talent_speed"], "stamina": card["talent_stamina"],
            "power": card["talent_pow"], "guts": card["talent_guts"], "intelligence": card["talent_wiz"]},
        "stats": stats,
        "intelligence_range": cfg["intelligence_range"],
        "intelligence_bonus": bonus,
        "unknowns": unknowns,
        "aptitudes": cfg["aptitudes"],
        "running_style": {"id": style, "name": STYLES[style]},
        "skills": skills,
        "skill_cost_total": total,
        "skill_point_budget": budget,
        "skill_point_remaining": budget - total,
        "talent_skill_ids_for_card": talent_ids,
        "factors": factors,
    }

def generate_field9(seed=42, data=None):
    """9-horse test field: 逃2 先3 差2 追2, deterministic stat perturbation."""
    data = data or Data()
    rng = random.Random(seed)
    plan = [1, 1, 2, 2, 2, 3, 3, 4, 4]
    used, horses = set(), []
    for i, style in enumerate(plan):
        # distinct card whose native running_style matches, with an auto unique skill
        card_id = next((cid for cid in sorted(data.cards)
                        if cid not in used and data.cards[cid]["running_style"] == style
                        and cid in data.ura_skills and data.ura_skills[cid]["Rarity"] >= 3), None)
        if card_id is None:
            raise ValueError(f"no unused card for style {style}")
        used.add(card_id)
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["card_id"] = card_id
        cfg["running_style"] = style
        cfg["name"] = f"field9-{i+1}-{STYLES[style]}"
        for k in ("speed", "stamina", "power", "guts"):
            cfg["stats"][k] += rng.randint(-30, 30)
        cfg["stats"]["intelligence"] = rng.randint(1600, 1800)
        # keep the example skill set only if affordable/valid; it is style-agnostic example data
        horses.append(generate(cfg, data))
    return {"schema": "uma-field/1", "seed": seed,
            "style_distribution": {"逃げ": 2, "先行": 3, "差し": 2, "追込": 2},
            "note": "test field; stats perturbed deterministically, skills are the shared example set",
            "horses": horses}

def self_test():
    data = Data()
    h = generate(data=data)
    assert h["stats"] == {"speed": 2200, "stamina": 1700, "power": 1700, "guts": 1300, "intelligence": 1700}
    b = h["intelligence_bonus"]  # default: intelligence 1700, 差し
    assert b["table_tier"] == 1700 and b["coefficient"] == 0.85, b
    assert b["phase_bonus_percent"] == {"early": 16.2, "middle": 15.3, "late": 19.6, "final": 20.4}, b
    assert "3 major skill categories" in b["applies_to"] and "unknown" in b["applies_to"]
    # exact tiers cross-checked against the user transcription (1600/1700/1800, all styles)
    expected = {
        1600: (0.8, {1: (20.8, 18.4, 15.2, 12.8), 2: (16.8,) * 4,
                     3: (15.2, 14.4, 18.4, 19.2), 4: (12.0, 13.6, 20.0, 21.6)}),
        1700: (0.85, {1: (22.1, 19.6, 16.2, 13.6), 2: (17.9,) * 4,
                      3: (16.2, 15.3, 19.6, 20.4), 4: (12.8, 14.5, 21.3, 23.0)}),
        1800: (0.9, {1: (23.4, 20.7, 17.1, 14.4), 2: (18.9,) * 4,
                     3: (17.1, 16.2, 20.7, 21.6), 4: (13.5, 15.3, 22.5, 24.3)}),
    }
    for tier, (coeff, by_style) in expected.items():
        for style, phases in by_style.items():
            got = intelligence_bonus(tier, style)
            assert got["coefficient"] == coeff and got["table_tier"] == tier, got
            assert tuple(got["phase_bonus_percent"][p] for p in INTELLIGENCE_PHASES) == phases, got
    # coefficients for every tier in the image
    assert {t: r["coefficient"] for t, r in INTELLIGENCE_BONUS_TABLE.items()} == {
        1300: 0.1, 1400: 0.2, 1500: 0.5, 1600: 0.8,
        1700: 0.85, 1800: 0.9, 1900: 1.0, 2000: 1.01}
    # in-between intelligence floors to the lower tier (assumption, flagged in output)
    assert intelligence_bonus(1670, 1)["table_tier"] == 1600
    assert intelligence_bonus(1799, 4)["phase_bonus_percent"]["final"] == 23.0
    # outside the table: unknown, not extrapolated
    for outside in (1299, 2100):
        got = intelligence_bonus(outside, 2)
        assert got["coefficient"] is None and got["table_tier"] is None, got
        assert all(v is None for v in got["phase_bonus_percent"].values()), got
    assert [s["kind"] for s in h["skills"]] == ["unique", "gold", "gold", "normal", "normal"], h["skills"]
    assert h["skill_cost_total"] == sum(s["cost"] for s in h["skills"]) <= h["skill_point_budget"]
    for bad, why in [({"skill_point_budget": 100}, "over-budget"),
                     ({"stats": {"intelligence": 1900}}, "intelligence out of range"),
                     ({"aptitudes": {"surface": {"turf": "B"}}}, "aptitude not S/A"),
                     ({"skill_ids": [200511, 200512]}, "gold/normal same group"),
                     ({"intelligence_bonus": {"early": 99}}, "bonus not configurable"),
                     ({"card_id": 999999}, "unknown card")]:
        try:
            generate(bad, data); raise AssertionError(f"expected failure: {why}")
        except ValueError:
            pass
    f = generate_field9(data=data)
    from collections import Counter
    assert Counter(x["running_style"]["id"] for x in f["horses"]) == {1: 2, 2: 3, 3: 2, 4: 2}
    assert len({x["card_id"] for x in f["horses"]}) == 9
    assert all(1600 <= x["stats"]["intelligence"] <= 1800 for x in f["horses"])
    for x in f["horses"]:
        xb = x["intelligence_bonus"]
        assert xb["table_tier"] == (x["stats"]["intelligence"] // 100) * 100, xb
        assert xb["coefficient"] == INTELLIGENCE_BONUS_TABLE[xb["table_tier"]]["coefficient"], xb
        assert xb["running_style"] == x["running_style"], xb
        assert all(v is not None for v in xb["phase_bonus_percent"].values()), xb
    print(f"self-test OK: example cost={h['skill_cost_total']}/{h['skill_point_budget']}, "
          f"example bonus(1700差し)={b['phase_bonus_percent']}, field9 styles=逃2先3差2追2")

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", help="JSON config file overriding defaults")
    ap.add_argument("--out", help="write single horse JSON here (default: stdout)")
    ap.add_argument("--field9", metavar="PATH", help="write 9-horse field JSON here")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        self_test(); return 0
    cfg = load_json(a.config) if a.config else None
    try:
        if a.field9:
            Path(a.field9).write_text(json.dumps(generate_field9(a.seed), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {a.field9}")
        horse = generate(cfg)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr); return 1
    text = json.dumps(horse, ensure_ascii=False, indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8"); print(f"wrote {a.out}")
    elif not a.field9:
        print(text)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
