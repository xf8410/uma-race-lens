#!/usr/bin/env python3
"""自测：可直接运行（零依赖），也兼容 pytest。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import exhaustive as ex

def test_wiz_table_1700():
    # 图/用户表 1700 行：逃22.1/19.6/16.2/13.6 先17.9全段 差16.2/15.3/19.6/20.4 追12.8/14.5/21.3/23.0
    exp = {1: [22.1, 19.6, 16.2, 13.6], 2: [17.9] * 4,
           3: [16.2, 15.3, 19.6, 20.4], 4: [12.8, 14.5, 21.3, 23.0]}
    for style, vals in exp.items():
        for phase, v in enumerate(vals):
            assert abs(ex.wiz_boost_pct(1700, style, phase) - v) < 0.06, (style, phase)
    assert ex.wiz_coef(1300) == 0.1 and ex.wiz_coef(2000) == 1.01

def test_static_eval_distance_ground_style():
    ctx = ex.static_ctx(2)
    assert ex.static_eval("distance_type==2&running_style==3&ground_type==1", ctx)
    assert not ex.static_eval("distance_type==3", ctx)          # 中距离技在英里不合法
    assert not ex.static_eval("ground_type==2", ctx)            # 泥地技在草地不合法
    assert not ex.static_eval("running_style==1", ctx)          # 逃技对差不合法
    assert ex.static_eval("distance_type==3@distance_type==2", ctx)  # OR 分支
    assert ex.static_eval("distance_type!=3", ctx)
    assert not ex.static_eval("!distance_type==2", ctx)
    for dt in (1, 2, 3, 4):  # 四类距离各自真实求值
        assert ex.static_eval(f"distance_type=={dt}", ex.static_ctx(dt))
        assert not ex.static_eval(f"distance_type=={dt}", ex.static_ctx(dt % 4 + 1))

def test_pool_size_and_legality():
    skills, need, ura, course, rcs, param = ex.load_all()
    assert len(skills) == 2255 and course["course_id"] == 10602
    assert param["WizLimitBreakBuff"]["TargetAbilityTypeArray"]["Array"] == [27, 22]
    kept, stats, _ = ex.filter_pipeline(skills, need, 2)
    pool, meta = ex.select_pool(kept)
    evolved, ev_total = ex.evolved_candidates(skills, need, ura, {r["id"] for r in pool})
    assert ev_total > len(evolved) == 10
    pool = pool + evolved
    assert 70 <= len(pool) <= 100, len(pool)
    assert any(900000 <= r["id"] < 1000000 for r in pool)  # 继承固有在池
    assert any(r["rarity"] == 6 for r in pool)             # 进化在池
    ctx = ex.static_ctx(2)
    for r in pool:  # 池内每技至少一相容分支，且无紫/负面/妨害
        assert any(ex.static_eval(b["condition"], ctx) for b in r["_compat"])
        assert r["icon_id"] % 10 != 4 and r["_cost"] > 0
        assert all(e["target_type"] == 1 for b in r["_branches"] for e in b["effects"])
    # 四类距离过滤都产出统计且相容数不同（距离条件真实生效）
    counts = [len(ex.filter_pipeline(skills, need, dt)[0]) for dt in (1, 2, 3, 4)]
    assert len(set(counts)) > 1, counts

def test_engine_condition_translation():
    # 引擎已修 track_id/slope 游戏编码，旧翻译删除后须原样透传（2026-12-22 重跑）
    assert ex.engine_condition("track_id==10006") == "track_id==10006"
    assert ex.engine_condition("track_id!=10006") == "track_id!=10006"
    assert ex.engine_condition("slope==2") == "slope==2"
    assert ex.engine_condition("slope!=2") == "slope!=2"
    assert ex.engine_condition("down_slope_random==1") == "down_slope_random==1"
    # condkeys-v2: rotation/up_slope_random 引擎原生，旧翻译删除后原样透传
    assert ex.engine_condition("up_slope_random==1") == "up_slope_random==1"
    assert ex.engine_condition("up_slope_random_later_half==1") == "up_slope_random_later_half==1"
    assert ex.engine_condition("rotation==2") == "rotation==2"
    assert ex.engine_condition("rotation==1") == "rotation==1"
    assert ex.CALIBER_VERSION == "batch5-patches01-06+gallop-2026-12-22"

def test_surrogate_and_budget():
    fake = [{"id": 1, "cost": 100, "expected_delta_s": 0.1, "trigger_pos_median": 500,
             "duration_s": 3, "efficiency_per_100pt": 0.1},
            {"id": 2, "cost": 100, "expected_delta_s": 0.1, "trigger_pos_median": 510,
             "duration_s": 3, "efficiency_per_100pt": 0.1}]
    assert ex.surrogate(fake) < 0.2  # 窗口重叠折扣
    best, _ = ex.beam_search(fake, budget=150)
    assert best[2] <= 150


def test_purchase_layer_replacement_credit_evolution():
    """购买层（借 mioX 思想）：金白/○◎替换不叠加、前置抵扣、实际价、
    进化方向互斥、背景不计预算、降级不可购。"""
    meta = {1: {"group_id": 10, "rarity": 1, "list_price": 90},    # ○
            2: {"group_id": 10, "rarity": 1, "list_price": 110},   # ◎
            3: {"group_id": 10, "rarity": 2, "list_price": 110},   # 金(与◎同价实物型)
            4: {"group_id": 11, "rarity": 2, "list_price": 170},
            5: {"group_id": 99, "rarity": 6, "list_price": 170,
                "base_skill_id": 4, "evolution_key": "card1-rank3"},
            6: {"group_id": 98, "rarity": 6, "list_price": 170,
                "base_skill_id": 4, "evolution_key": "card1-rank3"}}
    assert not ex.purchase_legal([1, 3], [], meta, 1500)[0]   # 白+金叠加非法
    assert not ex.purchase_legal([1, 2], [], meta, 1500)[0]   # ○+◎叠加非法
    assert not ex.purchase_legal([5, 6], [], meta, 1500)[0]   # 同原技两进化方向
    assert not ex.purchase_legal([4, 5], [], meta, 1500)[0]   # 原技+进化叠加
    assert ex.purchase_legal([2], [1], meta, 1500)[0]         # ○->◎升级合法
    assert ex.purchase_legal([3], [1], meta, 1500)[0]         # 白->金升级合法
    assert not ex.purchase_legal([1], [3], meta, 1500)[0]     # 降级非法
    assert not ex.purchase_legal([3], [3], meta, 1500)[0]     # 背景已有重复购
    assert ex.effective_ids([1, 4], [3, 5], meta) == [3, 5]   # 替换不叠加参战集
    # 前置抵扣（列表价估计）：◎110 - ○90 = 20
    c = ex.purchase_cost([2], [1], meta)
    assert c["incremental_cost"] == 20 and c["per_skill"][0]["credit"] == 90
    # 金与◎同价 -> 零增量估计必须标 price_uncertain，不得当免费
    c2 = ex.purchase_cost([3], [2], meta)
    assert c2["incremental_cost"] == 0 and c2["per_skill"][0]["price_uncertain"]
    # 实际价（总价口径）优先：金实际200 - 白实际80 = 120，不再叠加列表价
    c3 = ex.purchase_cost([3], [1], meta, {3: 200, 1: 80})
    assert c3["incremental_cost"] == 120
    assert not c3["per_skill"][0]["price_uncertain"]
    assert "实际价" in c3["per_skill"][0]["price_source"]
    # 无背景增量价=列表价（旧口径不变）；预算按增量计
    assert ex.purchase_cost([3, 4], [], meta)["incremental_cost"] == 280
    assert not ex.purchase_legal([4], [], meta, 100)[0]
    assert ex.parse_id_list("200512,200281") == [200512, 200281]
    assert ex.parse_actual_prices("200511:150,200281:80") == {200511: 150, 200281: 80}

def test_dependency_and_beam_legality():
    """发动史依赖标注 + beam 不选同 group/进化叠加组合。"""
    info = ex.dependency_info("activate_count_heal>=3", "is_used_skill_id==200511")
    assert info["history_dependent"] and info["used_skill_ids"] == [200511]
    assert not ex.dependency_info("phase==1")["history_dependent"]
    cond = {9: ["always==1"], 10: ["activate_count_heal>=1"],
            11: ["is_used_skill_id==9"], 12: ["phase==1"]}
    assert ex.dependent_ids_of(9, cond) == [10, 11]
    fake = [{"id": 1, "cost": 100, "expected_delta_s": 0.2, "trigger_pos_median": 100,
             "duration_s": 3, "efficiency_per_100pt": 0.2, "group_id": 10,
             "rarity": 1, "base_skill_id": None},
            {"id": 2, "cost": 100, "expected_delta_s": 0.2, "trigger_pos_median": 900,
             "duration_s": 3, "efficiency_per_100pt": 0.2, "group_id": 10,
             "rarity": 2, "base_skill_id": None},
            {"id": 3, "cost": 100, "expected_delta_s": 0.15, "trigger_pos_median": 500,
             "duration_s": 3, "efficiency_per_100pt": 0.15, "group_id": 11,
             "rarity": 1, "base_skill_id": None}]
    best, _ = ex.beam_search(fake, budget=300)
    assert not ({1, 2} <= set(best[1])), best  # 同 group 不叠加（此前可同选）
    g = ex.greedy(fake, budget=300)
    assert not ({1, 2} <= set(g[1])), g

def test_inline_keeps_prerequisite_branch():
    """第二段依赖第一段已发动的技能（203171/901021）内联后仍能发动。"""
    import json, os
    sys.path.insert(0, ex.ROOT)
    from engine import simulate
    with open(os.path.join(ex.DATA, "master-cdn", "skill_data.json"), encoding="utf-8") as f:
        by_id = {r["id"]: r for r in json.load(f)}
    st = {"speed": 1100, "stamina": 900, "power": 1000, "guts": 600, "wiz": 1000}
    for sid in (203171, 901021):
        row = dict(by_id[sid])
        row["_branches"] = row["_compat"] = ex.branches_of(row, 2400)
        assert "is_activate_other_skill_detail" in ex.choose_branch(row)["condition"]
        spec = ex.inline_skill(row, {})
        assert [b["detail"] for b in spec["branches"]] == [1, 2]
        fired = []
        for skill in (spec, {"id": sid, "force": True}):
            got = set()
            for seed in range(4):
                horses = [{"name": f"h{i}", "style": s, "stats": st, "skills": []}
                          for i, s in enumerate((1, 2, 2, 3, 3, 4))]
                horses[3]["skills"] = [skill]
                r = simulate({"course_id": 10606, "temptation": False,
                              "sample_every_ticks": 9999}, horses, seed=seed)
                got |= {(seed, e["branch"], e["time"]) for e in r["skill_events"]}
            fired.append(got)
        assert fired[0] and fired[0] == fired[1], (sid, fired)

if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
    print("all tests passed")
