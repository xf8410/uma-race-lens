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

if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
    print("all tests passed")
