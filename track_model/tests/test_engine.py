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
    # 1200折半翻默认后追赶1400有效1300，慢马降至900保留封堵裕量（见OFFLINE-A-TESTFIX.md）
    chase = [
        {"name": "慢马", "style": 1, "gate": 1,
         "stats": {"speed": 900, "stamina": 1500, "power": 1000,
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
    """S-16：绿技能按静态条件结算（东京 track_id=10006 成立、京都不成立）。"""
    def run(skills):
        horses = [{"name": "A", "style": 2,
                   "stats": {"speed": 1200, "stamina": 1000, "power": 1000,
                             "guts": 600, "wiz": 1000}, "skills": skills},
                  {"name": "B", "style": 2,
                   "stats": {"speed": 1200, "stamina": 1000, "power": 1000,
                             "guts": 600, "wiz": 1000}}]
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

def _same_horses(styles=(2,) * 9, gates=None):
    st = {"speed": 1100, "stamina": 900, "power": 1000, "guts": 600, "wiz": 1000}
    gates = gates or range(1, len(styles) + 1)
    return [{"name": f"h{i}", "style": s, "stats": st, "gate": g, "skills": []}
            for i, (s, g) in enumerate(zip(styles, gates))]

def test_start_delay_subframe():
    """出闸延迟小于一帧时仍按比例影响位移；加减速按整帧。"""
    def first_frame(mult):
        h = _same_horses((2,))[0]
        h["skills"] = [{"name": "出闸", "condition": "always==1", "duration": 0,
                        "effects": [{"type": 10, "value": mult * 10000}]}]
        r = simulate({"course_id": 10602, "sample_every_ticks": 1,
                      "temptation": False}, [h], seed=1)
        return r["samples"][0]["horses"][0], r["rankings"][0]["time"]
    delay = SubstreamRng(1).uniform(0, "start_delay", 0, 0, load_params()[0]["startDelayMax"])
    mult = 0.03 / delay                      # 调成 30ms / 0ms
    (a, ta), (b, tb) = first_frame(mult), first_frame(0.0)
    assert a["speed"] == b["speed"]
    assert abs((b["pos"] - a["pos"]) - 0.03 * a["speed"]) < 0.011  # 采样保留两位
    assert 0.0 < ta - tb < 0.04

def test_rank_tie_independent_of_list_order():
    """相同的马只差名单位置时，先后由出闸延迟/闸位决定，不由名单决定。"""
    from types import SimpleNamespace as NS
    from engine.sim import _rank_key
    mk = lambda i, d, g: NS(pos=0.0, start_delay=d, gate=g, idx=i,
                            finished=False)
    hs = [mk(0, 0.05, 1), mk(1, 0.02, 3), mk(2, 0.02, 2)]
    assert [h.idx for h in sorted(hs, key=_rank_key)] == [2, 1, 0]
    assert [h.idx for h in sorted(hs[::-1], key=_rank_key)] == [2, 1, 0]

def test_temptation_end_check_interval():
    """焦躁每 3s 判定一次能否结束：不会一帧即止，时长只能是 3/6/9/12s。"""
    durations = []
    for seed in range(12):
        horses = _same_horses((1, 2, 3, 4, 2, 3))
        for h in horses:
            h["stats"] = dict(h["stats"], wiz=150)  # 低智力提高焦躁率
        r = simulate({"course_id": 10602, "sample_every_ticks": 9999}, horses, seed=seed)
        start = {}
        for e in r["skill_events"]:
            if e["type"] == "temptation_start":
                start[e["horse"]] = e["time"]
            elif e["type"] == "temptation_end":
                durations.append(e["time"] - start[e["horse"]])
    assert len(durations) >= 10
    assert all(min(abs(d - k) for k in (3, 6, 9, 12)) < 0.002 for d in durations), durations

def test_spurt_plan_ignores_downslope_mode():
    """终盘入口恰在下坡时，冲刺规划不得按下坡省体力状态估算整段冲刺。"""
    def max_spurt_rate(slopes):
        course = {"distance_m": 2400, "distance_class": "中距離", "surface": "芝",
                  "segments": [{"name": "直線1", "from_m": 0, "to_m": 2400}] + slopes}
        hits = total = 0
        for seed in range(8):
            horses = _same_horses((1, 2, 3, 4, 2, 3))
            for h in horses:
                h["stats"] = dict(h["stats"], stamina=720, wiz=1200)
            r = simulate({"course": course, "temptation": False,
                          "sample_every_ticks": 9999}, horses, seed=seed)
            hits += sum(x["spurt"]["max_spurt"] for x in r["rankings"])
            total += len(horses)
        return hits / total
    flat = max_spurt_rate([])
    down = max_spurt_rate([{"name": "下り坂", "from_m": 1500, "to_m": 1610}])
    assert down <= flat + 0.25, (flat, down)

def test_sample_order_after_finish():
    """冲线后的采样名次保持冲线先后；采样名次与同一帧位置一致。"""
    for seed in range(3):
        r = simulate({"course_id": 10602, "sample_every_ticks": 1}, demo_horses(), seed=seed)
        final = {x["name"]: x["rank"] for x in r["rankings"]}
        dist = r["meta"]["distance"]
        assert {h["name"]: h["order"] for h in r["samples"][-1]["horses"]} == final
        for s in r["samples"]:
            done = [h for h in s["horses"] if h["pos"] >= dist]
            assert all(h["order"] == final[h["name"]] for h in done)
            pos = [h["pos"] for h in sorted(s["horses"], key=lambda h: h["order"])]
            assert pos == sorted(pos, reverse=True)

# ---------- 可信赛道最小输入层（research/jp-minimal-track-20270102） ----------
# 显式 opt-in：trusted_course_manifest 指向的双赛道清单。默认路径（courses.json /
# STUB 兜底）不变；启用后禁止内联覆盖与任何回退，坡度百分比与道宽换算仍为候选。
_TRUSTED_REL = os.path.join("data", "course-trust", "minimal-jp-two-course-20270102.json")


def _trusted_root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _trusted_manifest_path():
    return os.path.join(_trusted_root(), _TRUSTED_REL)


def _copy_trusted_fixture(mutate_manifest=None, tamper=None):
    """把清单及其钉住的源文件复制到临时目录，返回 (tmpdir, manifest_path)。
    用于篡改/提升测试，不触碰仓库内任何真实数据文件。"""
    import json as _json
    import shutil as _shutil
    import tempfile as _tempfile
    from pathlib import Path as _Path
    root = _Path(_trusted_root())
    src = _Path(_trusted_manifest_path())
    manifest = _json.loads(src.read_text(encoding="utf-8-sig"))
    tmp = _Path(_tempfile.mkdtemp(prefix="trusted-course-"))
    rel_files = [rec["path"] for rec in manifest["source_files"].values()]
    for course in manifest["courses"]:
        for kind in ("normal", "overrun"):
            rel_files.append(course["centerline"][kind]["raw_json"]["path"])
    for rel in rel_files:
        dst = tmp / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        _shutil.copy2(root / rel, dst)
    if mutate_manifest is not None:
        mutate_manifest(manifest)
    mpath = tmp / "manifest.json"
    mpath.write_text(_json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if tamper is not None:
        tamper(tmp, manifest)
    return tmp, mpath


def _expect_trusted_error(tmp, mpath, needle, course_id=10602):
    from engine.trusted_course import load_trusted_course, TrustedCourseError
    try:
        load_trusted_course(mpath, course_id, track_root=tmp)
    except TrustedCourseError as exc:
        assert needle in str(exc), str(exc)
    else:
        raise AssertionError(f"expected TrustedCourseError containing {needle!r}")


def test_trusted_course_manifest_structure():
    """P0 结构验收：2 条赛道 / 17 个赛段 / 4 份中心线资源 / 4 份钉住源文件。"""
    import json as _json
    from engine.trusted_course import validate_manifest, SCHEMA
    manifest = _json.load(open(_trusted_manifest_path(), encoding="utf-8-sig"))
    assert manifest["schema"] == SCHEMA
    assert manifest["scope"].startswith("JP only; two courses")
    counts = validate_manifest(manifest)
    assert counts == {"course_count": 2, "segment_count": 17,
                      "centerline_resource_count": 4, "pinned_source_count": 4}, counts


def test_trusted_course_explicit_load():
    """显式开关加载两赛道：几何来自官方赛段，坡度/道宽状态不得被提升。"""
    from engine.course import load_course
    mpath = _trusted_manifest_path()
    expect = {
        10602: (1600.0, 10006, 15000, [2.0, -1.5, 1.5], [(350, 2.0), (500, -1.5), (1200, 1.5)]),
        10809: (2400.0, 10008, 14100, [2.0, 1.0, -2.0], [(1300, 2.0), (1450, 1.0), (1700, -2.0)]),
    }
    for cid, (dist, track, lane, grades, probes) in expect.items():
        c = load_course({"course_id": cid, "trusted_course_manifest": mpath})
        assert c.source == f"trusted:jp-minimal-trusted-course-v1:{cid}"
        assert c.course_id == cid and abs(c.distance - dist) < 1e-9
        assert c.race_track_id == track and c.lane_max_raw == lane and c.stub is False
        assert c.trust["slope_percent_status"] == "candidate_not_promoted"
        assert c.trust["metric_lane_scale_status"] == "unresolved"
        assert c.trust["validation"]["centerline_resource_count"] == 4
        assert c.centerline["normal"]["sample_count"] == 1001
        assert c.centerline["overrun"]["sample_count"] == 1001
        assert [s[3] for s in c.slopes] == grades
        for pos, grade in probes:
            assert c.slope_grade_at(pos) == grade, (cid, pos, c.slope_grade_at(pos))


def test_trusted_course_refuses_unlisted_and_bad_config():
    """清单外赛道不得回退；开关与内联 course 互斥；缺路径/缺 course_id 直接报错。"""
    from engine.course import load_course
    from engine.trusted_course import TrustedCourseError
    mpath = _trusted_manifest_path()
    for cfg in ({"trusted_course_manifest": mpath},
                {"trusted_course_manifest": ""},
                {"trusted_course_manifest": None, "course_id": 10602},
                {"trusted_course_manifest": mpath, "course_id": 10602,
                 "course": {"distance_m": 1600, "segments": []}}):
        try:
            load_course(cfg)
        except ValueError:
            pass
        else:
            raise AssertionError(f"config should be rejected: {cfg}")
    for cid in (10603, 10006, 0):
        try:
            load_course({"course_id": cid, "trusted_course_manifest": mpath})
        except TrustedCourseError as exc:
            assert "refusing fallback" in str(exc), str(exc)
        else:
            raise AssertionError(f"course {cid} should not fall back")


def test_trusted_course_rejects_tampered_sources():
    """源文件被改动/缺失时，加载必须在构造 Course 之前失败。"""
    import shutil as _shutil

    def append_byte(rel):
        def tamper(tmp, manifest):
            with open(tmp / rel, "ab") as fh:
                fh.write(b" ")
        return tamper

    def remove(rel):
        def tamper(tmp, manifest):
            os.remove(tmp / rel)
        return tamper

    cases = []
    # master 源文件追加 1 字节
    cases.append((append_byte("data/master-cdn/race_course_set.json"),
                  "hash/size mismatch for master"))
    # 中心线 normal CourseLane raw_json 末尾追加 1 字节
    cases.append((append_byte(
        "data/course-official/raw-json/an_pos/an_pos_race10006_00_1600_00_0_0.json"),
        "hash/size mismatch for normal CourseLane 10602"))
    # 官方赛段源文件缺失
    cases.append((remove("data/course-official/course-segments.json"),
                  "Missing official_segments"))
    for tamper, needle in cases:
        tmp, mpath = _copy_trusted_fixture(tamper=tamper)
        try:
            _expect_trusted_error(tmp, mpath, needle)
        finally:
            _shutil.rmtree(tmp, ignore_errors=True)


def test_trusted_course_rejects_manifest_promotions():
    """清单内任何把候选值升格为定版/破坏约束的改动都必须被校验拒绝。"""
    import copy as _copy
    import shutil as _shutil
    root_course = lambda m: m["courses"][0]

    def promote_slope(m):
        root_course(m)["official_segments"]["slopes"][0]["unit_status"] = "official"

    def promote_lane(m):
        root_course(m)["candidates"]["metres_per_lane_raw_unit"] = 20000

    def bad_slope_percent(m):
        root_course(m)["official_segments"]["slopes"][0]["slope_percent_candidate"] = 2.5

    def duplicate_course(m):
        m["courses"].append(_copy.deepcopy(root_course(m)))

    def bad_schema(m):
        m["schema"] = "jp-minimal-trusted-course-v1-draft"

    def drop_kyoto(m):
        m["courses"] = [c for c in m["courses"] if c["course_id"] != 10809]

    cases = [
        (promote_slope, "Slope candidate was improperly promoted", 10602),
        (promote_lane, "Metric lane scale was improperly promoted", 10602),
        (bad_slope_percent, "Slope candidate calculation mismatch", 10602),
        (duplicate_course, "Duplicate course_id", 10602),
        (bad_schema, "Unsupported schema", 10602),
        (drop_kyoto, "refusing fallback", 10809),
    ]
    for mutate, needle, cid in cases:
        tmp, mpath = _copy_trusted_fixture(mutate_manifest=mutate)
        try:
            _expect_trusted_error(tmp, mpath, needle, course_id=cid)
        finally:
            _shutil.rmtree(tmp, ignore_errors=True)


def test_trusted_course_matches_baseline_paired():
    """同种子配对：默认 courses.json 基线 vs 显式可信清单。初始仅结构等价，
    不声称任何物理或成绩改善（结果逐字段相同，差异为 0）。"""
    mpath = _trusted_manifest_path()
    expect_meta = {10602: {"ground_type": 1, "distance_type": 2, "race_track_id": 10006},
                   10809: {"ground_type": 1, "distance_type": 3, "race_track_id": 10008}}
    for cid, meta in expect_meta.items():
        for seed in (20270102, 20270103, 20270104):
            base = simulate({"course_id": cid}, demo_horses(), seed=seed)
            trust = simulate({"course_id": cid, "trusted_course_manifest": mpath},
                             demo_horses(), seed=seed)
            for key in ("rankings", "samples", "skill_events", "skill_report"):
                assert base[key] == trust[key], (cid, seed, key)
            for key, value in meta.items():
                assert trust["meta"][key] == base["meta"][key] == value
            assert trust["meta"]["course_source"].startswith("trusted:")
            assert trust["meta"]["course_stub"] is False
            assert trust["meta"]["base_speed"] == base["meta"]["base_speed"]
            assert trust["meta"]["course_title"] == base["meta"]["course_title"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("all tests passed")
