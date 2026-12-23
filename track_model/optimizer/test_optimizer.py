#!/usr/bin/env python3
"""optimizer 单元测试：纯逻辑（帕累托/合法性/解析/种子登记）+ 小池端到端冒烟。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import optimizer as opt


def test_seed_blocks_disjoint():
    assert [len(opt.SEED_BLOCKS[k]) for k in ("screen", "confirm", "holdout")] == [20, 30, 50]
    blocks = (list(opt.SEED_BLOCKS.values()) + [list(range(5))]  # 矩阵 0-4
              + [list(range(2000, 2005)), list(range(2100, 2110)),
                 list(range(2200, 2210))])  # V1 已退役块
    seen = set()
    for b in blocks:
        assert not (seen & set(b)), b
        seen |= set(b)


def test_parse_and_resolve():
    assert opt.parse_alias("turf", opt.GROUND_ALIASES, "ground") == 1
    assert opt.parse_alias("泥", opt.GROUND_ALIASES, "ground") == 2
    assert opt.parse_alias("mile", opt.DT_ALIASES, "dt") == 2
    assert opt.parse_alias("差", opt.STYLE_ALIASES, "style") == 3
    assert opt.parse_stats("2200,1700,1700,1300,1700") == opt.DEFAULT_STATS
    assert opt.distance_type_of(1200) == 1 and opt.distance_type_of(1600) == 2
    assert opt.distance_type_of(2400) == 3 and opt.distance_type_of(2500) == 4
    import matrix as mx
    _, _, _, courses, rcs, _ = mx.load_data()
    assert opt.resolve_course(courses, rcs, 1, 2, None) == (1, 2, 10602)   # 东京芝1600
    assert opt.resolve_course(courses, rcs, 2, 1, None) == (2, 1, 10508)   # 中山泥1200
    assert opt.resolve_course(courses, rcs, None, None, 10602) == (1, 2, 10602)
    for bad in [(2, 2, 10602), (None, None, None), (None, None, 999999)]:
        try:
            opt.resolve_course(courses, rcs, *bad)
            raise AssertionError(f"expected failure {bad}")
        except ValueError:
            pass


def test_pareto():
    pts = [{"cost": 100, "J": 0.1}, {"cost": 200, "J": 0.05},   # 被支配
           {"cost": 200, "J": 0.2}, {"cost": 300, "J": 0.2},    # 同J更高成本被支配
           {"cost": 400, "J": 0.35}, {"cost": 400, "J": 0.3}]   # 同成本留高J
    front = opt.pareto_front(pts)
    assert [(p["cost"], p["J"]) for p in front] == [(100, 0.1), (200, 0.2), (400, 0.35)]


def test_combo_legal():
    pool = {1: {"_cost": 200, "group_id": 10},
            2: {"_cost": 200, "group_id": 10},                    # 与1同group
            3: {"_cost": 200, "group_id": 11, "_base_skill_id": 1},  # 进化技,原技1
            4: {"_cost": 200, "group_id": 12}}
    assert opt.combo_legal((1, 4), pool, 1500)
    assert not opt.combo_legal((1, 2), pool, 1500)   # group 冲突
    assert not opt.combo_legal((1, 3), pool, 1500)   # 进化/原技互斥
    assert not opt.combo_legal((1, 4), pool, 300)    # 超预算


def test_objective():
    assert abs(opt.objective([0.0, 1.0]) - (0.7 * 0.5 + 0.3 * 0.5)) < 1e-9


def test_learnability_sources():
    """master-cdn.mdb 实物：金技 group_lower、绿因子 direct、进化卡、unknown。"""
    per, cover, audit = opt.load_learnability()
    assert audit["tables"]["single_mode_hint_gain"] == 5294
    gold = per[200511]  # 全身全霊: 金技, 支援提示只有同group白技200512
    assert gold["tier"] == "direct"  # talent 直达
    assert gold["support_via_group_lower"] and gold["support_card_count"] > 0
    assert gold["talent_card_count"] == 5
    green = per[901361]  # 继承固有: 绿因子
    assert green["tier"] == "direct" and green["factor_types"] == [3]
    ev = per[113101111]  # 卡进化
    assert ev["evolved"] == {"kind": "卡进化", "card_id": 113101, "rank": 3}
    assert per[200281]["tier"] == "group_lower"  # 対抗意識◎: 同group下位有提示
    assert per[200311]["tier"] == "unknown"  # 表内未查到来源
    assert per[203851]["scenario_gain"]  # 剧本14决赛直给
    w = opt.learnability_of(per, 200511, 170)
    assert 170 < w["weighted_cost"] <= 170 * 1.5
    au = opt.build_learnability_audit([200511, 901361, 200311], per, cover)
    assert au["unknown_source_ids"] == [200311]
    assert au["green_factor_count"] == 1
    assert au["min_support_cards_exact"] == 1
    # V3 稀缺分级（最易得通道定级）
    assert per[901361]["scarcity_class"] == "种马因子·绿"
    assert per[113101111]["scarcity_class"] == "进化·卡"
    assert per[200511]["scarcity_class"] == "通用"
    assert per[200311]["scarcity_class"] == "unknown"
    assert (opt.learnability_of(per, 113101111, 200)["weighted_cost"]
            > opt.learnability_of(per, 901361, 200)["weighted_cost"]
            > opt.learnability_of(per, 200511, 200)["weighted_cost"])
    # V3 联合约束：两张不同卡的进化技不可兼得（V2 泥短拐点即此类）
    au2 = opt.build_learnability_audit([102002121, 113101111], per, cover)
    assert not au2["joint_feasible"] and au2["forced_card_ids"] == [102002, 113101]
    pool = {i: {"_cost": 200, "group_id": i, "_learn": per[i]}
            for i in (102002121, 113101111, 200511)}
    assert not opt.combo_legal((102002121, 113101111), pool, 1500)
    assert opt.combo_legal((113101111, 200511), pool, 1500)
    # 精确 set-cover：构造贪心非最优例
    cover2 = {1: {"skills": {10, 11, 12, 13}, "rarity": 3},
              2: {"skills": {10, 11, 14}, "rarity": 1},
              3: {"skills": {12, 13, 15}, "rarity": 1},
              4: {"skills": {14, 15}, "rarity": 1}}
    chosen, uncovered = opt.exact_support_cover({10, 11, 12, 13, 14, 15}, cover2)
    assert chosen == [2, 3] and uncovered == []


def test_selection_bias_helper():
    pts = [{"cost": 100, "screen_J": 0.5, "J": 0.4, "holdout_J": 0.35},
           {"cost": 0, "screen_J": 0.0, "J": 0.0, "holdout_J": 0.0}]
    singles = [{"id": i, "deltas_s": [1.0] * 5 + [0.0] * 15} for i in range(12)]
    bias = opt.selection_bias(pts, singles, {})
    d = bias["confirm_points_J_diff"]
    assert d["screen_minus_holdout"]["mean"] == 0.15
    assert bias["five_seed_curse_singles"]["mean_shrinkage"] == 1.0


def test_smoke_small_pool():
    """小池端到端：结构完整、预算/合法性、帕累托单调、种子登记在结果中。"""
    blocks = {"screen": list(range(3000, 3010)), "confirm": list(range(3100, 3105)),
              "holdout": list(range(3200, 3205))}
    r = opt.run_scenario(1, 2, 3, 10602, dict(opt.DEFAULT_STATS), 1500,
                         workers=2, n_specific=8, n_generic=4, n_evolved=2,
                         seed_blocks=blocks)
    assert r["schema"] == "uma-optimizer/3"
    assert r["pool_audit"]["pool_size"] == len(r["singles"]) == 14
    assert r["seed_registry"] == blocks
    assert all("learnability" in x for x in r["singles"])
    assert all(x["learnability"]["tier"] != "unknown"
               for x in r["singles"] if x["id"] in r["search_candidates"])
    assert r["selection_bias"]["confirm_points_J_diff"]
    assert all("holdout_J" in p for p in r["confirm_points"])
    assert len(r["invalid_skills"]) + sum(
        1 for s in r["singles"] if s["verdict"].startswith("有效")) == 14
    front = r["pareto_front_confirm"]
    assert front and all(p["cost"] <= 1500 for p in front)
    assert all(front[i]["J"] < front[i + 1]["J"] for i in range(len(front) - 1))
    assert r["recommended_knee"]["ids"] in [p["ids"] for p in front]
    assert set(r["holdout"]) >= {"knee_recommended", "confirm_best_J"}
    # V3 构筑审计与敏感性、引擎哈希
    ba = r["build_audit"]["knee_recommended"]
    assert ba["ids"] == r["recommended_knee"]["ids"]
    assert len(ba["per_skill"]) == len(ba["ids"])
    assert ba["joint_learnability"]["joint_feasible"]
    assert set(ba["seed_stability"]) == {"screen", "confirm", "holdout"}
    assert all("loo_marginal_J" in row and "risk_flags" in row
               for row in ba["per_skill"])
    assert [x["class_weight_scale"] for x in r["scarcity_sensitivity"]] == [0.0, 0.5, 1.0, 2.0]
    assert r["engine_hashes"]["engine/sim.py"]
    assert all(p["learnability_audit"]["joint_feasible"]
               for p in r["pareto_front_confirm"])
    # 矩阵组合不在小池内时对比仍给出一致性统计，不崩
    assert r["matrix_comparison"]["single_verdict_agreement"]["overlap"] <= 14


def test_eval_cache_resume():
    """断点续跑缓存：同指纹命中零模拟、数值一致。"""
    import tempfile
    cp = os.path.join(tempfile.mkdtemp(), "cache.jsonl")
    ev = opt.Evaluator(10602, 3, dict(opt.DEFAULT_STATS), {}, {}, workers=1,
                       cache_path=cp)
    a = ev.eval_one((), [3000])
    ev.close()
    ev2 = opt.Evaluator(10602, 3, dict(opt.DEFAULT_STATS), {}, {}, workers=1,
                        cache_path=cp)
    b = ev2.eval_one((), [3000])
    assert ev2.n_sims == 0 and a["deltas_s"] == b["deltas_s"]
    ev2.close()



def test_combo_legal_purchase_layer():
    """购买层：同原技多进化方向互斥、背景降级/重复不可购、升级合法。"""
    pool = {1: {"_cost": 90, "group_id": 10, "rarity": 1, "_list_cost": 90},
            2: {"_cost": 20, "group_id": 10, "rarity": 2, "_list_cost": 110},
            3: {"_cost": 170, "group_id": 11, "rarity": 2, "_list_cost": 170},
            4: {"_cost": 0, "group_id": 99, "rarity": 6, "_list_cost": 170,
                "_base_skill_id": 3, "_evolution_key": "card1-rank3"},
            5: {"_cost": 0, "group_id": 98, "rarity": 6, "_list_cost": 170,
                "_base_skill_id": 3, "_evolution_key": "card1-rank3"}}
    assert not opt.combo_legal((4, 5), pool, 1500)      # 两进化方向不可叠加
    assert not opt.combo_legal((3, 4), pool, 1500)      # 原技+进化不可叠加
    assert opt.combo_legal((2,), pool, 1500, background_ids=(1,))   # 白->金升级
    assert not opt.combo_legal((1,), pool, 1500, background_ids=(2,))  # 降级
    assert not opt.combo_legal((2,), pool, 1500, background_ids=(2,))  # 重复购


def test_smoke_background_actual_prices():
    """背景+实际价小池端到端：背景参战不计预算、增量价/抵扣字段、
    inert LOO 双口径、dependent_ids、前提技候选登记。"""
    blocks = {"screen": list(range(3000, 3003)), "confirm": list(range(3100, 3103)),
              "holdout": list(range(3200, 3203))}
    # 背景=末脚(200512,白)；实际价给全身全霊(200511,金,同group)总价200
    r = opt.run_scenario(1, 2, 3, 10602, dict(opt.DEFAULT_STATS), 1500,
                         workers=2, n_specific=4, n_generic=2, n_evolved=1,
                         seed_blocks=blocks, background_ids=[200512],
                         actual_prices={200511: 200, 200512: 80})
    assert r["purchase"]["background_ids"] == [200512]
    assert r["purchase"]["actual_prices"] == {"200511": 200, "200512": 80}
    assert all("dependency" in x and "purchasable" in x for x in r["singles"])
    assert all(x["purchasable"] for x in r["singles"]
               if x["id"] in r["search_candidates"])
    assert all(p["cost"] <= 1500 for p in r["pareto_front_confirm"])
    ba = r["build_audit"]["knee_recommended"]
    for row in ba["per_skill"]:
        assert "loo_removal_marginal_J" in row and "dependent_ids" in row
        assert row["loo_ablation"].startswith("inert")
    gold = [x for x in r["singles"] if x["id"] == 200511]
    if gold:  # 金在池时：增量=实际200-背景实际80=120（前置抵扣）
        assert gold[0]["cost"] == 120 and gold[0]["credit"] == 80


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
    print("all optimizer tests passed")
