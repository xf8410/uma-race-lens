#!/usr/bin/env python3
"""矩阵穷举自测（不跑模拟）：池构建/三限制/条件透传/分层抽样确定性。
运行：python3 exhaustive/matrix/test_matrix.py 或 pytest。"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matrix as m

def test_condition_passthrough():
    # condkeys-v2：rotation/up_slope_random 引擎原生求值，原样透传、禁止旧翻译
    for rot in (1, 2, 4, None):
        assert m.engine_condition("rotation==1&phase==2", rot) == "rotation==1&phase==2"
        assert m.engine_condition("rotation==2&phase==2", rot) == "rotation==2&phase==2"
        assert m.engine_condition("up_slope_random==1", rot) == "up_slope_random==1"
        assert m.engine_condition("up_slope_random_later_half==1", rot) == \
            "up_slope_random_later_half==1"
        assert m.engine_condition("track_id==10006&slope==2", rot) == "track_id==10006&slope==2"
    assert m.engine_condition("", 2) == "" and m.engine_condition(None, 2) == ""

def test_pool_all_cells():
    skills, need, ura, courses, rcs, base = m.load_data()
    for g, dt, cid in m.COURSES:
        assert rcs[cid]["ground"] == g
        for s in (1, 2, 3, 4):
            pool, audit = m.build_pool(skills, need, base, g, dt, s, courses[cid], rcs[cid])
            assert len(pool) == 80, (g, dt, s, len(pool))
            assert len({r["id"] for r in pool}) == 80
            # 三限制：每技能至少一相容分支（静态求值已在 filter 内保证），且成本齐全
            assert all(r["_compat"] and r["_cost"] > 0 for r in pool)
            assert audit["pool_specific"] + audit["pool_evolved"] == 80

def test_sampling_deterministic():
    skills, need, ura, courses, rcs, base = m.load_data()
    p1, _ = m.build_pool(skills, need, base, 2, 3, 2, courses[10613], rcs[10613])
    p2, _ = m.build_pool(skills, need, base, 2, 3, 2, courses[10613], rcs[10613])
    assert [r["id"] for r in p1] == [r["id"] for r in p2]

def test_field():
    f = m.field(3, [])
    assert len(f) == 9 and f[4]["name"] == "焦点" and f[4]["style"] == 3
    assert f[4]["stats"] == {"speed": 2200, "stamina": 1700, "power": 1700, "guts": 1300, "wiz": 1700}
    opp_styles = sorted(h["style"] for i, h in enumerate(f) if i != 4)
    assert opp_styles == [1, 1, 2, 2, 3, 3, 4, 4]

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
    print("all passed")
