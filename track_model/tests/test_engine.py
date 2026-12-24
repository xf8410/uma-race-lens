"""自测：python3 tests/test_engine.py（无 pytest 依赖）"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import simulate
from engine.rng import SubstreamRng
from engine.skills import normalize_skill, eval_condition, OrderRate
from engine.sim import (_OrderHistory, _spatial_state, rank_threshold,
                        lane_move_target_speed_norm, lane_move_actual_speed_ms,
                        LANE_MOVE_SPEED_MAX)
from engine.params import load_params
from engine.wizbuff import wiz_boost_pct
from simulate import demo_horses

def test_demo_deterministic():
    a = simulate({"course_id": 10602}, demo_horses(), seed=42)
    b = simulate({"course_id": 10602}, demo_horses(), seed=42)
    assert a["rankings"] == b["rankings"] and len(a["rankings"]) == 9
    assert all(r["time"] for r in a["rankings"])
    assert a["samples"] and a["skill_events"]

def test_stub_course_fallback():
    r = simulate({"distance": 1650}, demo_horses(), seed=1)
    assert r["meta"]["course_stub"] is True
    assert any("STUB" in s for s in r["meta"]["stub_hits"])

def test_wiz_buff_table():
    assert abs(wiz_boost_pct(1700, 1, 0) * 100 - 22.1) < 0.05   # 逃前期
    assert abs(wiz_boost_pct(1700, 3, 2) * 100 - 19.6) < 0.1    # 差末期
    assert abs(wiz_boost_pct(1800, 4, 3) * 100 - 24.3) < 0.05   # 追最终
    assert wiz_boost_pct(1200, 1, 0) == 0.0

def test_restrictions_and_effectiveness():
    horses = [{"name": "X", "style": 1, "distance_aptitude": "G",
               "stats": {"speed": 1300, "stamina": 900, "power": 1000, "guts": 600, "wiz": 1700},
               "skills": [
                   {"name": "泥地限定", "condition": "ground_type==2&phase>=2", "duration": 3,
                    "effects": [{"type": 27, "value": 3500}]},
                   {"name": "长距限定", "condition": "distance_type==4&phase>=2", "duration": 3,
                    "effects": [{"type": 27, "value": 3500}]},
                   {"name": "匀速加速", "condition": "phase==1&distance_rate>=40", "duration": 3,
                    "effects": [{"type": 22, "value": 4000}]}]},
              {"name": "Y", "style": 2,
               "stats": {"speed": 1200, "stamina": 900, "power": 900, "guts": 500, "wiz": 800}}]
    r = simulate({"course_id": 10602}, horses, seed=5)
    rep = {x["skill"]: x for x in r["skill_report"]}
    assert rep["泥地限定"]["never_triggered_reason"].startswith("地面不满足")
    assert rep["长距限定"]["never_triggered_reason"].startswith("距离不满足")
    ev = [e for e in r["skill_events"] if e.get("skill") == "匀速加速"]
    if ev:  # 三层字段齐全
        assert ev[0]["triggered"] is True and "effective" in ev[0] and "benefit_m" in ev[0]

def _solo(skills, seed=7):
    horses = [{"name": "S", "style": 2,
               "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                         "guts": 600, "wiz": 1700},
               "skills": skills}]
    return simulate({"course_id": 10602}, horses, seed=seed)  # 东京芝1600

def _force(name, condition, **kw):
    return {"name": name, "force": True, "condition": condition,
            "duration": 1.0, "effects": [{"type": 27, "value": 100}], **kw}

def _events_by_name(r):
    out = {}
    for e in r["skill_events"]:
        if e.get("skill"):
            out.setdefault(e["skill"], []).append(e)
    return out

def test_crn_substream_derivation():
    rng = SubstreamRng(42)
    assert rng.unit(0, "start_delay", 0) == SubstreamRng(42).unit(0, "start_delay", 0)
    base = rng.unit(0, "skill_lot:10091", 0)
    assert base != rng.unit(1, "skill_lot:10091", 0)          # slot 不同
    assert base != rng.unit(0, "skill_lot:10071", 0)          # stream 不同
    assert base != rng.unit(0, "skill_lot:10091", 1)          # counter 不同
    assert base != SubstreamRng(43).unit(0, "skill_lot:10091", 0)  # seed 不同
    for slot in range(9):
        for counter in range(24):
            assert 0.0 <= rng.unit(slot, "section_random", counter) < 1.0
            assert 2 <= rng.randint(slot, "temptation_section", counter, 2, 9) <= 9
            assert 1.0 <= rng.uniform(slot, "x", counter, 1.0, 2.0) < 2.0

def test_crn_adding_never_firing_skill_is_noop():
    """CRN 验收（OPTIMIZATION-LOOP §3.1）：基线 vs 焦点马加一个永不发动技能，
    全场轨迹逐帧全等（对手与焦点均不被扰动）。新技能插到技能列表最前，
    同时验证抽签按 skill_id 键控而非列表下标。"""
    base = simulate({"course_id": 10602}, demo_horses(), seed=42)
    horses = demo_horses()
    horses[4]["skills"] = [_force("永不发动", "track_id==99999&phase_random==2")] \
        + horses[4]["skills"]
    plus = simulate({"course_id": 10602}, horses, seed=42)
    assert plus["samples"] == base["samples"]
    assert plus["rankings"] == base["rankings"]
    assert plus["skill_events"] == base["skill_events"]
    rep = {x["skill"]: x for x in plus["skill_report"]}
    assert rep["永不发动"]["activations"] == 0

def test_crn_adding_late_skill_keeps_earlier_trajectory():
    """加一个终盘才发动的技能：发动前全场轨迹与基线逐帧全等。"""
    base = simulate({"course_id": 10602}, demo_horses(), seed=42)
    horses = demo_horses()
    horses[4]["skills"] = horses[4]["skills"] + [
        _force("终盘技能", "phase==3&distance_rate>=90")]
    plus = simulate({"course_id": 10602}, horses, seed=42)
    ev = [e for e in plus["skill_events"] if e.get("skill") == "终盘技能"]
    assert ev, "终盘技能应发动"
    t0 = ev[0]["time"]
    assert [s for s in plus["samples"] if s["time"] < t0] == \
           [s for s in base["samples"] if s["time"] < t0]

def test_condition_encoding_track_slope_phase():
    """编码错位修复（CONDITION-KEYS §4.2-4.4）：东京 10602 的 race_track_id=10006；
    slope 下坡=2（450-700m）；phase_firsthalf 等为阶段号、区外 -1。"""
    r = _solo([
        _force("track真值", "track_id==10006&distance_rate>=10"),
        _force("track旧错位值", "track_id==106"),
        _force("下坡", "slope==2"),
        _force("下坡旧编码", "slope==-1"),
        _force("阶段1前半", "phase_firsthalf==1"),
        _force("阶段3前半", "phase_firsthalf==3"),
        _force("阶段0后半", "phase_laterhalf==0"),
        _force("阶段2前四分之一", "phase_firstquarter==2"),
    ])
    assert r["meta"]["race_track_id"] == 10006
    ev = _events_by_name(r)
    assert "track真值" in ev and "track旧错位值" not in ev
    assert 450 <= ev["下坡"][0]["pos"] < 700 and "下坡旧编码" not in ev
    assert 1600 / 6 <= ev["阶段1前半"][0]["pos"] < 1600 * 5 / 12
    assert 1600 * 5 / 6 <= ev["阶段3前半"][0]["pos"] < 1600 * 11 / 12
    assert 1600 / 12 <= ev["阶段0后半"][0]["pos"] < 1600 / 6
    assert 1600 * 2 / 3 <= ev["阶段2前四分之一"][0]["pos"] < 1600 * 17 / 24

def test_random_point_exposes_actual_value():
    """随机点值选区间 + 跨点暴露实际值（CONDITION-KEYS §4.1）：
    ==2/==3/==50 不再永假，==0 不再恒真（发动位置落在对应区间内）。"""
    r = _solo([
        _force("阶段2前半随机", "phase_firsthalf_random==2"),
        _force("阶段0随机", "phase_random==0"),
        _force("弯道3随机", "corner_random==3"),
        _force("50%后随机", "distance_rate_after_random==50"),
        _force("阶段0后半随机", "phase_laterhalf_random==0"),
    ])
    ev = _events_by_name(r)
    assert 1600 * 2 / 3 <= ev["阶段2前半随机"][0]["pos"] < 1600 * 3 / 4 + 2
    assert ev["阶段0随机"][0]["pos"] < 1600 / 6
    assert 550 <= ev["弯道3随机"][0]["pos"] < 825 + 2  # 东京コーナー3 550-825m
    assert ev["50%后随机"][0]["pos"] >= 800
    assert 1600 / 12 - 2 <= ev["阶段0后半随机"][0]["pos"] < 1600 / 6 + 2

def test_branch_history_detail():
    """is_activate_other_skill_detail[推断]：值=已发动分支号
    （condition_2 中 ==1、condition_3 中 ==2）；冷却/precondition 锁存每分支一份。"""
    # 主数据分支号不重排
    assert [b["detail"] for b in normalize_skill(10661, 1600, set())["branches"]] == [1, 2]
    eff = [{"type": 27, "value": 100}]
    r = _solo([
        {"name": "三分支", "force": True, "branches": [
            {"condition": "distance_rate>=10", "duration": 1, "effects": eff},
            {"condition": "is_activate_other_skill_detail==1&distance_rate>=20",
             "duration": 1, "effects": eff},
            {"condition": "is_activate_other_skill_detail==2&distance_rate>=30",
             "duration": 1, "effects": eff}]},
        {"name": "前置未发动", "force": True, "branches": [
            {"condition": "track_id==99999", "duration": 1, "effects": eff},
            {"condition": "is_activate_other_skill_detail==1&distance_rate>=10",
             "duration": 1, "effects": eff}]},
        {"name": "pre锁存隔离", "force": True, "branches": [
            {"precondition": "track_id==99999", "condition": "distance_rate>=10",
             "duration": 1, "effects": eff},
            {"precondition": "distance_rate>=10", "condition": "distance_rate>=20",
             "duration": 1, "effects": eff}]},
    ])
    ev = _events_by_name(r)
    assert [e["branch"] for e in ev["三分支"]] == [1, 2, 3]
    assert "前置未发动" not in ev
    assert [e["branch"] for e in ev["pre锁存隔离"]] == [2]

def test_order_rate_rank_rounding():
    """order_rate 取整[理论5.1，STUBS S-20]：百分比阈值四舍五入转名次再比较。
    9人 >50 -> 阈值名次 round(4.5)=5 -> order>=6（连续口径 order>=5）。"""
    sh = set()
    def ev(expr, order, n=9):
        return eval_condition(expr, {"order_rate": OrderRate(order, n)}, sh)
    assert rank_threshold(50, 9) == 5 and rank_threshold(40, 9) == 4
    assert not ev("order_rate>50", 5) and ev("order_rate>50", 6)
    assert ev("order_rate<=50", 5) and not ev("order_rate<=50", 6)
    assert ev("order_rate<=40", 4) and not ev("order_rate<=40", 5)
    assert ev("order_rate>=40", 4) and not ev("order_rate>=40", 3)
    assert ev("order_rate>=70&order_rate<=80", 7)  # 阈值名次 6..7
    assert not ev("order_rate>=70&order_rate<=80", 8)
    # 旧连续口径：ctx 放普通数值时退回连续比较；cfg 开关同理
    assert eval_condition("order_rate>50", {"order_rate": 5 / 9 * 100}, sh)
    r = simulate({"course_id": 10602, "order_rate_mode": "continuous"},
                 demo_horses(), seed=42)
    assert r["meta"]["order_rate_mode"] == "continuous"

def test_skill_history_keys():
    """技能历史族：is_used_skill_id/is_activate_any/heal/activate_count_* 分桶/
    succession_skill_count/is_other_character_activate_advantage_skill。"""
    eff = [{"type": 27, "value": 100}]
    r = _solo([
        {"id": 900001, "name": "首发回复", "force": True,
         "condition": "distance_rate>=10", "duration": 1,
         "effects": [{"type": 9, "value": 550}] + eff},
        _force("历史判定", "is_used_skill_id==900001&is_activate_any_skill==1"
               "&is_activate_heal_skill==1&activate_count_start>=1"
               "&activate_count_heal>=1&distance_rate>=20"),
        _force("中盘计数", "activate_count_middle>=1&distance_rate>=50"),
        {"name": "继承固有", "force": True, "succession": True,
         "condition": "distance_rate>=30", "duration": 1, "effects": eff},
        _force("继承计数", "succession_skill_count>=1&distance_rate>=40"),
        _force("后半计数", "activate_count_later_half>=1&distance_rate>=70"),
        _force("终盘后计数", "activate_count_end_after>=1&distance_rate>=80"),
    ])
    ev = _events_by_name(r)
    for name in ("首发回复", "历史判定", "中盘计数", "继承固有",
                 "继承计数", "后半计数", "终盘后计数"):
        assert name in ev, name
    # 他人发动效果类型：对方发动 type22，自身 ==22 成立、==27 不成立
    horses = [
        {"name": "对方", "style": 1, "stats": {"speed": 1300, "stamina": 1500,
         "power": 1000, "guts": 600, "wiz": 1700},
         "skills": [_force("对方加速", "distance_rate>=10",
                           effects=[{"type": 22, "value": 100}])]},
        {"name": "自身", "style": 2, "stats": {"speed": 1300, "stamina": 1500,
         "power": 1000, "guts": 600, "wiz": 1700},
         "skills": [_force("他人加速反应",
                           "is_other_character_activate_advantage_skill==22"
                           "&distance_rate>=20"),
                    _force("他人速度反应(不应发)",
                           "is_other_character_activate_advantage_skill==27"
                           "&distance_rate>=20")]},
    ]
    # _force 默认 effects type27，覆盖对方为 type22
    horses[0]["skills"][0]["effects"] = [{"type": 22, "value": 100}]
    ev = _events_by_name(simulate({"course_id": 10602}, horses, seed=7))
    assert "他人加速反应" in ev and "他人速度反应(不应发)" not in ev

def test_order_history_and_continue():
    """名次历史[推断 S-21]：change_order_up_* 净提升、order_rate_*_continue
    5秒宽限+中断永久失效、阈值名次取整（9人 in50=前5名）。"""
    hist = _OrderHistory()
    hist.update(9, 9, t=3.0, phase=0, is_finalcorner=False)   # 宽限期内不破
    assert all(hist.in_continue.values()) and all(hist.out_continue.values())
    hist.update(8, 9, t=6.0, phase=1, is_finalcorner=False)   # 中盘入口8名
    hist.update(5, 9, t=20.0, phase=1, is_finalcorner=False)  # 最佳5名
    hist.update(7, 9, t=40.0, phase=1, is_finalcorner=False)
    assert hist.change_order_up("middle") == 3
    assert hist.in_continue[50] is False       # 8名曾在前5名外
    assert hist.out_continue[40] is True       # 5名仍在前40%(阈值4名)之外
    hist.update(4, 9, t=50.0, phase=2, is_finalcorner=True)   # 终盘/最终弯入口4
    assert hist.out_continue[40] is False      # 4<=4 进入前40%，out 破
    hist.update(2, 9, t=60.0, phase=2, is_finalcorner=True)
    assert hist.change_order_up("end_after") == 2
    assert hist.change_order_up("finalcorner_after") == 2
    vals = hist.ctx_values()
    assert vals["order_rate_in80_continue"] == 0   # 8名 > 阈值7名
    assert vals["order_rate_out20_continue"] == 0  # 2名 <= 阈值2名

def test_static_and_composition_keys():
    """静态/构成族：rotation/is_tight_track/corner_count/is_basis_distance/
    is_abroad/post_number/weather/season/time/grade/is_dirtgrade/furlong/
    running_style_count_*/same_skill_horse_count/is_exist_*/fan_count/
    is_goodstart/is_temptation/is_move_lane。东京10602: turn2左回/tight0/
    弯道段2/1600m为400倍数/国内场。"""
    eff = [{"type": 27, "value": 100}]
    def sk(name, cond):
        return {"name": name, "force": True, "condition": cond,
                "duration": 1, "effects": eff}
    focus = {"name": "焦点", "style": 2, "popularity": 2, "post_number": 7, "gate": 8,
             "fan_count": 150000,
             "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                       "guts": 600, "wiz": 1700},
             "skills": [
                 sk("静态判定", "rotation==2&is_tight_track==0&corner_count==2"
                    "&is_basis_distance==1&is_abroad==0&post_number==7"
                    "&weather==2&season==3&time==4&grade==100&is_dirtgrade==0"
                    "&distance_rate>=10"),
                 sk("构成判定", "running_style_count_same==2"
                    "&running_style_count_same_rate>=50"
                    "&running_style_count_nige_otherself==1"
                    "&running_style_count_senko_otherself==1"
                    "&running_style_count_sashi_otherself==1"
                    "&running_style_count_oikomi_otherself==0"
                    "&running_style_equal_popularity_one==1"
                    "&is_exist_chara_id==1002&is_exist_skill_id==900002"
                    "&fan_count>=100000&distance_rate>=10"),
                 sk("同技能计数", "same_skill_horse_count==2&distance_rate>=10"),
                 sk("状态判定", "is_goodstart==1&is_badstart==0&is_temptation==0"
                    "&distance_rate>=10"),
                 sk("浪数判定", "furlong==3"),
             ]}
    mate = {"name": "同技能", "style": 2, "popularity": 1, "chara_id": 1002,
            "stats": {"speed": 1250, "stamina": 1500, "power": 1000,
                      "guts": 600, "wiz": 1700},
            "skills": [{"id": 900002, "name": "同技能计数", "force": True,
                        "condition": "distance_rate>=10", "duration": 1,
                        "effects": eff}]}
    # 焦点同名技能需同 id 才计同技能：给焦点该技能补 id
    focus["skills"][2]["id"] = 900002
    others = [{"name": f"陪跑{s}", "style": s, "popularity": 2 + s,
               "stats": {"speed": 1200, "stamina": 1500, "power": 1000,
                         "guts": 600, "wiz": 1700}} for s in (1, 3)]
    cfg = {"course_id": 10602, "weather": 2, "season": 3, "time": 4,
           "grade": 100, "start_delay": False, "temptation": False}
    r = simulate(cfg, [focus, mate] + others, seed=7)
    ev = _events_by_name(r)
    for name in ("静态判定", "构成判定", "状态判定", "浪数判定"):
        assert name in ev, (name, r["meta"]["stub_hits"])
    assert 400 <= ev["浪数判定"][0]["pos"] < 600
    # 变道判定：同道追赶慢马被封堵 -> 向外变道 is_move_lane==2
    chase = [
        {"name": "慢马", "style": 1, "gate": 1,
         "stats": {"speed": 1100, "stamina": 1500, "power": 1000,
                   "guts": 600, "wiz": 1700}},
        {"name": "追赶", "style": 2, "gate": 1,
         "stats": {"speed": 1400, "stamina": 1500, "power": 1000,
                   "guts": 600, "wiz": 1700},
         "skills": [sk("变道判定", "is_move_lane==2")]},
    ]
    ev = _events_by_name(simulate({"course_id": 10602, "temptation": False},
                                  chase, seed=7))
    assert "变道判定" in ev
    # 无输入的配置类键不猜默认值：weather 未提供 -> 不发动 + stub_hits 暴露
    r2 = _solo([_force("天气限定", "weather==1&distance_rate>=10")])
    assert "天气限定" not in _events_by_name(r2)
    assert "cond-var:weather" in r2["meta"]["stub_hits"]
    # 全队发动计数（team 输入侧标注）
    team = [
        {"name": "队友", "style": 1, "team": "A",
         "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                   "guts": 600, "wiz": 1700},
         "skills": [_force("队友技", "distance_rate>=10")]},
        {"name": "焦点队", "style": 2, "team": "A",
         "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                   "guts": 600, "wiz": 1700},
         "skills": [_force("全队计数", "activate_count_all_team>=1"
                           "&distance_rate>=20"),
                    _force("全队计数过高(不应发)", "activate_count_all_team>=3"
                           "&distance_rate>=20&distance_rate<=30")]},
    ]
    ev = _events_by_name(simulate({"course_id": 10602}, team, seed=7))
    assert "全队计数" in ev and "全队计数过高(不应发)" not in ev

def test_spatial_timers_and_counts():
    """空间计时真实现（旧恒0桩）：blocked_front/side、infront/behind_near、
    overtake(+no_order_up)、compete_fight_count、is_surrounded、
    near_infront_count、visiblehorse。阈值 paramdefine 实物。"""
    from types import SimpleNamespace as NS
    def mk(pos, lane, vel, order):
        return NS(pos=pos, lane=lane, vel=vel, order=order, hp=1000.0,
                  hp_max=1000.0, temptation=False, blocked_front_time=0.0,
                  blocked_side_time=0.0, infront_near_time=0.0,
                  behind_near_time=0.0, overtake_time=0.0,
                  overtake_no_up_time=0.0, overtake_start_order=None,
                  compete_fight_count=0, compete_timer=0.0,
                  compete_active=False, near_order=order)
    ahead, focus, behind, side = (mk(101, 5.2, 19.0, 1), mk(100, 5.0, 20.0, 2),
                                  mk(99, 4.8, 20.0, 3), mk(100.5, 6.0, 20.0, 4))
    hs, ranked = [ahead, focus, behind, side], [ahead, focus, behind, side]
    P, _ = load_params()
    ctx = None
    for _ in range(30):  # 2 秒
        ctx = _spatial_state(focus, hs, ranked, P)
    assert ctx["blocked_front"] == 1 and ctx["blocked_front_continuetime"] >= 1
    assert ctx["blocked_side_continuetime"] >= 1
    assert ctx["infront_near_lane_time"] >= 1
    assert ctx["behind_near_lane_time"] >= 1
    assert ctx["is_overtake"] == 1 and ctx["overtake_target_time"] >= 1
    assert ctx["overtake_target_no_order_up_time"] >= 1
    assert ctx["compete_fight_count"] == 1
    assert ctx["is_surrounded"] == 1
    assert ctx["near_infront_count"] >= 1 and ctx["visiblehorse"] >= 2
    ahead.pos = 200.0  # 条件消失计时清零
    ctx = _spatial_state(focus, hs, ranked, P)
    assert ctx["blocked_front"] == 0 and ctx["blocked_front_continuetime"] == 0
    assert ctx["infront_near_lane_time"] == 0 and ctx["overtake_target_time"] == 0

def test_new_random_points():
    """新增随机区：up_slope_random(_later_half)/last_straight_random/
    phase_{first,latter}_half_straight_random（东京几何分段）。"""
    r = _solo([
        _force("上坡随机", "up_slope_random==1"),
        _force("后半上坡随机", "up_slope_random_later_half==1"),
        _force("最终直线随机", "last_straight_random==1"),
        _force("终盘前半直线随机", "phase_first_half_straight_random==2"),
        _force("终盘后半直线随机", "phase_latter_half_straight_random==2"),
    ])
    ev = _events_by_name(r)
    assert 325 <= ev["上坡随机"][0]["pos"] < 400 or \
        1150 <= ev["上坡随机"][0]["pos"] < 1300
    assert 1150 <= ev["后半上坡随机"][0]["pos"] < 1300
    assert ev["最终直线随机"][0]["pos"] >= 1075
    assert 1075 <= ev["终盘前半直线随机"][0]["pos"] < 1200
    assert 1200 <= ev["终盘后半直线随机"][0]["pos"] < 1334

def test_random_lot_gates():
    """random_lot/random_lot_shared 概率门[推断 S-23]：==100 必过、==0 必不过
    （roll∈[0,100)）；shared 全分支共享同一抽选。"""
    r = _solo([
        _force("抽选必过", "random_lot==100&distance_rate>=10"),
        _force("抽选必不过", "random_lot==0&distance_rate>=10"),
        _force("共享必过", "random_lot_shared==100&distance_rate>=10"),
        _force("共享必不过", "random_lot_shared==0&distance_rate>=10"),
    ])
    ev = _events_by_name(r)
    assert "抽选必过" in ev and "抽选必不过" not in ev
    assert "共享必过" in ev and "共享必不过" not in ev


def test_lane_move_speed_reconcile():
    """变道速度定案（engine/LANE-SPEED-RECONCILE.md）：paramdefine 公式
    0.02*(0.3+0.001*力量)，IL2CPP clamp 上限 0.6 道宽/s，方向补正在 clamp 外。"""
    P, _ = load_params()
    assert abs(P["laneMoveSpeedBase"] - 0.02) < 1e-6
    assert abs(P["laneMoveSpeedAdd"] - 0.3) < 1e-6
    assert abs(P["laneMoveSpeedPowCoef"] - 0.001) < 1e-9
    # 力量1200、序/中盘 lane=0：0.02*1.5=0.03 道宽/s = 0.3375 m/s（旧恒定0.35近似值）
    v = lane_move_target_speed_norm(1200, 1, 5, 0.0, P)
    assert abs(v - 0.03) < 1e-6 and abs(v * 11.25 - 0.3375) < 1e-4
    # 力量单调；终盘名次补正 1+order*0.01
    assert lane_move_target_speed_norm(2000, 1, 5, 0.0, P) > v
    assert abs(lane_move_target_speed_norm(1200, 2, 9, 0.0, P)
               - 0.03 * 1.09) < 1e-6
    # clamp：技能补正再大也封顶 0.6 道宽/s=6.75m/s（向外）；向内方向补正 (1+道宽)
    assert LANE_MOVE_SPEED_MAX == 0.6
    assert abs(lane_move_actual_speed_ms(0.03, 10.0, False, 2.0) - 6.75) < 1e-9
    assert abs(lane_move_actual_speed_ms(0.03, 10.0, True, 11.25) - 13.5) < 1e-9
    # type28 典型值 350/10000=0.035：实际速度约翻倍，未触 clamp
    assert abs(lane_move_actual_speed_ms(0.03, 0.035, False, 0.0)
               - 0.065 * 11.25) < 1e-9
    # 负补正下限 0
    assert lane_move_actual_speed_ms(0.03, -1.0, False, 0.0) == 0.0


def test_slope_official_grade():
    """S-05：官方 slope-table 坡度数值接入（东京10602 上坡2.0/下坡-1.5/上坡1.5）。"""
    from engine.course import load_course
    c = load_course({"course_id": 10602})
    assert c.slope_grade_at(350) == 2.0 and c.slope_at(350) == 1
    assert c.slope_grade_at(500) == -1.5 and c.slope_at(500) == -1
    assert c.slope_grade_at(1200) == 1.5
    assert c.slope_grade_at(100) is None and c.slope_at(100) == 0
    # 内联赛道可自带 slope_percent；无数值时 grade=None 回退恒定1.5
    c2 = load_course({"course": {"distance_m": 1600, "segments": [
        {"name": "上り坂", "from_m": 0, "to_m": 100, "slope_percent": 2.0},
        {"name": "下り坂", "from_m": 100, "to_m": 200}]}})
    assert c2.slope_grade_at(50) == 2.0 and c2.slope_grade_at(150) is None

def test_green_skill_condition_settlement():
    """S-16：绿技能按静态条件结算（东京 track_id=10006 成立、京都不成立）。
    单马隔离：原双马同属性用例 ok/none 仅差 2ms，2026-12-23 封堵梯形修正后
    被位置意识/封堵动力学翻转为慢 4ms（绿技结算本身无误，passive_applied
    断言仍过），故去掉陪跑马只测结算本身。"""
    def run(skills):
        horses = [{"name": "A", "style": 2,
                   "stats": {"speed": 1200, "stamina": 1000, "power": 1000,
                             "guts": 600, "wiz": 1000}, "skills": skills}]
        return simulate({"course_id": 10602, "temptation": False,
                         "start_delay": False}, horses, seed=1)
    green = lambda cond: {"name": "绿", "condition": cond, "duration": -1,
                          "effects": [{"type": 1, "value": 400000}]}
    r_ok, r_ng, r_none = run([green("track_id==10006")]), \
        run([green("track_id==10008")]), run([])
    assert r_ok["skill_report"][0]["passive_applied"] is True
    assert r_ng["skill_report"][0]["passive_applied"] is False
    t = lambda r: [x["time"] for x in r["rankings"] if x["name"] == "A"][0]
    assert t(r_ok) < t(r_none) and abs(t(r_ng) - t(r_none)) < 1e-9

def test_target_type_selection():
    """S-09：target_type=9 前方最近 tv 人 / 18 指定跑法 / 7 先头 tv-1 人。"""
    from engine.sim import _select_targets
    class H: pass
    hs = []
    for i, (pos, style) in enumerate([(100, 1), (90, 2), (80, 3), (70, 3)]):
        h = H(); h.pos, h.style, h.order = pos, style, i + 1
        h.team = None; h.chara_id = None; h.activation_log = []; h.idx = i
        hs.append(h)
    me, hits = hs[2], set()
    sel = lambda tt, tv: _select_targets(
        me, hs, {"target_type": tt, "target_value": tv}, -1.0, hits, None, "x", 0)
    assert sel(9, 1) == [hs[1]] and sel(9, 2) == [hs[1], hs[0]]
    assert sel(10, 1) == [hs[3]] and sel(18, 3) == [hs[3]]
    assert sel(7, 2) == [hs[0]] and sel(1, 0) == [me]

def test_current_speed_modifier_semantics():
    """Gallop 枚举实读（FORMULAS-SKILL §3）：21=当前速度、22=当前速度
    (自然减速,正值结束后并入衰减)、31=加速度。旧映射三处全错已修正。"""
    def run(effects):
        horses = [{"name": "A", "style": 2,
                   "stats": {"speed": 1200, "stamina": 1500, "power": 1000,
                             "guts": 600, "wiz": 1000},
                   "skills": [{"name": "即时", "force": True,
                               "condition": "distance_rate>=50",
                               "duration": 2.0, "effects": effects}]}]
        return simulate({"course_id": 10602, "temptation": False,
                         "start_delay": False}, horses, seed=1)
    r0 = run([{"type": 27, "value": 0}])
    for ty, kind in ((21, "current_speed"), (22, "current_speed_natural"),
                     (31, "accel")):
        r = run([{"type": ty, "value": 4000}])
        ev = [e for e in r["skill_events"] if e.get("skill") == "即时"][0]
        assert ev["effects"][0]["kind"] == kind, (ty, ev["effects"])
    r = run([{"type": 22, "value": 4000}])
    assert r["rankings"][0]["time"] < r0["rankings"][0]["time"]
    # 封堵上限式/减速度优先级/初始跑道（Gallop 实读，STANDALONE §1.1/1.2/4）
    from engine.sim import (calc_block_cap_rate, calc_decl_rate,
                            calc_initial_lane_norm)
    P, _ = load_params()
    assert abs(calc_block_cap_rate(0.0, P) - 0.988) < 1e-6
    assert abs(calc_block_cap_rate(1.0, P) - 0.994) < 1e-6
    assert abs(calc_block_cap_rate(2.0, P) - 1.0) < 1e-9
    assert abs(calc_block_cap_rate(5.0, P) - 1.0) < 1e-9
    assert calc_decl_rate(1, 0, True, P) == P["declRateHpZero"]  # hp地板最后
    assert calc_decl_rate(1, 100, True, P) == P["DeclRatePositionKeepPaseDown"]
    assert calc_decl_rate(0, 100, False, P) == P["declRateStart"]
    assert calc_initial_lane_norm(0) == 0.0
    assert abs(calc_initial_lane_norm(8) - 8 / 18) < 1e-9
    assert abs(calc_initial_lane_norm(9, lane_type=1) - (9 / 18 + 1 / 30)) < 1e-9
    assert abs(calc_initial_lane_norm(14, lane_type=3)
               - (14 / 18 + 0.103333)) < 1e-9

def test_motivation_and_aptitudes():
    """S-14/S-17：干劲五属性乘算、场地适性加速度、跑法适性智力；默认中性。"""
    def run(**kw):
        h = [{"name": "A", "style": 2,
              "stats": {"speed": 1200, "stamina": 1000, "power": 1000,
                        "guts": 600, "wiz": 1000}, **kw}]
        return simulate({"course_id": 10602, "temptation": False,
                         "start_delay": False}, h, seed=1)["rankings"][0]["time"]
    assert run(motivation=5) < run() < run(motivation=1)
    assert run(ground_aptitude="S") <= run() < run(ground_aptitude="G")
    assert run(running_style_aptitude="G") > run()

def test_skill_level_coef():
    """S-14：skill_level_value 等级缩放（type27 Lv5=1.10、type31 Lv7=1.125）。"""
    from engine.skills import level_coef
    assert abs(level_coef(27, 5) - 1.10) < 1e-9
    assert abs(level_coef(31, 7) - 1.125) < 1e-9
    assert level_coef(27, 1) == 1.0 and level_coef(999, 5) == 1.0
    assert abs(level_coef(42, 5, 2) - 1.0) < 1e-9  # Inverse 且表值1.0

def test_compete_top_and_fight_params():
    """S-14：CompeteTop/CompeteFight 参数组接入 paramdefine 合并。"""
    P, _ = load_params()
    assert P["CompeteTop"]["CheckStartDistance"] == 150
    assert abs(P["CompeteFight"]["AddParam1Coef2"] - 0.708) < 1e-6
    assert P["SecureLead"]["SecureLeadPerCoef"] == 20
    assert P["CompeteBeforeSpurt"]["CompeteBeforeSpurtActiveSec"] == 2

def test_paramdefine_whitelist_open_63_keys():
    """第五批：paramdefine 119 顶层键全量载入，此前被白名单丢弃的 63 键
    （机制 23/演出 35/元数据 5）全部可达；机制键数值与文件实物一致，
    且已登记 DEFAULTS 作文件缺失回退。仅喂数值、不猜公式。"""
    import json, os
    from engine.params import (DEFAULTS, PARAMDEFINE_MECHANISM_KEYS,
                               PARAMDEFINE_META_KEYS,
                               PARAMDEFINE_PRESENTATION_KEYS)
    path = os.path.join(os.path.dirname(__file__), "..", "data",
                        "race-paramdefine.json")
    obj = json.load(open(path, encoding="utf-8"))["data"]
    P, src = load_params()
    assert len(obj) == 119 and "keys=119/119" in src
    assert set(obj) <= set(P)  # 无一键被静默丢弃
    extra = (set(PARAMDEFINE_MECHANISM_KEYS)
             | set(PARAMDEFINE_PRESENTATION_KEYS)
             | set(PARAMDEFINE_META_KEYS))
    assert len(extra) == 63 and extra <= set(obj)
    assert set(obj) - extra <= set(DEFAULTS)
    for k in PARAMDEFINE_MECHANISM_KEYS:
        assert P[k] == obj[k] and DEFAULTS[k] == obj[k], k
    # S-06/S-15/S-21 关键数值抽查（paramdefine 实物）
    assert P["lastSpurtDistanceMaxFromGoal"] == 100
    assert P["overTakeDistPerSpeed"] == 15 and P["CongestionHorseCntThreshold"] == 3
    assert P["BehindPosCheckDistanceThreshold"] == 50


def test_random_zones_10m_and_all_corner():
    """S-10：随机发动区 10m（理论5.1 §技能5）+ all_corner 至多4区算法 +
    corner_random 最后一圈。旧版单点跨帧，复合条件窗口过窄。"""
    from engine.course import load_course
    from engine.sim import _draw_random_zones, RANDOM_ZONE_M
    course = load_course({"course_id": 10602})
    sh = set()
    def unit_factory(seed):
        rng = SubstreamRng(seed)
        return lambda c: rng.unit(0, "zone-test", c)
    for seed in range(20):
        zones = _draw_random_zones("all_corner_random", 1, course, sh,
                                   unit_factory(seed))
        assert 1 <= len(zones) <= 4
        assert zones == sorted(zones)
        for a, b in zones:
            assert abs((b - a) - RANDOM_ZONE_M) < 1e-9
            assert any(x <= a and b <= y for x, y, _ in course.corners)
        for (a1, b1), (a2, b2) in zip(zones, zones[1:]):
            assert b1 <= a2 + 1e-9
    z = _draw_random_zones("corner_random", 3, course, sh, unit_factory(1))
    assert len(z) == 1 and 550 <= z[0][0] and z[0][1] <= 825
    long_course = load_course({"course_id": 10507})
    z = _draw_random_zones("corner_random", 3, long_course, sh,
                           unit_factory(1))
    assert z[0][0] >= 2800
    r = _solo([_force("全弯道随机", "all_corner_random==1")])
    ev = _events_by_name(r)["全弯道随机"]
    assert 550 <= ev[0]["pos"] < 1075

def test_s24_subset_keys():
    """S-24 子集定案（描述文本+数值/参数交叉，见 STUB-CLEARANCE2）：
    distance_diff_top_float(×10)、straight_front_type(直线编号)、
    behind_near_lane_time_set1(BehindNearParamArray)、
    is_used_skill_id_with_detail_one(分支1已发动)。"""
    r = _solo([
        _force("一马身内", "distance_diff_top_float<=25&distance_rate>=10"),
        _force("向正面", "straight_front_type==2&distance_rate>=10"),
        _force("正面直线", "straight_front_type==1&distance_rate>=10"),
        {"id": 204452, "name": "圣女试练仿", "force": True, "branches": [
            {"detail": 1, "condition": "distance_rate>=10", "duration": 1,
             "effects": [{"type": 27, "value": 100}]},
            {"detail": 2, "condition": "distance_rate>=15", "duration": 1,
             "effects": [{"type": 27, "value": 100}]}]},
        _force("detail_one后", "is_used_skill_id_with_detail_one==204452"
                               "&distance_rate>=20"),
        _force("detail_one未发动id", "is_used_skill_id_with_detail_one==999999"),
    ])
    ev = _events_by_name(r)
    assert "一马身内" in ev
    assert ev["向正面"][0]["pos"] < 550
    assert ev["正面直线"][0]["pos"] >= 1075
    assert "detail_one后" in ev and "detail_one未发动id" not in ev
    assert not any("cond-var:" in s for s in r["meta"]["stub_hits"])
    from types import SimpleNamespace as NS
    def mk(pos, lane, order):
        return NS(pos=pos, lane=lane, vel=20.0, order=order, hp=1000.0,
                  hp_max=1000.0, temptation=False, blocked_front_time=0.0,
                  blocked_side_time=0.0, infront_near_time=0.0,
                  behind_near_time=0.0, behind_near_set1_time=0.0,
                  overtake_time=0.0, overtake_no_up_time=0.0,
                  overtake_start_order=None, compete_fight_count=0,
                  compete_timer=0.0, compete_active=False, near_order=order)
    focus, behind = mk(100, 5.0, 1), mk(96, 6.5, 2)
    P, _ = load_params()
    ctx = None
    for _ in range(30):
        ctx = _spatial_state(focus, [focus, behind], [focus, behind], P)
    assert ctx["behind_near_lane_time_set1"] >= 1
    assert ctx["behind_near_lane_time"] == 0

def test_force_in_move_and_fixed_lane():
    """S-14 并道加成（序盘/lane>0.12道宽/内侧开放/随机开赛抽1次）+
    S-07 type35 固定目标跑道 0.5 道宽。"""
    def solo_speed(gate):
        h = [{"name": "S", "style": 2, "gate": gate,
              "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                        "guts": 600, "wiz": 1700}}]
        r = simulate({"course_id": 10602, "temptation": False,
                      "start_delay": False}, h, seed=3)
        s = [x for x in r["samples"] if abs(x["time"] - 8.0) < 0.01][0]
        return s["horses"][0]["speed"]
    # Gallop 初始跑道 1/18 道宽/闸后 gate6 并道加成在加速段未显现，改 gate9 对照
    assert solo_speed(9) > solo_speed(1)
    from types import SimpleNamespace as NS
    from engine.sim import _apply_effect
    h = NS(mode="normal", active_effects=[], fixed_lane_m=None,
           fixed_lane_until=-1.0, debuff_immune=False)
    _apply_effect(h, "fixed_lane", 0.5, 3.0, 10.0, lambda hh: None, 0)
    assert abs(h.fixed_lane_m - 5.625) < 1e-9 and h.fixed_lane_until == 13.0
    r = _solo([{"name": "危险回避仿", "force": True,
                "condition": "distance_rate>=5", "duration": 3,
                "effects": [{"type": 35, "value": 5000}]}])
    assert "危险回避仿" in _events_by_name(r)
    assert "effect-type:35" not in r["meta"]["stub_hits"]

def test_spurt_immediate_max_and_buffer():
    """S-15：体力足够时终盘入口立刻最大冲刺（旧版人为延迟60m）；
    体力不足时冲刺起点在终盘入口之后、速度不超最大值。"""
    def solo(stamina):
        h = [{"name": "S", "style": 3,
              "stats": {"speed": 1600, "stamina": stamina, "power": 1200,
                        "guts": 800, "wiz": 1700}}]
        return simulate({"course_id": 10811, "temptation": False},
                        h, seed=2)["rankings"][0]
    hi = solo(2000)
    assert hi["spurt"]["max_spurt"] is True
    assert 3200 * 2 / 3 - 2 <= hi["spurt"]["start_pos"] < 3200 * 2 / 3 + 5
    lo = solo(800)
    assert lo["spurt"]["max_spurt"] is False
    assert lo["spurt"]["start_pos"] > 3200 * 2 / 3 + 100
    assert lo["spurt"]["speed"] <= hi["spurt"]["speed"] + 1e-6
    assert lo["time"] > hi["time"]

def test_leader_never_pasedown():
    """S-02 部分：领头（标杆自身）不判定放缓——无逃时先行领头即幸运先，
    旧版 gap=0<下限必进 pasedown。cfg 可恢复旧口径。"""
    h = [{"name": "S", "style": 2,
          "stats": {"speed": 1300, "stamina": 1500, "power": 1000,
                    "guts": 600, "wiz": 1700}}]
    r = simulate({"course_id": 10602, "temptation": False}, h, seed=4)
    modes = {x["horses"][0]["mode"] for x in r["samples"]}
    assert "pasedown" not in modes and "paceup" not in modes
    r2 = simulate({"course_id": 10602, "temptation": False,
                   "leader_pasedown_exempt": False}, h, seed=4)
    modes2 = {x["horses"][0]["mode"] for x in r2["samples"]}
    assert "pasedown" in modes2


def test_counterfactual_benefit_mode():
    """S-13：benefit_mode=counterfactual 去技能重跑收益（opt-in）；
    默认 estimate 口径不产生反事实字段、结果不变。"""
    horses = [{"name": "S", "style": 3,
               "stats": {"speed": 1500, "stamina": 1500, "power": 1100,
                         "guts": 700, "wiz": 1700},
               "skills": [{"name": "中盘速度", "force": True,
                           "condition": "phase==1&distance_rate>=40", "duration": 5,
                           "effects": [{"type": 27, "value": 4500}]},
                          {"name": "永不发动", "force": True,
                           "condition": "track_id==99999", "duration": 5,
                           "effects": [{"type": 27, "value": 4500}]}]},
              {"name": "T", "style": 2,
               "stats": {"speed": 1400, "stamina": 1200, "power": 1000,
                         "guts": 600, "wiz": 1200}}]
    r = simulate({"course_id": 10602, "benefit_mode": "counterfactual"},
                 horses, seed=6)
    rep = {x["skill"]: x for x in r["skill_report"]}
    assert rep["中盘速度"]["counterfactual_benefit_sec"] > 0.05
    assert abs(rep["永不发动"]["counterfactual_benefit_sec"]) < 1e-9
    assert r["meta"]["benefit_mode"] == "counterfactual"
    r0 = simulate({"course_id": 10602}, horses, seed=6)
    assert "counterfactual_benefit_sec" not in r0["skill_report"][0]
    assert r0["rankings"] == r["rankings"]  # opt-in 不改变比赛本身


def test_inert_ablation_keeps_activation_history():
    """消融只去效果保留发动（借 mioX 口径思想）：inert 回复技仍记发动史，
    依赖 activate_count_heal 的技能照常发动；整技删除则依赖者永不发动
    （重复归因风险实证）。counterfactual_inert 与整技删除口径并存。"""
    stats = {"speed": 1500, "stamina": 1500, "power": 1100,
             "guts": 700, "wiz": 1700}
    heal = {"id": 111, "name": "回复", "force": True,
            "condition": "distance_rate>=30", "duration": 1,
            "effects": [{"type": 9, "value": 550}]}
    dep = {"id": 222, "name": "需回复", "force": True,
           "condition": "activate_count_heal>=1&distance_rate>=50",
           "duration": 5, "effects": [{"type": 27, "value": 4500}]}
    def run(skills, **cfg):
        return simulate({"course_id": 10602, "temptation": False,
                         "start_delay": False, **cfg},
                        [{"name": "S", "style": 3, "stats": stats,
                          "skills": skills},
                         {"name": "T", "style": 2, "stats": stats}], seed=6)
    r_inert = run([dict(heal, inert=True), dep])
    fired = [e["skill"] for e in r_inert["skill_events"] if e["horse"] == "S"]
    assert fired == ["回复", "需回复"], fired
    ev = next(e for e in r_inert["skill_events"] if e["skill"] == "回复")
    assert ev["inert"] and not ev["effective"] and ev["benefit_m"] == 0
    assert any("消融inert" in x for x in ev["ineffective_reasons"])
    rep = {x["skill"]: x for x in r_inert["skill_report"]}
    assert rep["回复"]["inert"] and rep["回复"]["triggered"]
    r_removed = run([dep])
    assert not [e for e in r_removed["skill_events"] if e["horse"] == "S"]
    r_cf = run([heal, dep], benefit_mode="counterfactual_inert")
    rep_cf = {x["skill"]: x for x in r_cf["skill_report"]}
    assert "counterfactual_inert_benefit_sec" in rep_cf["回复"]
    assert "counterfactual_benefit_sec" not in rep_cf["回复"]
    # 被动 inert：绿技效果不结算
    green = {"id": 333, "name": "绿速", "force": True, "condition": "always==1",
             "duration": 0, "effects": [{"type": 1, "value": 400000}]}
    r_g = run([green]); r_gi = run([dict(green, inert=True)])
    assert r_g["skill_report"][0]["passive_applied"]
    assert not r_gi["skill_report"][0]["passive_applied"]


def test_extra_spurt_and_conserve_optin():
    """S-14/S-24 opt-in：全开冲刺（extra_spurt）+ 积蓄脚力
    （conserve_power）默认关；启用后 is_run_at_full_speed /
    run_at_full_speed_random / type48 可发动，默认口径不变。"""
    horses = [{"name": "S", "style": 3,
               "stats": {"speed": 2100, "stamina": 2000, "power": 1600,
                         "guts": 900, "wiz": 1700},
               "skills": [
                   {"name": "全开时", "force": True,
                    "condition": "is_run_at_full_speed==1", "duration": 2,
                    "effects": [{"type": 22, "value": 3500}]},
                   {"name": "全开随机伸见", "force": True,
                    "condition": "run_at_full_speed_random==1", "duration": 2,
                    "effects": [{"type": 48, "value": 4000}]}]}]
    r0 = simulate({"course_id": 10602, "temptation": False}, horses, seed=8)
    assert r0["rankings"][0]["extra_spurt"] is False
    assert not _events_by_name(r0)  # 默认关：两键不发动（同旧 stub）
    r = simulate({"course_id": 10602, "temptation": False,
                  "extra_spurt": True, "conserve_power": True},
                 horses, seed=8)
    ev = _events_by_name(r)
    assert r["rankings"][0]["extra_spurt"] is True
    assert "全开时" in ev and "全开随机伸见" in ev
    assert "effect-type:48" not in r["meta"]["stub_hits"]
    assert r["rankings"][0]["conserve_released"] is True
    # 积蓄脚力单独启用应不慢于关闭（solo 无交互，释放加速度为正）
    solo = [{"name": "S", "style": 2,
             "stats": {"speed": 1500, "stamina": 1600, "power": 1600,
                       "guts": 800, "wiz": 1500}}]
    t_off = simulate({"course_id": 10602, "temptation": False},
                     solo, seed=8)["rankings"][0]["time"]
    t_on = simulate({"course_id": 10602, "temptation": False,
                     "conserve_power": True},
                    solo, seed=8)["rankings"][0]["time"]
    assert t_on <= t_off + 1e-9


def test_vision_cone_and_target4():
    """S-09/S-21：视野锥公式（理论5.1 §视野）+ target_type4
    「目を付けた」=视野内马（上限18），区别于 target9 前方最近。"""
    from types import SimpleNamespace as NS
    from engine.sim import _in_vision, _select_targets
    def mk(pos, lane, order=1):
        return NS(pos=pos, lane=lane, order=order, style=2, team=None,
                  chara_id=None, temptation=False, activation_log=[],
                  active_effects=[])
    h = mk(100, 5.0)
    near_front = mk(110, 5.5, 2)     # 前10m 横0.5: 锥宽((.5*11.5+2)/2)马宽=2.4m 内
    far_side = mk(110, 9.0, 3)       # 横4m 在锥外
    behind = mk(92, 5.2, 4)          # 后方亦在视野（八方）
    out_range = mk(125, 5.0, 5)      # 超20m
    assert _in_vision(h, near_front, 20.0)
    assert not _in_vision(h, far_side, 20.0)
    assert _in_vision(h, behind, 20.0)
    assert not _in_vision(h, out_range, 20.0)
    assert _in_vision(h, out_range, 30.0)  # 视野技能扩程
    sh = set()
    tg = _select_targets(h, [h, near_front, far_side, behind, out_range],
                         {"target_type": 4, "target_value": 18}, -0.03,
                         sh, None, "k", 1, 0.0)
    assert set(map(id, tg)) == {id(near_front), id(behind)}
    assert not sh

def test_front_block_trapezoid():
    """前方封堵梯形（_CheckFrontBlock 实读，COLLISION-BLOCK.md §2）：
    0<gap<2 且 |laneGap| <= (1-0.6*gap/2)*0.0416667 道宽。
    旧矩形半宽 0.969m 会误判的横向偏移现在不堵。"""
    from engine.sim import front_block_half_width_m, is_front_blocked
    P, _ = load_params()
    # 半宽：gap 0/1/2 -> 0.469/0.328/0.188 m（0.75/0.525/0.3 马宽）
    assert abs(front_block_half_width_m(0.0, P) - 0.46875) < 1e-4
    assert abs(front_block_half_width_m(1.0, P) - 0.328125) < 1e-4
    assert abs(front_block_half_width_m(2.0, P) - 0.1875) < 1e-4
    # 正前方贴脸堵；等号成立（722 原式 !(half-|laneGap|<0)）
    assert is_front_blocked(0.5, 0.0, P)
    assert is_front_blocked(1.0, front_block_half_width_m(1.0, P), P)
    assert is_front_blocked(1.0, -front_block_half_width_m(1.0, P), P)
    # 旧矩形（半宽0.969m）误判区：横0.5m 在 gap=1 不堵、gap 趋0 亦不堵
    assert not is_front_blocked(1.0, 0.5, P)
    assert not is_front_blocked(0.1, 0.5, P)
    assert not is_front_blocked(1.9, 0.3, P)   # 远端半宽仅约0.20m
    # 纵向边界：gap<=0 或 >=2 不堵
    assert not is_front_blocked(0.0, 0.0, P)
    assert not is_front_blocked(-0.5, 0.0, P)
    assert not is_front_blocked(2.0, 0.0, P)
    assert is_front_blocked(1.99, 0.1, P)

def test_stat_half_over1200_hp():
    """折半机制：真实包 runner6/8 同构成（差/耐力1850/干劲1/东京2400）
    HP 初值 3571 = 0.8*(1525*0.96)+2400=3571.2；第三轮默认开，
    显式 False 保持旧口径 3820.8。见 validation/ENGINE-CALIB-SECOND.md。"""
    from engine.sim import adjust_raw_status
    assert adjust_raw_status(1200) == 1200
    assert adjust_raw_status(1850) == 1525
    assert adjust_raw_status(900) == 900
    horses = [{"name": "S", "style": 3, "motivation": 1,
               "stats": {"speed": 2200, "stamina": 1850, "power": 1800,
                         "guts": 1300, "wiz": 1600}}]
    r = simulate({"course_id": 10606, "stat_half_over1200": True},
                 horses, seed=1)
    assert abs(r["rankings"][0]["hp_max"] - 3571.2) < 0.05, r["rankings"]
    assert r["meta"]["stat_half_over1200"] is True
    r0 = simulate({"course_id": 10606, "stat_half_over1200": False}, horses, seed=1)
    rd = simulate({"course_id": 10606}, horses, seed=1)
    assert rd["meta"]["stat_half_over1200"] is True
    assert abs(rd["rankings"][0]["hp_max"] - 3571.2) < 0.05
    assert abs(r0["rankings"][0]["hp_max"] - 3820.8) < 0.05, r0["rankings"]
    assert r0["meta"]["stat_half_over1200"] is False

def test_missing_keys_hypothesis_opt_in():
    """缺失技能假设判别（MISSING-SYNTHETIC.md）：cfg hypothesis_missing_keys
    默认关时 is_behind_in/activate_count_param_skill 仍恒 False+stub_hits；
    开启后按合成假设求值（阈值/对象/计数口径非实测，不得改默认）。"""
    horses = [{"name": "S", "style": 3,
               "stats": {"speed": 2200, "stamina": 1700, "power": 1700,
                         "guts": 1300, "wiz": 1700},
               "skills": [{"id": 200611, "force": True}]}]
    r = simulate({"course_id": 10606, "temptation": False,
                  "start_delay": False}, horses, seed=0)
    assert "cond-var:is_behind_in" in r["meta"]["stub_hits"]
    assert r["meta"]["hypothesis_missing_keys"] is None
    hyp = {"is_behind_in": {"object": "any_behind"}}
    r2 = simulate({"course_id": 10606, "temptation": False,
                   "start_delay": False, "hypothesis_missing_keys": hyp},
                  horses, seed=0)
    assert "cond-var:is_behind_in" not in r2["meta"]["stub_hits"]
    assert r2["meta"]["hypothesis_missing_keys"] == hyp
    # 绿计数：带 7 个合成绿填充时 owned_green 口径使分支1可发动，
    # activated_green_log 口径（被动不进发动日志）不发动
    green = lambda i: {"name": f"g{i}", "force": True,
                       "condition": "always==1", "duration": 0,
                       "effects": [{"type": 1 + i % 5, "value": 100000}]}
    for mode, should_fire in (("owned_green", True),
                              ("activated_green_log", False)):
        hs = [{"name": "S", "style": 3,
               "stats": {"speed": 2200, "stamina": 1700, "power": 1700,
                         "guts": 1300, "wiz": 1700},
               "skills": [green(i) for i in range(7)] +
                         # 仅分支1内联（整技含分支2兜底，会绕过绿计数）
                         [{"id": 101703211, "force": True,
                           "precondition": "running_style==2@running_style==3",
                           "condition": "course_distance>=2000&phase_random==1"
                                        "&ground_type==1"
                                        "&activate_count_param_skill>=7"
                                        "&track_id>=10001&track_id<=10010",
                           "duration": 12.96, "cooldown": 5000,
                           "effects": [{"type": 27, "value": 3500}]}]}]
        rr = simulate({"course_id": 10606, "temptation": False,
                       "start_delay": False,
                       "hypothesis_missing_keys":
                           {"activate_count_param_skill": {"mode": mode}}},
                      hs, seed=0)
        fired = any(e.get("skill_id") == 101703211
                    for e in rr["skill_events"])
        assert fired == should_fire, (mode, rr["skill_events"])
        assert "cond-var:activate_count_param_skill" not in \
            rr["meta"]["stub_hits"]
    # behind_near 阈值覆盖：gap4m/lane差0.133道宽在默认(D5/L0.15)计时，
    # strict(D2.5/L0.0556)不计时
    from types import SimpleNamespace as NS
    def mk(pos, lane, order):
        return NS(pos=pos, lane=lane, vel=20.0, order=order, hp=1000.0,
                  hp_max=1000.0, temptation=False, blocked_front_time=0.0,
                  blocked_side_time=0.0, infront_near_time=0.0,
                  behind_near_time=0.0, behind_near_set1_time=0.0,
                  overtake_time=0.0, overtake_no_up_time=0.0,
                  overtake_start_order=None, compete_fight_count=0,
                  compete_timer=0.0, compete_active=False, near_order=order,
                  active_effects=[])
    P, _ = load_params()
    for cfg, expect in ((None, True),
                        ({"hypothesis_missing_keys":
                          {"behind_near_lane_time_set1":
                           {"distance": 2.5, "lane_distance": 0.0556}}}, False)):
        focus, behind = mk(100, 5.0, 1), mk(96, 6.5, 2)
        ctx = None
        for _ in range(30):
            ctx = _spatial_state(focus, [focus, behind], [focus, behind], P,
                                 cfg=cfg)
        assert (ctx["behind_near_lane_time_set1"] >= 1) == expect

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("all tests passed")
